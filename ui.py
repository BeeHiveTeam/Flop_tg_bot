import da_http
from config import name as operator_name, disk, home
import shutil
import time
from decimal import Decimal

labels={
 'status':'📟 Статус|📟 Status|📟 Status',
 'validator':'🏛 Валидатор|🏛 Validator|🏛 Validator',
 'sync':'🔄 Синхронизация|🔄 Sync|🔄 Sync',
 'peers':'🌐 Пиры|🌐 Peers|🌐 Peers',
 'blocks':'🧱 Блоки|🧱 Blocks|🧱 Blöcke',
 'efficiency':'📊 Эффективность|📊 Performance|📊 Leistung',
 'rewards':'💰 Награды|💰 Rewards|💰 Erträge',
 'stake':'💎 Делегации|💎 Delegations|💎 Delegationen',
 'vouchers':'🎟 Ваучеры|🎟 Vouchers|🎟 Gutscheine',
 'rotation':'🔁 Ротация BABE|🔁 BABE rotation|🔁 BABE-Rotation',
 'committee':'👥 Комитет|👥 Committee|👥 Ausschuss',
 'version':'🧩 Версии|🧩 Versions|🧩 Versionen',
 'disk':'💾 Диск|💾 Disk|💾 Speicher',
 'da':'🛡 DA|🛡 DA|🛡 DA',
 'errors':'⚠️ Ошибки|⚠️ Alerts|⚠️ Meldungen',
 'stats':'📈 Статистика|📈 Statistics|📈 Statistik',
 'help':'❓ Помощь|❓ Help|❓ Hilfe',
 'lang':'🌍 Русский → English|🌍 English → Deutsch|🌍 Deutsch → Русский'}
alerts={
 'da_rate':'DA · ≥5% HTTP 429 за 5 мин|DA · ≥5% HTTP 429 in 5 min|DA · ≥5% HTTP 429 in 5 Min.',
 'da_server':'DA · ≥5% HTTP 5xx за 5 мин|DA · ≥5% HTTP 5xx in 5 min|DA · ≥5% HTTP 5xx in 5 Min.',
 'da_no_http':'Нет записей HTTP DA за 5 мин|No DA HTTP records for 5 min|Keine DA-HTTP-Einträge seit 5 Min.',
 'da_logs':'Нет данных журнала DA HTTP|DA HTTP log unavailable|DA-HTTP-Protokoll fehlt',
 'da_audit':'Нет данных об аудитах DA|DA audit data unavailable|DA-Auditdaten fehlen',
 'sanctions':'Проверьте историю штрафов и чёрный список валидатора|Check validator slash history and blacklist|Strafen und Sperrliste prüfen',
 'active':'Валидатор вне набора или наказан|Inactive or jailed|Inaktiv oder gesperrt',
 'stake':'Снижение залога или стейка|Backing or stake low|Deckung oder Stake zu niedrig',
 'sync':'Проверьте пиры и финализацию|Check peers and finality|Peers und Finalität prüfen',
 'rpc':'Локальный RPC недоступен|Local RPC unavailable|Lokaler RPC nicht erreichbar',
 'reference':'Публичный RPC недоступен|Public RPC unavailable|Öffentlicher RPC nicht erreichbar',
 'fork':'Разные хеши блока|Block hash mismatch|Blockhash weicht ab',
 'lag':'Разница высот более 30|Height gap over 30|Höhendifferenz über 30',
 'fees':'Нет допуска к комиссиям|Fee eligibility lost|Keine Gebührenberechtigung',
 'da':'Ошибка чтения списка DA|DA list read error|DA-Lesefehler',
 'da_upload':'DA пропустил проверку или отклонил загрузку|DA check skipped or upload refused|DA-Prüfung übersprungen oder Upload abgelehnt',
 'containers':'DA или nginx остановлен|DA or nginx stopped|DA oder nginx gestoppt',
 'docker':'Ошибка опроса Docker|Docker check failed|Docker-Prüfung fehlgeschlagen',
 'rotation':'Нет данных о назначении BABE|BABE assignment unknown|BABE-Zuweisung unbekannt',
 'blocks':'Час в BABE без предложений|No proposals in one assigned hour|Eine Stunde in BABE ohne Vorschlag',
 'canonical':'15 предложений подряд вне цепочки|15 consecutive proposals excluded|15 Vorschläge in Folge verworfen',
 'images':'Образы не определены|Images unknown|Images unbekannt',
 'active_docs':'Не удалось сверить требования FLOP для действующих валидаторов|Cannot check active validator requirements|Vorgaben für aktive Validatoren nicht abrufbar',
 'version':'Сверьте версии · /version|Check versions · /version|Versionen prüfen · /version',
 'github':'GitHub недоступен|GitHub unavailable|GitHub nicht erreichbar',
 'release':'Обновление обсуждения DA · https://github.com/flop-labs/network/issues/2399|DA update · https://github.com/flop-labs/network/issues/2399|DA-Update · https://github.com/flop-labs/network/issues/2399',
 'hashes':'Сбой сверки блоков|Block verification failed|Blockprüfung fehlgeschlagen',
 'history':'Статистика устарела или недоступна|Statistics stale or unavailable|Statistik veraltet oder fehlt'}

