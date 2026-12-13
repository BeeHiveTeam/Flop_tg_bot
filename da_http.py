"""Aggregate only the allowlisted fields in the dedicated proxy log."""
import re

ROW = re.compile(r'da_http (read|write) ([1-5][0-9]{2}) (-|[1-5][0-9]{2})')
CODES = ('da_rate', 'da_server', 'da_no_http')

def aggregate(text, now):
    rows = {k: dict(total=0, ok=0, missing=0, limited=0, upstream=0, errors=0)
            for k in ('read','write')}
    lines = text.splitlines()
    if len(lines) >= 50000:
        raise ValueError('Incomplete HTTP window')
    for line in lines:
        match = ROW.fullmatch(line)
        if not match:
            continue
        operation, status, upstream = match.groups()
        item = rows[operation]
        item['total'] += 1
        item['ok'] += status == '200'
        item['missing'] += status == '404'
        item['limited'] += status == '429'
        item['upstream'] += status == upstream == '429'
        item['errors'] += status.startswith('5')
    return dict(end=now, **rows)

def observe(state, issues, unknown, run, ingress, now):
    try:
        text = run('docker','logs','--since','5m','--tail','50000',ingress)
        sample = aggregate(text,now)
    except Exception:
        issues['da_logs'] = 'da_logs'
        unknown.update(CODES)
        return
    state['da_http'] = sample
    if not any(sample[k]['total'] for k in ('read','write')):
        issues['da_no_http'] = 'da_no_http'
    for key,field in [('da_rate','limited'),('da_server','errors')]:
        affected = []
        for op in ('read','write'):
            row = sample[op]
            if row[field] >= 5 and row[field]*20 >= row['total']:
                affected.append(op)
        if affected:
            issues[key] = key
            state[key+'_ops'] = affected
        elif key in state.get('alerts',{}) and any(
                sample[op]['total']==0 for op in state.get(key+'_ops',['read','write'])):
            unknown.add(key)
        else:
            state.pop(key+'_ops',None)

def summary(sample,lang):
    if not sample:
        return ['Нет замера HTTP','HTTP sample unavailable','Keine HTTP-Daten'][lang]
    lines = [['HTTP за 5 мин','HTTP over 5 min','HTTP in 5 Min.'][lang]]
    for key,labels in [('read',['Чтение','Reads','Lesen']),('write',['Запись','Writes','Schreiben'])]:
        r = sample[key]
        n = r['total']
        pct = f"{r['limited']/n:.2%}" if n else '—'
        lines.append(f'{labels[lang]} · {n}')
        lines.append(f"200: {r['ok']} · 404: {r['missing']} · 5xx: {r['errors']}")
        lines.append(f"429: {r['limited']} ({pct}) · DA: {r['upstream']} · Nginx: {r['limited']-r['upstream']}")
    return '\n'.join(lines)
