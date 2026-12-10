"""Opt-in outbound Telegram notifications only; no remote commands."""
import re, urllib.request, urllib.parse, threading, json, time
from router import NoRedirect

def valid(token,chat):return bool(re.fullmatch(r'\d{5,20}:[A-Za-z0-9_-]{20,100}',token) and re.fullmatch(r'-?\d{1,20}',chat))
def send(token,chat,text):
    if not valid(token,chat):return False
    try:
        data=urllib.parse.urlencode({'chat_id':chat,'text':text[:1500]}).encode();req=urllib.request.Request('https://api.telegram.org/bot'+token+'/sendMessage',data=data,method='POST');op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect());
        with op.open(req,timeout=8) as response:return json.loads(response.read(65536)).get('ok') is True
    except Exception:return False
class Notifier:
    def __init__(self):self.lock=threading.Lock();self.last={}
    def queue(self,token,chat,message,category,callback=None):
        if not valid(token,chat):return False
        now=time.monotonic()
        with self.lock:
            if now-self.last.get(category,-1e9)<60:return False
            self.last[category]=now
        def work():
            result=send(token,chat,message)
            if callback:callback(result)
        threading.Thread(target=work,daemon=True).start();return True