def alert_text(key,lang,recovered=False):
    if recovered and key=='blocks':
        return ['✅ Предупреждение о предложениях снято. Назначения BABE — /rotation.',
                '✅ Proposal alert cleared. BABE assignments — /rotation.',
                '✅ Blockwarnung aufgehoben. BABE-Zuweisungen — /rotation.'][lang]
    if recovered and key=='da':
        return ['ℹ️ 30 мин без новых ошибок списка DA. Успех чтения не подтверждён.',
                'ℹ️ No DA list errors for 30 min. Success unverified.',
                'ℹ️ 30 Min. ohne DA-Listenfehler. Erfolg unbestätigt.'][lang]
    prefix=['✅ Снято · ','✅ Cleared · ','✅ Erledigt · '][lang] if recovered else ''
    return prefix+(alerts[key].split('|')[lang] if key in alerts else key)

def keyboard(lang):
    keys=list(labels)
    return {'inline_keyboard':[[dict(text=labels[k].split('|')[lang],callback_data=k)
        for k in keys[i:i+2]] for i in range(0,len(keys),2)]}

def amount(value):
    return f'{Decimal(value)/10**18:,.4f} FLOP'

def date(ts):
    return time.strftime('%d.%m %H:%M MSK',time.gmtime(ts+10800))

def tag(ref):
    return ref.split('@')[0].split(':')[-1] if ref else '?'

