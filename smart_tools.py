"""Background connectivity monitor and bounded local diagnostics."""
import socket, time, threading, sqlite3, csv, os, subprocess, ipaddress
from contextlib import closing
from datetime import datetime
from router import local_address

def state(v):return 'Доступен' if v==1 else 'Нет ответа' if v==0 else 'Не проверено'
def check(host):
    def tcp(ip,port):
        try:
            with socket.create_connection((ip,port),timeout=2):return 1
        except OSError:return 0
    g=int(bool(tcp(host,80) or tcp(host,443)));i=tcp('1.1.1.1',443)
    try:socket.getaddrinfo('cloudflare.com',443,socket.AF_INET);d=1
    except OSError:d=0
    return g,i,d

def health_text(v):return 'Шлюз: '+state(v[0])+' • Интернет (TCP): '+state(v[1])+' • DNS: '+state(v[2])
class WatchHistory:
    def __init__(self,path):self.path=path
    def db(self):
        db=sqlite3.connect(self.path,timeout=5);db.execute('CREATE TABLE IF NOT EXISTS watch(host TEXT, ts REAL, gateway INTEGER, internet INTEGER, dns INTEGER)');return db
    def add(self,host,v,now=None):
        now=time.time() if now is None else now
        with closing(self.db()) as db,db:db.execute('INSERT INTO watch VALUES (?,?,?,?,?)',(host,now,*v));db.execute('DELETE FROM watch WHERE ts<?',(now-30*86400,))
    def rows(self,host):
        with closing(self.db()) as db,db:
            db.execute('DELETE FROM watch WHERE ts<?',(time.time()-30*86400,));return db.execute('SELECT ts,gateway,internet,dns FROM watch WHERE host=? ORDER BY ts DESC',(host,)).fetchall()
    def export(self,host,path):
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Дата','Шлюз','Интернет TCP','DNS']);w.writerows((datetime.fromtimestamp(t).isoformat(),state(g),state(i),state(d)) for t,g,i,d in self.rows(host))
class Watchdog:
    def __init__(self,path,callback):self.history=WatchHistory(path);self.callback=callback;self.latest={};self.last={};self.running=False
    def tick(self,host):
        now=time.monotonic()
        if self.running or now-self.last.get(host,-1e9)<60:return
        self.running=True;self.last[host]=now
        def worker():
            try:
                v=check(host);self.history.add(host,v);self.latest[host]=v;self.callback(host,v)
            finally:self.running=False
        threading.Thread(target=worker,daemon=True).start()

def tool(kind,target):
    if kind=='dns':return '\n'.join(sorted({x[4][0] for x in socket.getaddrinfo(target,None)}))
    if kind=='arp':cmd=['arp','-a'] if os.name=='nt' else ['ip','neigh']
    elif kind=='wifi':cmd=['netsh','wlan','show','networks','mode=bssid'] if os.name=='nt' else ['nmcli','device','wifi','list']
    else:
        host=local_address(target)
        if kind=='ports':
            out=[]
            for p in (22,53,80,443,445,8080,8443):
                try:
                    with socket.create_connection((host,p),timeout=.6):out.append(f'{p}: открыт')
                except OSError:out.append(f'{p}: нет ответа')
            return '\n'.join(out)
        if kind=='ping':cmd=['ping','-n' if os.name=='nt' else '-c','4',host]
        elif kind=='trace':cmd=['tracert','-d','-h','12',host] if os.name=='nt' else ['traceroute','-n','-m','12',host]
        else:raise ValueError('Неизвестная команда')
    r=subprocess.run(cmd,capture_output=True,timeout=35,creationflags=0x08000000 if os.name=='nt' else 0);raw=r.stdout+r.stderr
    return raw.decode('oem' if os.name=='nt' else 'utf-8',errors='replace')
