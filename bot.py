import urllib.error
import json, time, urllib.request
from monitor import base, cfg
from ui import render, keyboard, labels

prefs=base/'bot-state.json'

def telegram(bot,method,**data):
    url='https://api.telegram.org/bot'+bot['token']+'/'+method
    req=urllib.request.Request(url,json.dumps(data).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=40) as response:
        return json.load(response)['result']

def action(update,chat):
    cb=update.get('callback_query',{})
    msg=cb.get('message') or update.get('message',{})
    if msg.get('chat',{}).get('id')!=chat or (cb or msg).get('from',{}).get('id')!=chat:
        return None
    return cb.get('data') or msg.get('text','').strip().lstrip('/').split('@')[0]

def dashboard(key,lang):
    try:
        state=json.loads((base/'state.json').read_text())
        if not isinstance(state,dict):
            state={}
    except (OSError,ValueError):
        state={}
    try:
        stats=json.loads((base/'statistics.json').read_text())
        if not isinstance(stats,dict) or 'end' not in stats:
            stats=None
    except (OSError,ValueError):
        stats=None
    try:
        return render(key if key in labels else 'status',lang,state,stats)
    except (OSError,KeyError,ValueError,TypeError,AttributeError,IndexError):
        return ['⚠️ Данные раздела недоступны','⚠️ Section data unavailable','⚠️ Daten nicht verfügbar'][lang]

def main():
    bot=json.loads(cfg.read_text())
    chat=bot['chat']
    settings=json.loads(prefs.read_text()) if prefs.exists() else dict(offset=0,lang=1)
    while True:
        try:
            for update in telegram(bot,'getUpdates',offset=settings['offset'],timeout=25,allowed_updates=['message','callback_query']):
                key=action(update,chat)
                if key:
                    cb=update.get('callback_query')
                    if cb:
                        try: telegram(bot,'answerCallbackQuery',callback_query_id=cb['id'])
                        except Exception: pass
                    lang=settings['lang']
                    if key=='lang':
                        lang=(settings['lang']+1)%3
                        key='status'
                    text=dashboard(key,lang)
                    try:
                        telegram(bot,'sendMessage',chat_id=chat,text=text,reply_markup=keyboard(lang))
                    except urllib.error.HTTPError as exc:
                        if exc.code not in (400,403):
                            raise
                        # A permanently rejected message must not stall later commands.
                        print('Telegram rejected reply',exc.code,flush=True)
                    else:
                        settings['lang']=lang
                settings['offset']=update['update_id']+1
                temp=prefs.with_suffix('.tmp')
                temp.write_text(json.dumps(settings))
                temp.replace(prefs)
        except Exception as exc:
            print('Polling or delivery failed',type(exc).__name__,getattr(exc,'code',''),flush=True)
            time.sleep(5)
if __name__=='__main__':
    main()
