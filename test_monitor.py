import issue_watch
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import os
test_home = tempfile.TemporaryDirectory()
os.environ['FLOP_HOME'] = test_home.name
Path(test_home.name,'config.json').write_text(json.dumps(dict(
    address='5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM',
    project='demo',disk=test_home.name,name='Demo')))
import bot,monitor,ui,versions,config

class Checks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.now=1797161000
        self.sent=[]
        self.logs=''
        self.http='da_http read 200 200'
        (self.base/'http.enabled').touch()
        self.down=False
        self.rpc_failure=False
        self.images=dict(node=versions.APPROVED_NODE,daValidator='demo:v1')
        self.node_logs=''
        self.snap=dict(active=True,jailed=False,qualified=True,stake=str(1320000*10**18),
                       minimum=str(1200000*10**18),sponsored=str(1320000*10**18),session=455,
                       block=101,version='test',sync=False,peers=10,reference=dict(height=101,common=101,match=True),
                       daAudit=dict(issued="0",passed="0",missed="0",enacted="0",score="0",bytes="1",sanctions=0,blacklisted=False),committeeSize=100,member=False,vouchers=[],validatorCount=241)
        for k,v in dict(base=self.base,cfg=self.base/'telegram.json',run=self.fake,notify=lambda x:self.sent.append(x) is None,
                        active_image=lambda:versions.APPROVED_NODE,latest=lambda:self.images,request=lambda url:{'state':'open','comments':0}).items():
            ctx=patch.object(monitor,k,v)
            ctx.start()
            self.addCleanup(ctx.stop)

    def fake(self,*args):
        if args[0]==monitor.binary:
            if self.rpc_failure: raise TimeoutError
            return json.dumps(dict(self.snap,timestamp=self.now))
        if args[1]=='port': return '127.0.0.1:12345'
        if args[1]=='logs': return self.logs if args[-1]==monitor.da else self.http if args[-1].endswith('ingress-1') else self.node_logs
        if 'StartedAt' in args[3]: return '2026-12-12T00:00:00Z'
        if 'Running' in args[3]: return 'false true' if self.down else 'true true'
        return '\n'.join(self.images.values())

    def poll(self):
        self.snap['block']+=1
        self.snap.setdefault('babe',dict(current=dict(start=self.now-60,duration=3600,session=self.snap['session'],assigned=False,count=32,index=None)))
        (self.base/'statistics.json').write_text(json.dumps({'end':self.now}))
        with patch('monitor.time.time',return_value=self.now),patch('builtins.print'):
            monitor.main()
        return json.loads((self.base/'state.json').read_text())


    def test_rebuild_unverified_roster(self):
        import history,sqlite3,subprocess
        with sqlite3.connect(':memory:') as db:
            db.executescript('''
                CREATE TABLE blocks(height INTEGER PRIMARY KEY,hash TEXT,slot INTEGER,kind INTEGER,author INTEGER,balance TEXT);
                INSERT INTO blocks VALUES(1,'a',1,1,0,'0'),(2,'b',3601,1,0,'0'),(3,'c',7201,1,0,'0');
                CREATE TABLE epochs(start INTEGER PRIMARY KEY,duration INTEGER,seed TEXT,roster TEXT);
                INSERT INTO epochs VALUES(0,3600,'0x00','["one"]'),(3600,3600,'0x00','["wrong"]'),(7200,3600,'0x00','["two"]');
            ''')
            db.executescript('''
                CREATE TABLE babe_sessions(start INTEGER PRIMARY KEY,session INTEGER NOT NULL);
                INSERT INTO babe_sessions VALUES(0,0),(7200,2);
            ''')
            row=dict(start=3600,duration=3600,session=1,seed='0x00',roster=['right'])
            with patch('history.subprocess.run') as run:
                run.side_effect=subprocess.CalledProcessError(1,'node')
                with self.assertRaises(subprocess.CalledProcessError):
                    history.enrich(db,'demo')
                self.assertEqual(db.execute('SELECT count(*) FROM babe_sessions').fetchone()[0],2)
                run.side_effect=None
                run.return_value.stdout=''
                with self.assertRaisesRegex(ValueError,'Incomplete'):
                    history.enrich(db,'demo')
                run.return_value.stdout=json.dumps(row)
                history.enrich(db,'demo')
                self.assertEqual(json.loads(run.call_args.kwargs['input'])['epochs'],['b'])
                self.assertEqual(json.loads(db.execute('SELECT roster FROM epochs WHERE start=3600').fetchone()[0]),['right'])
                run.reset_mock()
                history.enrich(db,'demo')
                run.assert_not_called()

    def test_rotated_history(self):
        import history,sqlite3
        db=sqlite3.connect(':memory:')
        db.executescript("""
            CREATE TABLE blocks(height INTEGER PRIMARY KEY,hash TEXT,slot INTEGER,kind INTEGER,author INTEGER,balance TEXT);
            INSERT INTO blocks VALUES(1,'a',0,1,0,'0'),(2,'b',100,1,1,'5'),(3,'c',86399,1,0,'5'),(4,'d',86400,1,0,'16');
            CREATE TABLE epochs(start INTEGER PRIMARY KEY,duration INTEGER,seed TEXT,roster TEXT);
            CREATE TABLE babe_sessions(start INTEGER PRIMARY KEY,session INTEGER NOT NULL);
            CREATE TABLE income(hash TEXT PRIMARY KEY,amounts TEXT);
            INSERT INTO income VALUES('b','{"deposit":"5"}'),('d','{"deposit":"11"}');
        """)
        for num,auth in enumerate([['other',history.ADDRESS],['other'],[history.ADDRESS]]):
            start=[0,3600,86400][num]
            db.execute('INSERT INTO epochs VALUES(?,?,?,?)',(start,[3600,82800,3600][num],'0x'+'00'*32,json.dumps(auth)))
            db.execute('INSERT INTO babe_sessions VALUES(?,?)',(start,num))
        stats=history.report(db)
        self.assertEqual(stats['amounts']['other'],'0')
        self.assertEqual(stats['amounts']['fees'],'16')
        self.assertEqual(stats['blocks']['24'],2)
        self.assertEqual(stats['operators'],2)
        self.assertEqual([r['seconds'] for r in stats['sessions']],[3599,82800,1])
        self.assertEqual([r['blocks'] for r in stats['sessions']],[1,0,1])
        self.assertEqual(stats['sessions'][1]['empty'],0)
        db.execute('UPDATE blocks SET author=1 WHERE height=3')
        with self.assertRaisesRegex(ValueError,'Unknown BABE author'):
            history.report(db)
        db.execute('DELETE FROM babe_sessions WHERE start=3600')
        with self.assertRaisesRegex(ValueError,'Unverified BABE'):
            history.report(db)

    def test_rotation_recovers_legacy_alert(self):
        (self.base/'state.json').write_text(json.dumps({'alerts':{'blocks':'old'},'proposal_seen':self.now-4000}))
        out=self.poll()
        self.assertNotIn('blocks',out['issues'])
        self.assertNotIn('blocks',out['alerts'])
        self.assertEqual(len(self.sent),1)
        self.poll()
        self.assertEqual(len(self.sent),1)

    def test_rotation_continuous_and_gap(self):
        st={'proposal_seen':0}
        def tick(t,assignment=True,seen=None):
            if seen is not None:st['proposal_seen']=seen
            issues,unknown={},set()
            epoch=t//3600
            cur=dict(session=epoch,start=epoch*3600,duration=3600,assigned=assignment)
            s=dict(session=epoch,timestamp=t,active=True,jailed=False,babe=dict(current=cur))
            monitor.check_authorship(st,s,t,issues,unknown)
            return 'blocks' in issues
        self.assertFalse(tick(3500,False))
        for t in range(3600,7200,120):
            self.assertFalse(tick(t))
        self.assertTrue(tick(7200))
        self.assertFalse(tick(7320,seen=7310))
        self.assertFalse(tick(10900))
        self.assertFalse(tick(11020))
        self.assertFalse(tick(11140,False))
        self.assertNotIn('author_window',st)

    def test_rotation_unknown_preserves_alert(self):
        self.snap['babe']=None
        (self.base/'state.json').write_text(json.dumps({'alerts':{'blocks':'old'}}))
        out=self.poll()
        self.assertIn('rotation',out['issues'])
        self.assertIn('blocks',out['alerts'])
        self.assertNotIn('blocks',out['issues'])
        self.assertNotIn('author_window',out)

    def test_rotation_countdown_and_expiry(self):
        cur=dict(session=455,start=self.now-30,duration=3600,assigned=False,count=32,index=None)
        nxt=dict(session=456,start=self.now+3570,duration=3600,assigned=True,count=32,index=0)
        self.snap['babe']=dict(current=cur,next=nxt)
        out=self.poll()
        for lang in range(3):
            with patch('ui.time.time',return_value=self.now):
                text=ui.render('rotation',lang,out)
                self.assertIn('#455',text)
                self.assertIn('#456',text)
                self.assertIn('59:30',text)
                self.assertIn('✅',text)
                self.assertIn('59:30',ui.render('status',lang,out))
            with patch('ui.time.time',return_value=self.now+3571):
                text=ui.render('rotation',lang,out)
                self.assertNotIn('59:30',text)
                self.assertNotIn('#455',text)
        self.snap['babe']['next']=None
        with patch('ui.time.time',return_value=self.now):
            self.assertIn('состав неизвестен',ui.render('rotation',0,self.poll()))

    def test_unassigned_sessions_excluded_from_rate(self):
        stats=dict(end=self.now,secondary={},sessions=[
            dict(start=0,end=3600,session=71,assigned=True,seconds=3600,blocks=5,secondary=4,empty=1,primary=3),
            dict(start=3600,end=7200,session=72,assigned=False,seconds=3600,blocks=0,secondary=0,empty=0,primary=0)])
        with patch('ui.time.time',return_value=self.now):
            text=ui.render('rotation',1,self.poll(),stats)
            self.assertIn('5.00',text)
            self.assertIn('4/5 (80.0%)',text)
            self.assertNotIn('#72 ·',text)
            self.assertIn('1/2',text)

    def test_all_buttons_and_languages(self):
        state=self.poll()
        stats=sample_report()
        for lang in range(3):
            keys=[b for row in ui.keyboard(lang)['inline_keyboard'] for b in row]
            self.assertEqual(len(keys),18)
            for button in keys:
                key=button['callback_data']
                update={'callback_query':{'from':{'id':5},'message':{'chat':{'id':5}},'data':key}}
                self.assertEqual(bot.action(update,5),key)
                self.assertIsNone(bot.action(update,9))
                self.assertIn(button['text'],ui.render(key,lang,state,stats))
                self.assertLess(len(ui.render(key,lang,state,stats)),4096)
            self.assertIn('FLOP',ui.daily(state,stats,lang))

    def test_down_and_recovery(self):
        self.down=True
        self.assertIn('containers',self.poll()['alerts'])
        self.down=False
        self.assertNotIn('containers',self.poll()['alerts'])
        self.assertEqual(len(self.sent),2)

    def test_rpc_keeps_unknown(self):
        self.snap['active']=False
        self.poll()
        self.rpc_failure=True
        self.assertEqual(set(self.poll()['alerts']),{'active','rpc'})
        self.rpc_failure=False
        self.snap['active']=True
        self.assertFalse(self.poll()['alerts'])

    def test_public_rpc(self):
        self.snap['reference']['match']=False
        self.assertIn('fork',self.poll()['alerts'])
        self.snap['reference']=None
        state=self.poll()
        self.assertIn('reference',state['issues'])
        self.assertEqual(set(state['alerts']),{'fork'})
        self.snap['reference']=dict(height=105,common=104,match=True)
        self.assertFalse(self.poll()['alerts'])

    def probe(self, status):
        self.now += 120
        self.rpc_failure = status == 'local'
        self.snap['reference'] = None if status == 'miss' else dict(
            height=self.snap['block']+1, common=self.snap['block']+1, match=status != 'fork')
        return self.poll()

    def test_reference_short_blips_visible_without_notifications(self):
        for _ in range(2):
            self.assertIn('reference', self.probe('miss')['issues'])
        self.assertNotIn('reference', self.probe('ok')['issues'])
        self.assertFalse(self.sent)

    def test_reference_persistent_failure_and_stable_recovery(self):
        for _ in range(8):
            self.probe('miss')
        self.assertEqual(len(self.sent), 1)
        for status in ['ok']*4 + ['miss'] + ['ok']*4:
            self.assertIn('reference', self.probe(status)['alerts'])
        self.assertNotIn('reference', self.probe('ok')['alerts'])
        self.probe('ok')
        self.assertEqual(len(self.sent), 2)
        self.assertIn('✅', self.sent[-1])

    def test_reference_alternating_failures(self):
        for _ in range(10):
            self.probe('ok')
            self.probe('miss')
        self.assertEqual(len(self.sent), 1)
        self.assertIn('5', self.sent[0])
        self.assertIn('10', self.sent[0])

    def test_reference_local_outage_and_gap(self):
        self.probe('miss')
        self.probe('miss')
        self.now += 600
        self.assertNotIn('reference', self.probe('miss')['alerts'])
        self.assertIn('rpc', self.probe('local')['alerts'])
        self.probe('miss')
        self.assertNotIn('reference', self.probe('miss')['alerts'])
        self.assertIn('reference', self.probe('miss')['alerts'])
        for _ in range(4):
            self.probe('ok')
        self.assertEqual(set(self.probe('local')['alerts']), {'reference','rpc'})
        self.assertIn('reference', self.probe('ok')['alerts'])
        self.assertEqual(set(self.probe('fork')['alerts']), {'reference','fork'})

    def test_reference_delivery_retry(self):
        self.probe('miss')
        self.probe('miss')
        with patch('monitor.notify',return_value=False):
            self.assertNotIn('reference',self.probe('miss')['alerts'])
        self.assertIn('reference', self.probe('miss')['alerts'])
        for _ in range(4):
            self.probe('ok')
        with patch('monitor.notify',return_value=False):
            self.assertIn('reference', self.probe('ok')['alerts'])
        self.assertNotIn('reference', self.probe('ok')['alerts'])
        self.assertEqual(len(self.sent), 2)

    def test_reference_existing_alert_upgrade(self):
        (self.base/'state.json').write_text(json.dumps({'alerts': {'reference':'legacy'}}))
        self.probe('miss')
        for _ in range(4):
            self.probe('ok')
        self.assertFalse(self.sent)
        self.probe('ok')
        self.assertEqual(len(self.sent), 1)
        self.assertIn('✅', self.sent[0])

    def test_no_peers(self):
        self.snap['peers']=0
        s=self.poll()
        self.assertIn('sync',s['issues'])
        self.assertNotIn('Синхронизация · ✅',ui.render('sync',0,s))

    def test_da_dedup(self):
        self.logs='list_blob_commitments failed Response is too big'
        self.poll()
        self.logs='list_blob_commitments failed send RPC'
        self.poll()
        self.assertEqual(len(self.sent),1)
        self.logs=''
        self.now+=1801
        self.assertNotIn('da',self.poll()['alerts'])
        self.assertIn('Success unverified',self.sent[-1])

    def test_da_log_time(self):
        from datetime import datetime,timezone
        stamp=datetime.fromtimestamp(self.now-810,timezone.utc).isoformat()
        self.logs=f'{stamp} list_blob_commitments failed Response is too big\n{stamp} list_blob_commitments failed send RPC'
        state=self.poll()
        self.assertEqual(state['da_failure'],self.now-810)
        self.assertEqual(state['da_reason'],'RPC')
        self.now+=60
        self.poll()
        self.logs=''
        self.now+=929
        self.assertIn('da',self.poll()['alerts'])
        self.now+=1
        self.assertNotIn('da',self.poll()['alerts'])
        self.assertEqual(len(self.sent),2)

    def test_dashboard_no_data(self):
        with patch.object(bot,'base',self.base):
            for raw in (None,'{','[]','{"end": 1}'):
                if raw:
                    for f in ('state.json','statistics.json'):
                        (self.base/f).write_text(raw)
                for lang in range(3):
                    for key in ui.labels:
                        self.assertTrue(bot.dashboard(key,lang))

    def test_rejected_reply_does_not_block_queue(self):
        from urllib.error import HTTPError
        from types import SimpleNamespace
        fake=SimpleNamespace(read_text=lambda:'{"chat":5}')
        def send(b,method,**data):
            if method=='getUpdates':
                if data['offset']: raise KeyboardInterrupt
                return [dict(update_id=i,message={'chat':{'id':5},'from':{'id':5},'text':'/status'}) for i in (1,2)]
            if not self.sent:
                self.sent.append('rejected')
                raise HTTPError('',400,'bad request',{},None)
            self.sent.append('sent')
        with patch.object(bot,'cfg',fake),patch.object(bot,'prefs',self.base/'prefs'),patch.object(bot,'telegram',send),patch('builtins.print'):
            with self.assertRaises(KeyboardInterrupt):
                bot.main()
            self.assertEqual(self.sent,['rejected','sent'])
            self.assertEqual(json.loads(bot.prefs.read_text())['offset'],3)

    def test_http_breakdown(self):
        import da_http
        rows=['da_http read 200 200','da_http read 404 404','da_http read 429 -',
              'da_http read 429 429','da_http write 502 502','da_http write 200 200',
              'other untrusted da_http read 429 429','da_http other 404 -']
        sample=da_http.aggregate('\n'.join(rows),self.now)
        self.assertEqual(sample['read'],dict(total=4,ok=1,missing=1,limited=2,upstream=1,errors=0))
        self.assertEqual(sample['write']['errors'],1)
        for lang in range(3):
            self.assertIn('50.00%',da_http.summary(sample,lang))
        with self.assertRaises(ValueError):
            da_http.aggregate('da_http read 200 200\n'*50000,self.now)

    def test_rate_threshold_and_recovery(self):
        self.http='da_http read 429 429\n'*4
        self.assertFalse(self.poll()['alerts'])
        self.http='da_http read 429 429\n'*5+'da_http read 200 200\n'*95
        self.assertIn('da_rate',self.poll()['alerts'])
        self.poll()
        self.assertEqual(len(self.sent),1)
        self.http='da_http write 200 200'
        self.assertIn('da_rate',self.poll()['alerts'])
        self.http='da_http read 200 200'
        self.assertFalse(self.poll()['alerts'])
        self.assertEqual(len(self.sent),2)

    def test_da_logs_missing(self):
        self.http='da_http write 503 503\n'*6
        self.assertIn('da_server',self.poll()['alerts'])
        self.http=''
        self.assertEqual(set(self.poll()['alerts']),{'da_server','da_no_http'})
        with patch('da_http.aggregate',side_effect=ValueError):
            self.assertEqual(set(self.poll()['alerts']),{'da_server','da_no_http','da_logs'})
        self.http='da_http write 200 200'
        self.assertFalse(self.poll()['alerts'])

    def test_sanctions_not_inferred_from_429(self):
        self.http='da_http read 429 429\n'*12
        self.assertEqual(set(self.poll()['alerts']),{'da_rate'})
        self.snap['daAudit']['sanctions']=1
        self.assertIn('sanctions',self.poll()['alerts'])
        self.snap['daAudit']=None
        self.assertEqual(set(self.poll()['alerts']),{'da_rate','da_audit','sanctions'})
        self.snap['daAudit']=dict(sanctions=0,blacklisted=False)
        self.assertEqual(set(self.poll()['alerts']),{'da_rate'})

    def test_optional_log_disabled(self):
        (self.base/'http.enabled').unlink()
        self.http=''
        result=self.poll()
        self.assertNotIn('da_http',result)
        self.assertFalse(result['alerts'])

    def issue_api(self, total, replies, closed=False):
        def fetch(url):
            if url == issue_watch.API:
                return {'comments':total, 'state':'closed' if closed else 'open'}
            page=int(url.split('&page=')[1])
            self.assertEqual(url, f'{issue_watch.API}/comments?per_page=100&page={page}')
            return [dict(id=i, body='same', user={'login':'sv' if i in replies else 'other'},
                         created_at='2026-12-08T00:00:00Z',updated_at='2026-12-08T00:00:00Z')
                    for i in range(100*(page-1)+1,min(total,100*page)+1)]
        return fetch

    def test_legacy_alert_and_multiple_identical_replies(self):
        legacy=issue_watch.LEGACY
        (self.base/'state.json').write_text(json.dumps({
            'release':legacy,'release_check':self.now-10,'alerts':{'release':legacy}}))
        with patch('monitor.request',side_effect=self.issue_api(201,{84,101,201})) as calls:
            first=self.poll()
            self.assertEqual(calls.call_count,4)
            self.assertEqual(first['issue_2399_baseline'],84)
            self.assertEqual(first['last_delivered_sv_comment_id'],101)
            self.assertEqual(first['pending_sv_comments'],[201])
            self.assertNotIn('release',first['alerts'])
            self.assertEqual(self.poll()['last_delivered_sv_comment_id'],201)
            self.assertEqual(self.poll()['pending_sv_comments'],[])
            self.assertEqual(calls.call_count,4)
            self.now+=21600
            self.assertEqual(self.poll()['pending_sv_comments'],[])
        self.assertEqual([s.split('#issuecomment-')[-1] for s in self.sent if '#issuecomment-' in s],['101','201'])

    def test_issue_telegram_retry_before_next_refresh(self):
        with patch('monitor.request',side_effect=self.issue_api(102,{4,102})):
            with patch('monitor.notify',return_value=False):
                failed=self.poll()
        self.assertNotIn('last_delivered_sv_comment_id',failed)
        self.assertEqual(failed['pending_sv_comments'],[102])
        with patch('monitor.request',side_effect=AssertionError):
            saved=self.poll()
        self.assertEqual(saved['last_delivered_sv_comment_id'],102)
        self.assertEqual(saved['pending_sv_comments'],[])
        self.assertTrue(self.sent[-1].endswith('#issuecomment-102'))

    def test_issue_incomplete_or_duplicate_page_keeps_cursor(self):
        state={'alerts':{},'issue_2399_baseline':0,'last_delivered_sv_comment_id':56,
               'pending_sv_comments':[57,58],'issue_2399_checked':1}
        fetch=self.issue_api(101,{56,57,58,99,101})
        for last in ([],[{'id':99,'user':None}],None):
            with self.assertRaises(ValueError):
                issue_watch.refresh(state,lambda u:last if u.endswith('page=2') else fetch(u),self.now)
            self.assertEqual(state['issue_2399_checked'],1)
            self.assertEqual(state['pending_sv_comments'],[57,58])
            self.assertEqual(state['last_delivered_sv_comment_id'],56)

    def test_issue_closed_independently_and_reopened(self):
        with patch('monitor.request',side_effect=self.issue_api(100,{100},closed=True)):
            state=self.poll()
        self.assertEqual(state['alerts']['release'],issue_watch.CLOSED)
        self.assertEqual(state['last_delivered_sv_comment_id'],100)
        self.now+=21600
        with patch('monitor.request',side_effect=self.issue_api(101,{100})):
            state=self.poll()
        self.assertNotIn('release',state['alerts'])
        self.assertEqual(len([s for s in self.sent if '#issuecomment-' in s]),1)

    def test_issue_migration_does_not_replay_old_messages(self):
        old=issue_watch.LEGACY
        state={'alerts':{'release':old},'release_check':self.now}
        issue_watch.refresh(state,self.issue_api(104,{1,84}),self.now)
        self.assertNotIn('last_delivered_sv_comment_id',state)
        self.assertEqual(state['pending_sv_comments'],[])
        self.assertEqual(state['issue_2399_baseline'],84)
        issue_watch.refresh(state,self.issue_api(105,{1,84,105}),self.now+21600)
        self.assertEqual(state['pending_sv_comments'],[105])

    def test_issue_alert_survives_release_fetch_failure(self):
        with patch('monitor.request',side_effect=self.issue_api(101,{101})),patch('monitor.latest',side_effect=TimeoutError):
            state=self.poll()
        self.assertIn('github',state['issues'])
        self.assertEqual(state['last_delivered_sv_comment_id'],101)

    def test_issue_retries_after_api_failure(self):
        with patch('monitor.request',side_effect=TimeoutError):
            state=self.poll()
        self.assertNotIn('issue_2399_checked',state)
        self.assertIn('github',state['issues'])
        with patch('monitor.request',side_effect=self.issue_api(102,{101})):
            state=self.poll()
        self.assertEqual(state['last_delivered_sv_comment_id'],101)
        self.assertNotIn('github',state['issues'])

    def test_old_bundle_and_new_da_do_not_override_active_node(self):
        bundle={'node':versions.APPROVED_NODE.replace('925','790'),'daValidator':'demo:v2'}
        with patch('monitor.latest',return_value=bundle):
            state=self.poll()
        self.assertNotIn('version',state['issues'])
        self.assertEqual(state['latest'],{'node':versions.APPROVED_NODE})
        self.assertEqual(state['bundle'],bundle)

    def test_active_update_once_and_recovery(self):
        new=versions.APPROVED_NODE.replace('925','999')
        with patch('monitor.active_image',return_value=new):
            state=self.poll()
        self.assertIn('version',state['alerts'])
        self.poll()
        self.assertEqual(sum('v0.1.999' in msg for msg in self.sent),1)
        self.images['node']=new
        self.assertNotIn('version',self.poll()['alerts'])

    def test_active_docs_fail_closed(self):
        self.images['node']=versions.APPROVED_NODE.replace('925','790')
        with patch('monitor.latest',side_effect=TimeoutError):
            state=self.poll()
        self.assertIn('version',state['alerts'])
        self.assertIn('github',state['issues'])
        self.images['node']=versions.APPROVED_NODE
        for response in (self.images['node'].replace('925','790'),self.images['node'][:-1]+'1','bad'):
            self.now+=3700
            with patch('monitor.active_image',return_value=response):
                state=self.poll()
            self.assertIn('active_docs',state['issues'])
            self.assertIn('version',state['alerts'])
            self.assertEqual(state['latest']['node'],versions.APPROVED_NODE)
        self.now+=610
        self.assertNotIn('version',self.poll()['alerts'])

    def test_active_parser(self):
        ref=versions.APPROVED_NODE
        html='<h2 id="upgrade">7. Upgrade</h2>Every active Testnet validator must run node <code>v0.1.925</code>.<pre>new='+ref+'</pre>'
        self.assertEqual(versions.parse_active(html),ref)
        for bad in (html.replace('925','926',1),html.replace('sha256:', 'sha256:f'),html.replace('ghcr.io','example.org'),html+' new='+ref,html.replace('upgrade','install'),html+html):
            with self.assertRaises(ValueError):
                versions.parse_active(bad)

    def test_missing_da_load_preserves_sanctions(self):
        self.snap['daAudit'].update(issued='5',passed='3',missed='2',bytes=None,sanctions=1)
        self.node_logs='Error serializing response: Error("Memory capacity exceeded")\nother error'
        state=self.poll()
        self.assertIn('sanctions',state['issues'])
        self.assertNotIn('da_audit',state['issues'])
        self.assertEqual(state['rpc_capacity_errors'],1)
        with patch('ui.time.time',return_value=self.now):
            for lang in range(3):
                text=ui.render('da',lang,state)
                self.assertIn('5 / 3 / 2',text)
                self.assertNotIn('0.00 GB',text)
                self.assertIn('✅ Validator',ui.render('version',lang,state))

    def test_telegram_retry(self):
        self.down=True
        with patch('monitor.notify',return_value=False):
            self.assertFalse(self.poll()['alerts'])
        self.assertIn('containers',self.poll()['alerts'])

    def test_stale(self):
        self.assertIn('sync',monitor.evaluate(dict(self.snap,timestamp=self.now-181),self.now))
        self.snap['reference']['height']=500
        self.assertIn('lag',self.poll()['issues'])

    def test_stake(self):
        self.snap.update(sponsored='0',stake='1',jailed=True)
        self.assertEqual(set(self.poll()['issues']),{'stake','active'})

    def test_report_once(self):
        self.now=1797141600
        self.assertEqual(__import__('time').gmtime(self.now+10800).tm_hour,9)
        self.poll()
        self.assertFalse(self.sent)
        (self.base/'daily.enabled').touch()
        with patch('ui.daily',return_value='report'):
            self.poll()
            self.poll()
        self.assertEqual(self.sent,['report'])

    def test_address(self):
        self.assertTrue(config.ACCOUNT.endswith('00'*32))
        with self.assertRaises(ValueError):
            config.storage_key(config.ADDRESS[:-1]+'A')

    def test_sponsored_optional(self):
        self.snap.update(sponsored='0')
        self.assertNotIn('stake',self.poll()['issues'])
        with patch('monitor.minimum',1):
            self.assertIn('stake',self.poll()['issues'])

    def test_archived_amounts(self):
        sample_report(self)

