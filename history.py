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
    # Backfill the old session-ordered cache once. A metadata row certifies that
    # authors were resolved through BABE keys at that historical block.
    db.execute('CREATE TABLE IF NOT EXISTS babe_sessions(start INTEGER PRIMARY KEY,session INTEGER NOT NULL)')
    first,last=db.execute('SELECT MIN(slot),MAX(slot) FROM blocks').fetchone()
    cached=db.execute('SELECT start,duration FROM epochs JOIN babe_sessions USING(start) ORDER BY start').fetchall()
    epochs=[]
    cursor=first
    # Include the first actual block of each uncovered interval. Intervals may
    # begin with empty slots. Skip repeated samples of the same finalized hash.
    def uncovered(left,right):
        if left>=right:
            return
        for slot in range(left,right,1800):
            row=db.execute('SELECT hash FROM blocks WHERE slot>=? AND slot<? ORDER BY height LIMIT 1',(slot,right)).fetchone()
            if row:
                epochs.append(row[0])
        row=db.execute('SELECT hash FROM blocks WHERE slot>=? AND slot<? ORDER BY height DESC LIMIT 1',(left,right)).fetchone()
        if row:
            epochs.append(row[0])
    for start,length in cached:
        uncovered(cursor,min(start,last+1))
        cursor=max(cursor,start+length)
    uncovered(cursor,last+1)
    epochs=list(dict.fromkeys(epochs))
    changes=[r[0] for r in db.execute('''SELECT b.hash FROM blocks b JOIN blocks p ON p.height=b.height-1
              LEFT JOIN income i ON b.hash=i.hash WHERE b.balance!=p.balance AND i.hash IS NULL''')]
    if epochs or changes:
        out=subprocess.run([binary,str(ROOT/'events.cjs'),port],input=json.dumps(dict(epochs=epochs,changes=changes)),
                           text=True,stdout=subprocess.PIPE,check=True,timeout=120)
        lines=out.stdout.splitlines()
        if len(lines)!=len(epochs)+len(changes):
            raise ValueError('Incomplete history response')
        with db:
            for line in lines:
                row=json.loads(line)
                if 'hash' in row:
                    db.execute('INSERT OR REPLACE INTO income VALUES(?,?)',(row['hash'],json.dumps(row['amounts'])))
                else:
                    db.execute('INSERT OR REPLACE INTO babe_sessions VALUES(?,?)',(row['start'],row['session']))
                    db.execute('INSERT OR REPLACE INTO epochs VALUES(?,?,?,?)',(row['start'],row['duration'],row['seed'],json.dumps(row['roster'])))
            db.execute('DELETE FROM income WHERE hash NOT IN (SELECT hash FROM blocks)')
            db.execute('DELETE FROM epochs WHERE start+duration<?',(first,))
            db.execute('DELETE FROM babe_sessions WHERE start NOT IN (SELECT start FROM epochs)')

def assigned(seed,slot,size):
    digest=hashlib.blake2b(seed+slot.to_bytes(8,'little'),digest_size=32).digest()
    return int.from_bytes(digest,'big')%size

def report(db):
    head,end,free=db.execute('SELECT height,slot,balance FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
    before=db.execute('SELECT height,slot,balance FROM blocks WHERE slot<=? ORDER BY height DESC LIMIT 1',(end-86400,)).fetchone()
    if not before or before[1]<end-86580:
        raise ValueError('Insufficient archive coverage')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='babe_sessions'").fetchone():
        raise ValueError('Unverified BABE cache')
    sessions=dict(db.execute('SELECT start,session FROM babe_sessions'))
    authors={}
    periods={}
    slots={}
    schedule={}
    participants=set()
    for start,duration,seed,raw in db.execute('SELECT * FROM epochs ORDER BY start'):
        if start>end or start+duration<=end-86399:
            continue
        if start not in sessions:
            raise ValueError('Unverified BABE session')
        roster=json.loads(raw)
        if not roster or len(roster)!=len(set(roster)):
            raise ValueError('Invalid BABE roster')
        participants.update(roster)
        included=ADDRESS in roster
        left,right=max(start,end-86399),min(end+1,start+duration)
        period=dict(session=sessions[start],start=start,end=start+duration,assigned=included,
                    seconds=right-left,authors=len(roster),blocks=0,secondary=0,primary=0,empty=0)
        schedule[start]=period
        seed=bytes.fromhex(seed[2:])
        for slot in range(left,right):
            periods[slot]=start
            authors[slot]=roster
            if included and roster[assigned(seed,slot,len(roster))]==ADDRESS:
                slots[slot]='empty'
    if len(authors)!=86400 or sum(r['seconds'] for r in schedule.values())!=86400:
        raise ValueError('Missing BABE epoch')
    totals=collections.Counter()
    counts=collections.Counter(dict.fromkeys(participants,0))
    ours=[]
    valid=True
    seeds={start:bytes.fromhex(seed[2:]) for start,seed in db.execute('SELECT start,seed FROM epochs')}
    rows=db.execute('''SELECT b.slot,b.kind,b.author,i.amounts FROM blocks b
                       LEFT JOIN income i ON b.hash=i.hash WHERE b.height>? ORDER BY b.height''',(before[0],))
    for slot,kind,index,raw in rows:
        epoch=periods[slot]
        roster=authors[slot]
        if not 0<=index<len(roster):
            raise ValueError('Unknown BABE author index')
        author=roster[index]
        if kind!=1 and assigned(seeds[epoch],slot,len(roster))!=index:
            valid=False
        counts[author]+=1
        if author==ADDRESS:
            ours.append(slot)
            schedule[epoch]["blocks"]+=1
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
    for slot,outcome in slots.items():
        schedule[periods[slot]][outcome]+=1
    import statistics
    return dict(head=head,end=end,start=before[1],balance=free,amounts={k:str(v) for k,v in totals.items()},
                network=sum(counts.values()),median=statistics.median(counts.values()),rank=(1+sum(v>len(ours) for v in counts.values())) if ADDRESS in participants else None,
                sessions=list(schedule.values()),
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
