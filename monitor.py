import issue_watch
import da_http
from versions import latest, recommended, active_image, number as image_version
import json, os, re, subprocess, time, urllib.parse, urllib.request

from config import ROOT, base, cfg, project, binary, name, minimum
node=project+'validator-1'
da=project+'da-validator-1'
prefix=name+' · FLOP Testnet · '

def run(*cmd):
    return subprocess.check_output(cmd,text=True,timeout=18,stderr=subprocess.STDOUT if cmd[:2]==("docker","logs") else subprocess.DEVNULL).strip()

def request(url,data=None):
    with urllib.request.urlopen(url,data,timeout=10) as response:
        return json.load(response)

def notify(message):
    if not cfg.exists():
        return False
    try:
        bot=json.loads(cfg.read_text())
        data=urllib.parse.urlencode(dict(chat_id=bot['chat'],text=prefix+message)).encode()
        return request('https://api.telegram.org/bot'+bot['token']+'/sendMessage',data)['ok']
    except Exception:
        print('Telegram delivery failed')
        return False

def evaluate(s,now):
    issues={}
    if not s['active'] or s['jailed']:
        issues['active']='проверьте активный набор и статус jailed'
    if int(s['sponsored'])<minimum or int(s['stake'])<int(s['minimum']):
        issues['stake']='изменился спонсорский залог или стейк ниже минимума'
    if s['sync'] or s['peers']==0 or now-s['timestamp']>180:
        issues['sync']='проверьте пиры и финализацию'
    ref=s.get('reference')
    if not ref:
        issues['reference']='нет ответа публичного RPC'
    elif not ref['match']:
        issues['fork']='расхождение хеша финализированного блока'
    elif abs(ref['height']-s['block'])>30:
        issues['lag']='расхождение высот более 30 блоков'
    if not s['qualified']:
        issues['fees']='нет допуска к комиссиям inference'
    return issues

def language():
    try:
        lang=json.loads((base/'bot-state.json').read_text())['lang']
        return lang if lang in (0,1,2) else 1
    except (OSError,ValueError,KeyError):
        return 1


def notify_reference(state, issues, unknown, now, lang):
    """Keep raw probe results visible, but debounce external RPC messages only."""
    alerts = state['alerts']
    if 'reference' in unknown:
        # A local outage cannot confirm either a failure or a recovery.
        state.pop('reference_window', None)
        return
    history = state.get('reference_window') or {}
    elapsed = now - history.get('at', -1000)
    if elapsed == 0:
        return
    samples = history.get('samples', '') if 0 < elapsed <= 300 else ''
    # A reachable peer reporting a fork or lag has a separate urgent alert.
    if 'reference' in issues:
        result = 'x'
    elif 'fork' in issues or 'lag' in issues:
        result = '?'
    else:
        result = '.'
    samples = (samples + result)[-10:]
    state['reference_window'] = dict(at=now, samples=samples)
    if 'reference' in alerts:
        if samples.endswith('.....'):
            text = ['✅ Сверка с публичным RPC восстановлена. 5 успешных проверок подряд.',
                    '✅ Public RPC comparison restored. 5 consecutive checks passed.',
                    '✅ Abgleich mit dem öffentlichen RPC wieder möglich. 5 Prüfungen in Folge erfolgreich.'][lang]
            if notify(text):
                del alerts['reference']
        return
    failures = samples.count('x')
    if result == 'x' and (samples.endswith('xxx') or (len(samples) == 10 and failures >= 5)):
        text = [f'⚠️ Сверка с публичным RPC нестабильна. Не удалось сверить блоки в {failures} из {len(samples)} проверок.',
                f'⚠️ Public RPC comparison unstable. {failures} of {len(samples)} block comparisons failed.',
                f'⚠️ Abgleich mit dem öffentlichen RPC instabil. {failures} von {len(samples)} Vergleichen fehlgeschlagen.'][lang]
        if notify(text):
            alerts['reference'] = issues['reference']


def check_authorship(state,snap,now,issues,unknown):
    """Only count uninterrupted observed time in a confirmed BABE assignment."""
    rotation=snap.get('babe') or {}
    cur=rotation.get('current') or {}
    valid=(cur.get('session')==snap.get('session') and type(cur.get('assigned')) is bool
           and cur.get('start',0)<=now<cur.get('start',0)+cur.get('duration',0)
           and -30<=now-snap.get('timestamp',0)<=180 and not snap.get('sync'))
    if not valid:
        state.pop('author_window',None)
        unknown.add('blocks')
        if snap.get('sync'):
            unknown.add('rotation')
        elif not cur or cur.get('session')!=snap.get('session'):
            issues['rotation']='BABE unavailable'
        else:
            unknown.add('rotation')
        return
    if not cur['assigned'] or not snap.get('active') or snap.get('jailed'):
        state.pop('author_window',None)
        return
    old=state.get('author_window') or {}
    continued=(0<=now-old.get('checked',-1000)<=300 and
               (old.get('start')==cur['start'] or old.get('end')==cur['start']))
    since=old['since'] if continued else now
    state['author_window']=dict(start=cur['start'],end=cur['start']+cur['duration'],
                                since=since,checked=now)
    if now-max(since,state.get('proposal_seen',0))>=3600:
        issues['blocks']='BABE assigned without proposals for an hour'

