"""Read finalized BABE headers and validator balance changes through the local archive."""
import json
import re
import sqlite3
import time
import urllib.request

from config import ROOT, ACCOUNT, ADDRESS
from monitor import base, node, run


GENESIS='0x918abd58fb16306b30ef3886514cfaebffecb4de43e82b6f8ec4795c43cfd800'

def rpc_batch(endpoint,method,arguments):
    data=[dict(jsonrpc='2.0',id=i,method=method,params=p) for i,p in enumerate(arguments)]
    req=urllib.request.Request(endpoint,json.dumps(data).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=8) as r:
        rows=json.load(r)
    results={row['id']:row['result'] for row in rows}
    return [results[i] for i in range(len(data))]

def header_row(height,digest,header,account):
    if account is None:
        account = "0x"+"00"*80
    if int(header['number'],16)!=height or not account or len(account)!=162:
        raise ValueError('Unexpected block or AccountInfo layout')
    log=next(bytes.fromhex(x[2:]) for x in header['digest']['logs'] if x.startswith('0x0642414245'))
    start=5+(1<<(log[5]&3))
    kind=log[start]
    if kind not in (1,2,3):
        raise ValueError('Unknown BABE slot type')
    index=int.from_bytes(log[start+1:start+5],'little')
    slot=int.from_bytes(log[start+5:start+13],'little')
    free=int.from_bytes(bytes.fromhex(account[2:])[16:32],'little')
    return height,digest,slot,kind,index,str(free)