def sample_report(check=None):
        import history,sqlite3
        db=sqlite3.connect(':memory:')
        db.executescript('''
            CREATE TABLE blocks(height INTEGER PRIMARY KEY,hash TEXT,slot INTEGER,kind INTEGER,author INTEGER,balance TEXT);
            INSERT INTO blocks VALUES(1,'a',0,1,0,'0'),(2,'b',86400,2,0,'11');
            CREATE TABLE epochs(start INTEGER PRIMARY KEY,duration INTEGER,seed TEXT,roster TEXT);
            CREATE TABLE income(hash TEXT PRIMARY KEY,amounts TEXT);
        ''')
        db.execute('INSERT INTO income VALUES(?,?)',('b',json.dumps({'deposit':'11'})))
        db.executemany('INSERT INTO epochs VALUES(?,?,?,?)',[(i,3600,'0x'+'00'*32,json.dumps([config.ADDRESS])) for i in range(0,86401,3600)])
        db.execute('CREATE TABLE babe_sessions(start INTEGER PRIMARY KEY,session INTEGER NOT NULL)')
        db.execute('INSERT INTO babe_sessions SELECT start,start/3600 FROM epochs')
        db.commit()
        self=check
        stats=history.report(db)
        if check is None: return stats
        self.assertIsNotNone(stats['secondary'])
        self.assertEqual(stats['amounts']['other'],'0')
        self.assertGreater(stats['blocks']['24'],0)
        with db:
            db.execute("UPDATE income SET amounts=? WHERE hash=(SELECT hash FROM income JOIN blocks USING(hash) ORDER BY height DESC LIMIT 1)",(json.dumps({'in':'20','out':'5','paid':'2','consensus':'11','inference':'9'}),))
            test=history.report(db)
            db.rollback()
        self.assertEqual(test['amounts']['in'],'20')
        self.assertEqual(test['amounts']['inference'],'9')
        self.assertEqual(test['amounts']['consensus'],'11')
        self.assertEqual(test['amounts']['out'],'5')
        self.assertEqual(test['amounts']['paid'],'2')
        self.assertEqual(history.report(db),stats)
        db.execute('DROP TABLE babe_sessions')
        with self.assertRaisesRegex(ValueError,'Unverified BABE cache'):
            history.report(db)

if __name__=='__main__':
    unittest.main()