def main():
    statefile=base/'state.json'
    state=json.loads(statefile.read_text()) if statefile.exists() else {}
    alerts=state.setdefault('alerts',{})
    now=int(time.time())
    issues={}
    unknown=set()
    try:
        rpc=run('docker','port',node,'9944/tcp')
        if not re.fullmatch(r'127\.0\.0\.1:\d+',rpc):
            raise ValueError('Unexpected bind')
        snap=json.loads(run(binary,str(ROOT/'snapshot.cjs'),rpc))
        issues.update(evaluate(snap,now))
        previous=state.get('snapshot',{})
        if snap['block']>previous.get('block',0):
            state['advanced']=now
        if now-state.setdefault('advanced',now)>240:
            issues['sync']='финализация остановилась'
        if not snap.get('reference'):
            unknown.update(['fork','lag'])
        if snap['member']!=previous.get('member') and 'member' in previous:
            state['committee_change']=now
        state['snapshot']=snap
        state['last_ok']=now
    except Exception:
        issues['rpc']='нет данных локального RPC'
        unknown.update(['active','stake','sync','fees','reference','fork','lag'])
    if 'rpc' in issues:
        unknown.update(['da_audit','sanctions'])
    elif snap.get('daAudit') is None:
        issues['da_audit']='da_audit'
        unknown.add('sanctions')
    else:
        audit=snap['daAudit']
        if audit['sanctions'] or audit['blacklisted']:
            issues['sanctions']=str((audit['sanctions'],audit['blacklisted']))
    state['http_enabled']=(cfg.parent/'http.enabled').is_file()
    if state['http_enabled']:
        da_http.observe(state,issues,unknown,run,project+'da-ingress-1',now)
    else:
        state.pop('da_http',None)
        for code in (*da_http.CODES,'da_logs'):
            alerts.pop(code,None)
    started=None
    try:
        start=run('docker','inspect','--format','{{.State.StartedAt}}',node)
        import datetime
        started=datetime.datetime.fromisoformat(start.replace('Z','+00:00')).timestamp()
        if run('docker','inspect','--format','{{.State.Running}}',da,project+'da-ingress-1').split()!=['true','true']:
            issues['containers']='DA или nginx остановлен'
        logs=run('docker','logs','--timestamps','--since','15m','--tail','2000',da)
        failures=[line for line in logs.splitlines() if 'list_blob_commitments failed' in line]
        if failures:
            last=failures[-1]
            try:
                stamp=datetime.datetime.fromisoformat(last.split()[0].replace('Z','+00:00'))
                if stamp.tzinfo is None:
                    raise ValueError('Missing timezone')
                state['da_failure']=min(now,int(stamp.timestamp()))
            except (ValueError,OverflowError):
                state['da_failure']=now
            state['da_reason']='15 MiB · #2399' if 'Response is too big' in last else 'RPC'
        if now-state.get('da_failure',0)<1800:
            issues['da']='ошибки чтения списка DA'
        else:
            state.pop('da_reason',None)
        if 'upload refused' in logs or 'pass skipped' in logs:
            issues['da_upload']='пропуск проверок DA или отказ загрузки за 15 мин'
        recent=run('docker','logs','--since','4m',node)
        state['rpc_capacity_errors']=sum('Error serializing response' in row and
                                         'Memory capacity exceeded' in row for row in recent.splitlines())
        state['bans']=len(re.findall(r'(?i)\b(banning|banned)\b',recent))
        proposals=state.setdefault('proposals',{})
        for number,digest in re.findall(r'Pre-sealed block for proposal at (\d+)\. Hash now (0x[a-f0-9]{64})',recent):
            proposals.setdefault(digest,dict(height=int(number),seen=now))
        state.setdefault('observing_since',min((p['seen'] for p in proposals.values()),default=now))
        if 'Pre-sealed block for proposal' in recent:
            state['proposal_seen']=now
        if 'rpc' in issues:
            state.pop('author_window',None)
            unknown.update(['blocks','rotation'])
        else:
            check_authorship(state,snap,now,issues,unknown)
    except Exception:
        issues['docker']='не удалось проверить контейнеры'
        unknown.update(['da','da_upload','blocks','containers','rotation'])
        state.pop('author_window',None)
    if 'rpc' not in issues:
        proposals=state.get('proposals',{})
        try:
            for digest,record in list(proposals.items()):
                if now-record['seen']>86400:
                    del proposals[digest]
                elif 'canonical' not in record and record['height']<=snap['block']:
                    data=json.dumps(dict(jsonrpc='2.0',id=1,method='chain_getBlockHash',params=[record['height']])).encode()
                    req=urllib.request.Request('http://'+rpc,data,{'Content-Type':'application/json'})
                    result=request(req)['result']
                    if not re.fullmatch(r'0x[a-f0-9]{64}',result):
                        raise ValueError('Invalid hash')
                    record['canonical']=result==digest
            accepted=sum(r.get('canonical',False) for r in proposals.values())
            resolved=sum('canonical' in r for r in proposals.values())
            state['observed_24h']={'finalized':accepted,'resolved':resolved}
            if started and snap['version']!=state.get('confirmed_version'):
                heights=[r['height'] for r in proposals.values() if r.get('canonical') and r['seen']>=started]
                confirmation=['Блок финализирован','Block finalized','Block finalisiert'][language()]
                if heights and notify(f"✅ {snap['version']} · {confirmation} #{min(heights)}"):
                    state['confirmed_version']=snap['version']
            checked=sorted((r for r in proposals.values() if 'canonical' in r),key=lambda r:r['height'])
            if len(checked)>=15 and not any(r['canonical'] for r in checked[-15:]):
                issues['canonical']='последние 15 предложений не вошли в цепочку'
            elif not checked:
                unknown.add('canonical')
        except Exception:
            unknown.add('canonical')
            issues['hashes']='не удалось сверить хеши'
    else:
        unknown.update(['canonical','hashes'])
    try:
        refs=run('docker','inspect','--format','{{.Config.Image}}',node,da).splitlines()
        state['installed']=dict(zip(['node','daValidator'],refs,strict=True))
        state['installed_at']=now
    except Exception:
        unknown.add('version')
        issues['images']='не удалось прочитать версии Docker'
    try:
        issue_watch.refresh(state, request, now)
    except Exception:
        unknown.add('release')
        issues['github']='проверка обсуждения FLOP недоступна'
    if now-state.get('release_check',0)>=21600 or state.get('watch_revision')!=5:
        try:
            state['bundle']=latest()
            state['release_check']=now
            state['watch_revision']=5
        except Exception:
            issues['github']='проверка выпусков FLOP недоступна'
    if now-state.get('active_checked',-3600)>=3600 and now-state.get('active_attempt',-600)>=600:
        state['active_attempt']=now
        try:
            current=active_image()
            previous=recommended(active=state.get('active_image'))['node']
            if image_version(current)<=image_version(previous) and current!=previous:
                raise ValueError('Unexpected downgrade or replacement')
            state.update(active_image=current,active_checked=now)
            state.pop('active_failed',None)
        except Exception:
            state['active_failed']=True
    if state.get('active_failed'):
        issues['active_docs']='active_docs'
    state['latest']=recommended(active=state.get('active_image'))
    target=state['latest']['node']
    if 'images' in issues:
        unknown.add('version')
    elif state['installed']['node']!=target:
        issues['version']=target
    elif state.get('active_failed') or 'active_checked' not in state:
        unknown.add('version')
    if state.get('release'):
        issues['release']=state['release']
    try:
        stats=json.loads((base/'statistics.json').read_text())
        if now-stats['end']>600:
            issues['history']='статистика старше 10 минут'
    except (OSError,ValueError,KeyError):
        stats=None
        issues['history']='статистика недоступна'
    state.update(checked=now,issues=issues)
    if 'da' in alerts and 'da' in issues:
        alerts['da']=issues['da']
    from ui import alert_text, daily
    lang=language()
    notify_reference(state, issues, unknown, now, lang)
    for key,msg in issues.items():
        if key == 'reference':
            continue
        detail=''
        if key=='version':
            from ui import tag
            detail=f"\nValidator · {tag(state['installed']['node'])} / {tag(target)}"
        if key in ('da_rate','da_server'):
            detail='\n'+da_http.summary(state['da_http'],lang)
        if alerts.get(key)!=msg and notify('⚠️ '+alert_text(key,lang)+detail):
            alerts[key]=msg
    for key in list(alerts):
        if key == 'reference':
            continue
        if key not in issues and key not in unknown and notify(alert_text(key,lang,recovered=True)):
            del alerts[key]
    state['telegram_configured']=cfg.exists()
    moscow=time.gmtime(now+10800)
    day=time.strftime('%Y-%m-%d',moscow)
    if (cfg.parent/'daily.enabled').exists() and state.get('daily')!=day and moscow.tm_hour==9 and not {'history','rpc'} & issues.keys():
        if notify(daily(state,stats,lang)):
            state['daily']=day
    issue_watch.deliver(state, notify, lang)
    tmp=statefile.with_suffix('.tmp')
    tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2))
    os.replace(tmp,statefile)
    print('block',state.get('snapshot',{}).get('block'),'issues',sorted(issues))
    if 'reference' in issues:
        print('Reference probe:', snap.get('referenceFailure') or 'unknown')

if __name__=='__main__':
    main()