def collect(db,rpc):
    if rpc('chain_getBlockHash',[[0]])[0]!=GENESIS:
        raise ValueError('Wrong genesis')
    final=rpc('chain_getFinalizedHead',[[]])[0]
    head=int(rpc('chain_getHeader',[[final]])[0]['number'],16)
    db.execute('CREATE TABLE IF NOT EXISTS blocks(height INTEGER PRIMARY KEY,hash TEXT,slot INTEGER,kind INTEGER,author INTEGER,balance TEXT)')
    previous=db.execute('SELECT height,hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
    if previous and rpc('chain_getBlockHash',[[previous[0]]])[0]!=previous[1]:
        raise ValueError('Archive fork mismatch')
    height=previous[0]+1 if previous else head-42000
    for begin in range(height,head+1,48):
        numbers=range(begin,min(head+1,begin+48))
        hashes=rpc('chain_getBlockHash',[[i] for i in numbers])
        headers=rpc('chain_getHeader',[[x] for x in hashes])
        accounts=rpc('state_getStorage',[[ACCOUNT,x] for x in hashes])
        rows=[header_row(*args) for args in zip(numbers,hashes,headers,accounts,strict=True)]
        with db:
            db.executemany('INSERT INTO blocks VALUES(?,?,?,?,?,?)',rows)
        time.sleep(.04)
    with db:
        db.execute('DELETE FROM blocks WHERE slot < (SELECT MAX(slot)-100800 FROM blocks)')
    print('Indexed through',head,flush=True)

import collections
import hashlib
import subprocess
from monitor import binary



def enrich(db,port):
    db.execute('CREATE TABLE IF NOT EXISTS epochs(start INTEGER PRIMARY KEY,duration INTEGER,seed TEXT,roster TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS income(hash TEXT PRIMARY KEY,amounts TEXT)')
    # The runtime uses 3600 one-second slots per epoch. Load a sample every
    # half epoch on bootstrap, then only when the stored epoch ends.
    first,last=db.execute('SELECT MIN(slot),MAX(slot) FROM blocks').fetchone()
    until=db.execute('SELECT MAX(start+duration) FROM epochs').fetchone()[0] or first
    epochs=[]
    if until<=last:
        for slot in [*range(until,last,1800),last]:
            epochs.append(db.execute('SELECT hash FROM blocks WHERE slot>=? ORDER BY height LIMIT 1',(slot,)).fetchone()[0])
    changes=[r[0] for r in db.execute('''SELECT b.hash FROM blocks b JOIN blocks p ON p.height=b.height-1
              LEFT JOIN income i ON b.hash=i.hash WHERE b.balance!=p.balance AND i.hash IS NULL''')]
    if epochs or changes:
        out=subprocess.run([binary,str(ROOT/'events.cjs'),port],input=json.dumps(dict(epochs=epochs,changes=changes)),
                           text=True,stdout=subprocess.PIPE,check=True,timeout=120)
        with db:
            for line in out.stdout.splitlines():
                row=json.loads(line)
                if 'hash' in row:
                    db.execute('INSERT OR REPLACE INTO income VALUES(?,?)',(row['hash'],json.dumps(row['amounts'])))
                else:
                    db.execute('INSERT OR REPLACE INTO epochs VALUES(?,?,?,?)',(row['start'],row['duration'],row['seed'],json.dumps(row['roster'])))
            db.execute('DELETE FROM income WHERE hash NOT IN (SELECT hash FROM blocks)')
            db.execute('DELETE FROM epochs WHERE start+duration<?',(first,))

def assigned(seed,slot,size):
    digest=hashlib.blake2b(seed+slot.to_bytes(8,'little'),digest_size=32).digest()
    return int.from_bytes(digest,'big')%size

def report(db):
    head,end,free=db.execute('SELECT height,slot,balance FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
    before=db.execute('SELECT height,slot,balance FROM blocks WHERE slot<=? ORDER BY height DESC LIMIT 1',(end-86400,)).fetchone()
    if not before or before[1]<end-86580:
        raise ValueError('Insufficient archive coverage')
    authors={}
    slots={}
    for start,duration,seed,raw in db.execute('SELECT * FROM epochs ORDER BY start'):
        roster=json.loads(raw)
        seed=bytes.fromhex(seed[2:])
        for slot in range(max(start,end-86399),min(end+1,start+duration)):
            authors[slot]=roster
            if roster[assigned(seed,slot,len(roster))]==ADDRESS:
                slots[slot]='empty'
    if len(authors)!=86400:
        raise ValueError('Missing BABE epoch')
    totals=collections.Counter()
    counts=collections.Counter(dict.fromkeys(authors[end],0))
    ours=[]
    valid=True
    seeds={start:bytes.fromhex(seed[2:]) for start,seed in db.execute('SELECT start,seed FROM epochs')}
    epoch=max(k for k in seeds if k<=end-86399)
    rows=db.execute('''SELECT b.slot,b.kind,b.author,i.amounts FROM blocks b
                       LEFT JOIN income i ON b.hash=i.hash WHERE b.height>? ORDER BY b.height''',(before[0],))
    for slot,kind,index,raw in rows:
        if slot in seeds or slot>=epoch+3600:
            epoch=max(k for k in seeds if k<=slot)
        roster=authors[slot]
        author=roster[index]
        if kind!=1 and assigned(seeds[epoch],slot,len(roster))!=index:
            valid=False
        counts[author]+=1
        if author==ADDRESS:
            ours.append(slot)
        if slot in slots:
            slots[slot]='primary' if kind==1 else 'secondary'
        if raw:
            amounts={k:int(v) for k,v in json.loads(raw).items()}
            deposit=amounts.pop('deposit',0)
            if author==ADDRESS:
                amounts['fees']=deposit
            totals.update(amounts)
    delta=int(free)-int(before[2])
    totals['other']=delta-sum(totals[k] for k in ('fees','consensus','in','inference'))+totals['out']+totals['paid']
    totals['delta']=delta
    import statistics
    return dict(head=head,end=end,start=before[1],balance=free,amounts={k:str(v) for k,v in totals.items()},
                network=sum(counts.values()),median=statistics.median(counts.values()),rank=1+sum(v>len(ours) for v in counts.values()),
                operators=len(counts),blocks={str(h):sum(t>end-h*3600 for t in ours) for h in (1,6,24)},
                secondary=dict(collections.Counter(slots.values())) if valid else None)

if __name__=='__main__':
    port=run('docker','port',node,'9944/tcp')
    if not re.fullmatch(r'127\.0\.0\.1:\d+',port):
        raise ValueError('Unexpected RPC bind')
    db=sqlite3.connect(base/'history.sqlite')
    collect(db,lambda m,p:rpc_batch('http://'+port,m,p))
    enrich(db,port)
    data=report(db)
    temp=base/'statistics.tmp'
    temp.write_text(json.dumps(data))
    temp.replace(base/'statistics.json')
    print('Statistics ready for',data['head'],flush=True)
