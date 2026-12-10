"""Bounded HTTPS measurement, SQLite retention, no router credentials transmitted."""
import csv, sqlite3, time, threading, urllib.request, secrets, statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from contextlib import closing
from datetime import datetime
from router import NoRedirect
INTERVAL=1800
RETENTION=30*86400
DOWN=24_000_000
UP=12_000_000
STREAMS=4
URL='https://speed.cloudflare.com'

class History:
    def __init__(self,path): self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def connect(self):
        db=sqlite3.connect(self.path,timeout=8);db.execute('CREATE TABLE IF NOT EXISTS tests (ts REAL, host TEXT, down REAL, up REAL, latency REAL, error TEXT)');db.execute('CREATE INDEX IF NOT EXISTS idx_tests_ts ON tests(ts)');return db
    def prune(self,now=None):
        with closing(self.connect()) as db, db:db.execute('DELETE FROM tests WHERE ts < ?',((time.time() if now is None else now)-RETENTION,))
    def add(self,host,down=None,up=None,latency=None,error='',now=None):
        now=time.time() if now is None else now
        with closing(self.connect()) as db, db:
            db.execute('INSERT INTO tests VALUES (?,?,?,?,?,?)',(now,host,down,up,latency,error));db.execute('DELETE FROM tests WHERE ts < ?',(now-RETENTION,))
    def rows(self,host):
        self.prune()
        with closing(self.connect()) as db, db:return db.execute('SELECT ts,down,up,latency,error FROM tests WHERE host=? ORDER BY ts DESC',(host,)).fetchall()
    def export(self,host,path):
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Дата','Загрузка Мбит/с','Отдача Мбит/с','HTTPS задержка мс','Ошибка'])
            for ts,d,u,l,e in self.rows(host):w.writerow([datetime.fromtimestamp(ts).isoformat(sep=' ',timespec='seconds'),d,u,l,e])


def measure():
    """Four concurrent transfers; measure aggregate bytes / wall time, not sum of rates.
    TLS/HTTP startup still contributes; results are specific to this PC and endpoint.
    """
    def transfer(n,upload=False):
        op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        path='/__up' if upload else '/__down'
        req=urllib.request.Request(URL+path+'?bytes='+str(n)+'&r='+secrets.token_hex(8),data=b'\0'*n if upload else None,headers={'User-Agent':'INTERHOST-Network-Pro/6.1','Cache-Control':'no-store','Accept-Encoding':'identity','Content-Type':'application/octet-stream'})
        with op.open(req,timeout=20) as r:
            if r.status!=200:raise ValueError('HTTP status')
            if upload:
                r.read(4096);return n
            count=0;start=time.monotonic()
            while count<n:
                chunk=r.read(min(262144,n-count))
                if not chunk:break
                count+=len(chunk)
                if time.monotonic()-start>90:raise TimeoutError('download deadline')
            if count!=n:raise ValueError('Неполный ответ')
            return count
    lat=[]
    for _ in range(3):
        start=time.monotonic();transfer(1);lat.append((time.monotonic()-start)*1000)
    # Warm up the path before timed parallel transfers.
    transfer(1_000_000)
    def phase(n,upload=False):
        with ThreadPoolExecutor(max_workers=STREAMS) as pool:
            start=time.monotonic()
            jobs=[pool.submit(transfer,n,upload) for _ in range(STREAMS)]
            total=sum(job.result() for job in jobs)
            return round(total*8/max(.001,time.monotonic()-start)/1e6,2)
    return phase(DOWN),phase(UP,True),round(statistics.median(lat),1)

class Monitor:
    def __init__(self,history,notify):self.history=history;self.notify=notify;self.running=False;self.last={};self.history.prune()
    def due(self,host,now=None):
        now=time.time() if now is None else now
        if host not in self.last:
            rows=self.history.rows(host);self.last[host]=rows[0][0] if rows else 0
        return not self.running and now-self.last[host]>=INTERVAL
    def start(self,host):
        if self.running:return False
        self.running=True;self.last[host]=time.time()
        def worker():
            try:
                try:d,u,l=measure();e=''
                except Exception as exc:d=u=l=None;e='Ошибка замера: '+type(exc).__name__
                self.history.add(host,d,u,l,e)
                self.notify(host,e or f'↓ {d}  ↑ {u} Мбит/с')
            except Exception:self.notify(host,'Ошибка записи журнала скорости')
            finally:self.running=False
        threading.Thread(target=worker,daemon=True).start();return True
