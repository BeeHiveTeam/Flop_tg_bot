import getpass, json, os, pathlib, re, tempfile, urllib.request, urllib.parse
from config import home as cfg, name
import sys
if not sys.stdin.isatty(): raise SystemExit("Use an interactive terminal for pairing")
token=getpass.getpass('Dedicated FLOP bot token from BotFather: ').strip()
if not re.fullmatch(r'[0-9]+:[\w-]+',token): raise SystemExit('Invalid bot token format')
def call(method,**params):
    try:
        with urllib.request.urlopen('https://api.telegram.org/bot'+token+'/'+method,urllib.parse.urlencode(params).encode(),timeout=10) as r:
            return json.load(r)['result']
    except Exception:
        raise SystemExit('Check the token, network and any existing Telegram polling service.')
bot=call('getMe')['username']
import secrets, time
code=secrets.token_hex(16)
print(f'Open in Telegram and press START: https://t.me/{bot}?start={code}')
print(f'Or send a private message to @{bot}: /start {code}')
print('Keep this terminal open until connected.')
ids=set()
offset=0
for attempt in range(150):
    for update in call('getUpdates',offset=offset):
        offset=update['update_id']+1
        message=update.get('message',{})
        if message.get('chat',{}).get('type')!='private':
            continue
        if message.get('text','').strip() in [code,'/start '+code,'/start@'+bot+' '+code]:
            ids.add(message['chat']['id'])
    if ids:
        break
    if attempt and attempt%15==0:
        print('Waiting for confirmation. Press START in Telegram.')
    time.sleep(2)
if len(ids)!=1: raise SystemExit('Pairing failed. Run setup again.')
chat=ids.pop()
commands = {
    'status':'Dashboard', 'validator':'Validator', 'sync':'Sync', 'peers':'Peers',
    'blocks':'Blocks', 'efficiency':'Performance', 'rewards':'Rewards', 'stake':'Stake',
    'vouchers':'Vouchers', 'committee':'Committee', 'version':'Versions', 'disk':'Disk',
    'da':'DA traffic and audits', 'errors':'Alerts', 'stats':'Statistics',
    'help':'Help', 'lang':'Change language'
}
call('setMyCommands',commands=json.dumps([dict(command=k,description=v) for k,v in commands.items()]))
call('sendMessage',chat_id=chat,text=name+' · FLOP Testnet — connected. Send /start after installation.')
with tempfile.NamedTemporaryFile(mode='w',dir=cfg,delete=False) as f:
    json.dump(dict(token=token,chat=chat),f)
os.replace(f.name,cfg/'telegram.json')
print('Connected.')
