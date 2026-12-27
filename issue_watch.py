"""Read FLOP #2399 in full and deliver replies independently of health alerts."""
import time

API = 'https://api.github.com/repos/flop-labs/network/issues/2399'
URL = 'https://github.com/flop-labs/network/issues/2399'
LEGACY = 'новое сообщение sv об ошибке DA в GitHub #2399'
CLOSED = 'проверьте новый комплект FLOP или закрытие #2399 на GitHub'
INTERVAL = 21600


def refresh(state, request, now):
    """Commit a new queue only after every page was successfully read."""
    if now - state.get('issue_2399_checked', -INTERVAL) < INTERVAL:
        return
    legacy = state['alerts'].get('release') == LEGACY
    if legacy:
        state.setdefault('legacy_2399_checked', state.get('release_check', 0))
    issue = request(API)
    total = issue['comments']
    if type(total) is not int or total < 0 or issue['state'] not in ('open', 'closed'):
        raise ValueError('Invalid GitHub issue')
    replies = set()
    seen = set()
    previous = 0
    last_poll = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(state.get('legacy_2399_checked', 0)))
    for page in range(1, (total + 99) // 100 + 1):
        rows = request(f'{API}/comments?per_page=100&page={page}')
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError('Invalid GitHub comment page')
        for row in rows:
            cid = row['id']
            if type(cid) is not int or cid <= 0:
                raise ValueError('Invalid GitHub comment ID')
            seen.add(cid)
            author = row['user']
            if author is None or author['login'].lower() != 'sv':
                continue
            if row['updated_at'] <= '2026-12-07T17:21:05Z':
                continue
            replies.add(cid)
            # The old watcher could only see page one. A generic alert is
            # not a delivery receipt for an individual comment.
            if legacy and page == 1 and row['created_at'] <= last_poll:
                previous = max(previous, cid)
    if len(seen) < total:
        raise ValueError('Incomplete GitHub comment list')

    if 'issue_2399_baseline' not in state:
        if not legacy and replies:
            # A new installation should not replay the entire thread.
            previous = max(replies - {max(replies)}, default=0)
        state['issue_2399_baseline'] = previous
        if legacy:
            del state['alerts']['release']
            state.pop('legacy_2399_checked', None)
    floor = max(state['issue_2399_baseline'], state.get('last_delivered_sv_comment_id', 0))
    pending = replies.union(state.get('pending_sv_comments', []))
    state['pending_sv_comments'] = sorted(cid for cid in pending if cid > floor)
    state['release'] = CLOSED if issue['state'] == 'closed' else ''
    state['issue_2399_checked'] = now


def deliver(state, notify, lang):
    """Send at most one queued reply per watch cycle, retrying failures first."""
    pending = state.get('pending_sv_comments')
    if not pending:
        return
    cid = pending[0]
    title = ('Новый ответ sv по DA', 'New DA reply from sv', 'Neue DA-Antwort von sv')[lang]
    if notify(f'💬 {title} · #2399\n{URL}#issuecomment-{cid}'):
        state['last_delivered_sv_comment_id'] = cid
        pending.pop(0)