def render(key,lang,state,stats=None):
    def tr(text):
        return text.split('|')[lang]
    s=state.get('snapshot',{})
    issues=state.get('issues',{})
    now=time.time()
    stale=not s or now-state.get('last_ok',0)>300 or 'rpc' in issues or now-s.get('timestamp',0)>180
    lines=[operator_name+' · FLOP Testnet',tr(labels[key])]
    def add(label,value):
        lines.append(tr(label)+' · '+str(value))
    if 'validatorCount' not in s:
        s={}
        stale=True
    if stale:
        lines.append(tr('⚠️ Снимок устарел|⚠️ Stale snapshot|⚠️ Veraltete Daten'))
    if key in ('status','validator','sync','peers') and s:
        if key in ('validator','status'):
            add('Активный набор|Active set|Aktive Gruppe',f"{'✅' if s['active'] and not stale else '❔' if stale else '❌'} · {s['validatorCount']}")
            add('Сессия|Session|Sitzung',s['session'])
            add('Jailed|Jailed|Gesperrt',tr('Да|Yes|Ja') if s['jailed'] else tr('Нет|No|Nein'))
        if key!='validator':
            add('Финализирован|Finalized|Finalisiert',f"#{s['block']:,}")
            add('Пиры|Peers|Peers',s['peers'])
            if key=='peers':
                add('Упоминания банов в логе за 4 мин|Ban log entries in 4 min|Sperrmeldungen in 4 Min.',state.get('bans','—'))
            ref=s.get('reference')
            if ref:
                add('Публичный RPC|Public RPC|Öffentlicher RPC',f"#{ref['height']:,}")
                add('Хеш|Hash|Hash',f"#{ref['common']} "+('✅' if ref['match'] else '❌'))
            bad=stale or s['sync'] or not s['peers'] or not ref or not ref['match'] or {'sync','reference','lag','fork'} & issues.keys()
            add('Синхронизация|Sync|Sync','⚠️' if bad else '✅')

    if key in ('rotation','status','committee','validator','blocks','efficiency'):
        rot=s.get('babe') or {}
        cur=rot.get('current')
        nxt=rot.get('next')
        if stale or not cur or not cur['start']<=now<cur['start']+cur['duration']:
            lines.append(tr('BABE · ожидание свежего снимка|BABE · waiting for fresh data|BABE · warte auf aktuelle Daten'))
        else:
            def assignment(item):
                status=tr('✅ назначен|✅ assigned|✅ ausgewählt') if item['assigned'] else tr('вне ротации|not selected|nicht ausgewählt')
                return f"#{item['session']} · {status} · "+tr('авторов|authors|Autoren')+f" {item['count']}"
            lines.append('BABE · '+assignment(cur))
            if nxt:
                add('Далее|Next|Danach',assignment(nxt))
            else:
                lines.append(tr('Далее · состав неизвестен|Next · roster unknown|Danach · Besetzung unbekannt'))
            boundary=cur['start']+cur['duration']
            delta=max(0,boundary-int(now))
            clock=time.strftime('%H:%M:%S MSK',time.gmtime(boundary+10800))
            add('Смена сессии|Session change|Sitzungswechsel',f"{clock} · "+tr('через|in|in')+f" {delta//60:02d}:{delta%60:02d}")
            if key=='rotation':
                add('Всего валидаторов|Total validators|Validatoren insgesamt',s['validatorCount'])
                if nxt and nxt['assigned']:
                    add('Индекс в следующей сессии|Next author index|Nächster Autorenindex',nxt['index'])
                if cur['assigned']:
                    add('Индекс автора|Author index|Autorenindex',cur['index'])
                lines.append(tr('Отсчёт на момент запроса. Обновить — /rotation.|Countdown at request time. Refresh with /rotation.|Restzeit bei Abruf. Aktualisieren mit /rotation.'))
                lines.append(tr('Назначение не гарантирует блок.|Selection does not guarantee a block.|Die Auswahl garantiert keinen Block.'))

    if key in ('rotation','efficiency') and stats and now-stats.get('end',0)<=600 and stats.get('sessions'):
        rows=stats['sessions']
        selected=[r for r in rows if r['assigned']]
        add('Сессии с назначением за 24 ч|Assigned sessions in 24 h|Zugewiesene Sitzungen in 24 Std.',f'{len(selected)}/{len(rows)}')
        eligible=sum(r['seconds'] for r in selected)
        add('Время в BABE|Time selected|Zeit in BABE',f'{eligible//3600:02d}:{eligible%3600//60:02d} '+tr('ч:мин|h:min|Std:Min'))
        if selected and eligible>0:
            add('Блоков за час участия|Blocks per selected hour|Blöcke je aktiver Stunde',f"{sum(r['blocks'] for r in selected)*3600/eligible:.2f}")
            if stats.get('secondary') is not None:
                confirmed=sum(r['secondary'] for r in selected)
                opportunities=confirmed+sum(r['empty'] for r in selected)
                if opportunities:
                    add('Вторичные слоты за 24 ч|Secondary slots over 24 h|Sekundäre Slots in 24 Std.',f'{confirmed}/{opportunities} ({confirmed/opportunities:.1%})')
            lines.append(tr('Последние назначения · блоки · вторичные слоты|Recent assignments · blocks · secondary slots|Letzte Einsätze · Blöcke · sekundäre Slots'))
            for row in reversed(selected[-5:]):
                label='#'+str(row['session']) if row.get('session') is not None else date(row['start'])
                partial='*' if row['seconds']<row['end']-row['start'] else ''
                ratio='—'
                n=row['secondary']+row['empty']
                if stats.get('secondary') is not None and n:
                    ratio=f"{row['secondary']}/{n} ({row['secondary']/n:.1%})"
                lines.append(f"{label}{partial} · {row['blocks']} · {ratio}")
            lines.append(tr('Без слотов с первичным блоком. * Часть сессии.|Excludes slots won by a primary block. * Partial session.|Slots mit primärem Block ausgenommen. * Teilsitzung.'))
        add('Статистика на|Statistics as of|Statistik vom',date(stats['end']))
    elif key=='rotation':
        lines.append('⚠️ '+alert_text('history',lang))
    if key in ('status','errors','da'):
        for code in issues:
            if key!='da' or code in ('da','containers','da_upload','docker','sanctions','da_rate','da_server','da_no_http','da_logs','da_audit'):
                lines.append('⚠️ '+alert_text(code,lang))
        if key=='errors' and not issues and not stale:
            lines.append(tr('Нет предупреждений|No alerts|Keine Warnungen'))
        if key=='da':
            lines.append('DA · '+tag(state.get('installed',{}).get('daValidator')))
            if state.get('da_failure'):
                add('Последнее обнаружение|Last detected|Zuletzt erkannt',date(state['da_failure']))
            lines.append(state.get('da_reason') or tr('Нет подтверждения чтения|Read unverified|Lesen unbestätigt'))
            sample=state.get('da_http')
            if sample and ('da_logs' in issues or now-sample['end']>300):
                lines.append(tr('⚠️ Старый замер HTTP|⚠️ Stale HTTP sample|⚠️ Alte HTTP-Daten'))
            if state.get('http_enabled'):
                lines.append(da_http.summary(sample,lang))
            if sample:
                add('Замер|Sample|Messung',date(sample['end']))
            audit=s.get('daAudit')
            if audit:
                add('Аудиты всей сети: выдано / пройдено / пропущено|Network audits: issued / passed / missed|Netzweite Audits: erteilt / bestanden / verpasst',
                    ' / '.join(audit[k] for k in ['issued','passed','missed']))
                add('Штрафы DA по сети|Network DA slashes|DA-Strafen im Netz',audit['enacted'])
                add('записей о штрафах|slash records|Strafeinträge',audit['sanctions'])
                add('Чёрный список / Jail|Blacklist / jail|Sperrliste / Jail',' / '.join(tr('Да|Yes|Ja') if b else tr('Нет|No|Nein') for b in (audit['blacklisted'],s['jailed'])))
                add('Назначено DA|Assigned DA|DA-Zuweisung',f"{int(audit['bytes'])/1e9:.2f} GB" if audit.get("bytes") is not None else "—")
                add('Performance Score|Performance score|Leistungswert',audit['score'])
    elif key=='stake' and s:
        for field,label in [('stake','Стейк|Stake|Stake'),('sponsored','Спонсорский|Sponsored|Gesponsert'),('minimum','Минимум|Minimum|Minimum')]:
            add(label,amount(s[field]))
    elif key=='committee' and s:
        add('Комитет Aleph|Aleph committee|Aleph-Ausschuss',s['committeeSize'])
        add('Участие|Member|Mitglied',tr('Да|Yes|Ja') if s['member'] else tr('Нет|No|Nein'))
        add('Активных валидаторов|Active validators|Aktive Validatoren',s['validatorCount'])
    elif key=='vouchers' and s:
        lines.append(tr('Единицы сети|Raw units|Basiseinheiten'))
        for item in s['vouchers']:
            lines.append(item['source']+' · '+item['units'])
        if not s['vouchers']:
            lines.append('—')
    elif key=='version':
        lines.append(tr('Установлено / требуется|Installed / required|Installiert / erforderlich'))
        installed=state.get('installed',{})
        local=installed.get('node')
        required=state.get('latest',{}).get('node')
        fresh=(now-state.get('installed_at',0)<300 and 'images' not in issues
               and now-state.get('active_checked',0)<4200 and not state.get('active_failed'))
        icon=('✅' if local==required else '⚠️') if fresh and local and required else '❔'
        lines.append(f'{icon} Validator · {tag(local)} / {tag(required)}')
        lines.append('DA · '+tag(installed.get('daValidator')))
        if state.get('active_checked'):
            lines.append('FLOP docs · '+date(state['active_checked']))
        if state.get('active_failed'):
            lines.append('⚠️ '+tr(alerts['active_docs']))
        lines.append('RPC · '+s.get('version','?'))
        if 'rpc_capacity_errors' in state and 'docker' not in issues:
            add('Ошибки размера ответа RPC за 4 мин|RPC response size errors in 4 min|RPC-Antwortgrößenfehler in 4 Min.',state['rpc_capacity_errors'])
        if state.get('bundle'):
            lines.append(tr('Только новые установки|New installations only|Nur Neuinstallationen')+
                         ' · Validator '+tag(state['bundle'].get('node'))+' / DA '+tag(state['bundle'].get('daValidator')))
        if state.get('release_check'):
            lines.append('GitHub · '+date(state['release_check']))
    elif key=='disk':
        d=shutil.disk_usage(disk)
        lines.append(f'{disk} · {d.used/d.total:.1%}')
        add('Свободно|Free|Frei',f'{d.free/2**30:.1f} GiB')
    elif key=='help':
        lines.append(tr('Проверки каждые 2 мин, релизы каждые 6 ч.|Checks every 2 min, releases every 6 h.|Prüfung alle 2 Min., Releases alle 6 Std.'))
        if (home/'daily.enabled').exists():
            lines.append(tr('Отчёт в 09:00 МСК|Report at 09:00 MSK|Bericht um 09:00 MSK'))
        lines.append('/start · /version · /blocks · /rotation · /rewards · /lang')
    if key in ('blocks','stats','efficiency','rewards'):
        if not stats or now-stats['end']>600:
            lines.append('⚠️ '+alert_text('history',lang))
        if not stats:
            return '\n'.join(lines)
        lines.append(date(stats['start'])+' → '+date(stats['end']))
        if key=='rewards':
            add('Свободно|Available|Verfügbar',amount(stats['balance']))
            values=stats['amounts']
            for field,label in [('fees','За блоки|Block fees|Blockgebühren'),('consensus','Консенсус|Consensus|Konsens'),('inference','Получено inference|Inference claimed|Inference erhalten'),('in','Входящие|Received|Eingang'),('out','Исходящие|Sent|Ausgang'),('paid','Уплачено комиссий|Fees paid|Gezahlte Gebühren'),('other','Не классифицировано|Unclassified|Sonstige'),('delta','Изменение|Change|Änderung')]:
                add(label,amount(values.get(field,0)))
            if s:
                add('Допуск inference|Inference eligibility|Inference-Berechtigung','✅' if s['qualified'] else '❌')
        else:
            add('Блоки 1 / 6 / 24 ч|Blocks 1 / 6 / 24 h|Blöcke 1 / 6 / 24 Std.', ' / '.join(str(stats['blocks'][str(h)]) for h in (1,6,24)))
            if key in ('blocks','efficiency'):
                lines.append(tr('В цепочке / проверено по журналу|Included / observed in logs|Bestätigt / im Log geprüft'))
                for hours in (1,6,24):
                    records=[r for r in state.get('proposals',{}).values() if now-r['seen']<=hours*3600 and 'canonical' in r]
                    count=sum(r['canonical'] for r in records)
                    lines.append(f'{hours}h · {count}/{len(records)}'+(f' · {count/len(records):.1%}' if records else ''))
                if state.get('observing_since',0)>now-86400:
                    add('Журнал с|Logs since|Logs seit',date(state['observing_since']))
            if key=='efficiency':
                slots=stats['secondary']
                if slots is not None:
                    add('Вторичные слоты BABE|BABE secondary slots|Sekundäre BABE-Slots',sum(slots.values()))
                    add('В цепочке|Canonical|Bestätigt',slots.get('secondary',0))
                    add('Заняты первичным блоком|Primary took priority|Primärer Block',slots.get('primary',0))
                    add('Без блока в цепочке|Empty in chain|Ohne Block',slots.get('empty',0))
                else:
                    lines.append('BABE · ❔')
            if key=='stats':
                add('Всего блоков|Network blocks|Netzwerkblöcke',stats['network'])
                add('Медиана|Median|Median',stats['median'])
                add('Место по блокам|Block rank|Blockrang',f"{stats['rank']} / {stats['operators']}" if stats.get('rank') else "—")
        return '\n'.join(lines)
    if state.get('last_ok'):
        lines.append('🕒 '+date(state['last_ok']))
    return '\n'.join(lines)

def daily(state,stats,lang):
    return render('stats',lang,state,stats)+'\n\n'+render('rewards',lang,state,stats)
