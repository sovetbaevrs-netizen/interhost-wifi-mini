"""Local, per-client traffic history. Counter deltas are observed, not billing data."""
import csv
import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from telemetry import normalize, num, rate
from router import RouterError

INTERVAL=60
RETENTION=30*86400
MAX_GAP=180
WAN='@WAN'

def counter(v):
    if isinstance(v,bool):return None
    try:
        # Preserve integers, including numeric strings, without float rounding.
        if isinstance(v,float) and (not math.isfinite(v) or not v.is_integer()):return None
        n=int(v)
        return n if 0<=n<=2**63-1 else None
    except (ValueError,TypeError,OverflowError):return None

def snapshot(router):
    data=router.api('misystem/devicelist')
    try:status=router.api('misystem/status')
    except RouterError:status={}
    # Rates can use the documented status fallback. Counters consistently
    # come from the same endpoint/field, never from alternating sources.
    raw=normalize(data,status)
    own={}
    for x in data['list']:
        if isinstance(x,dict):
            mac=str(x.get('mac','')).upper().replace('-',':')
            own[mac]=x.get('statistics') if isinstance(x.get('statistics'),dict) else {}
    rows=[]
    for x in raw:
        s=own.get(x['mac'],{})
        rows.append((x['mac'],x['name'][:150],counter(s.get('download')),counter(s.get('upload')),None if x['down'] is None else x['down']*1e6,None if x['up'] is None else x['up']*1e6))
    wan=status.get('wan') if isinstance(status,dict) else None
    if isinstance(wan,dict):
        rows.append((WAN,'WAN (роутер)',counter(wan.get('download')),counter(wan.get('upload')),num(wan.get('downspeed')),num(wan.get('upspeed'))))
    uptime=num(status.get('upTime',status.get('uptime'))) if isinstance(status,dict) else None
    return rows,uptime

def delta(old,new,elapsed,reboot=False):
    if reboot or old is None or new is None or not 0<elapsed<=MAX_GAP or new<old:return None
    return new-old

def csv_safe(v):
    s=str(v)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s

class TrafficHistory:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.execute('CREATE TABLE IF NOT EXISTS samples (host TEXT, ts INTEGER, mac TEXT, name TEXT, dl INTEGER, ul INTEGER, down REAL, up REAL, elapsed INTEGER, PRIMARY KEY(host,ts,mac))')
        db.execute('CREATE TABLE IF NOT EXISTS baseline (host TEXT, mac TEXT, ts INTEGER, dl INTEGER, ul INTEGER, PRIMARY KEY(host,mac))')
        db.execute('CREATE TABLE IF NOT EXISTS checkpoint (host TEXT PRIMARY KEY, ts INTEGER, uptime REAL)')
        db.execute('CREATE INDEX IF NOT EXISTS traffic_mac_ts ON samples(host,mac,ts)')
        return db
    def add(self,host,rows,uptime=None,now=None):
        ts=int(time.time() if now is None else now)
        with closing(self.connect()) as db,db:
            prev=db.execute('SELECT ts,uptime FROM checkpoint WHERE host=?',(host,)).fetchone()
            if prev and ts-prev[0]<INTERVAL-5:return False
            elapsed=ts-prev[0] if prev else 0
            reboot=bool(prev and uptime is not None and prev[1] is not None and uptime<prev[1])
            old={mac:(t,d,u) for mac,t,d,u in db.execute('SELECT mac,ts,dl,ul FROM baseline WHERE host=?',(host,))}
            batch=[];base=[]
            for mac,name,d,u,down,up in rows:
                before=old.get(mac)
                same=bool(prev and before and before[0]==prev[0])
                valid=elapsed if same else 0
                d,u=counter(d),counter(u)
                dd=delta(before[1] if same else None,d,valid,reboot)
                du=delta(before[2] if same else None,u,valid,reboot)
                batch.append((host,ts,mac,name,dd,du,num(down),num(up),valid if 0<valid<=MAX_GAP and not reboot else 0))
                base.append((host,mac,ts,d,u))
            db.executemany('INSERT OR REPLACE INTO samples VALUES (?,?,?,?,?,?,?,?,?)',batch)
            db.execute('DELETE FROM baseline WHERE host=?',(host,))
            db.executemany('INSERT OR REPLACE INTO baseline VALUES (?,?,?,?,?)',base)
            db.execute('INSERT OR REPLACE INTO checkpoint VALUES (?,?,?)',(host,ts,uptime))
            db.execute('DELETE FROM samples WHERE ts<?',(ts-RETENTION,))
            db.execute('DELETE FROM baseline WHERE ts<?',(ts-RETENTION,))
            db.execute('DELETE FROM checkpoint WHERE ts<?',(ts-RETENTION,))
        return True
    def collect(self,router):
        rows,uptime=snapshot(router)
        return self.add(router.host,rows,uptime)
    def devices(self,host):
        with closing(self.connect()) as db:
            return db.execute('SELECT mac,name FROM samples s WHERE host=? AND mac<>? AND ts=(SELECT MAX(ts) FROM samples q WHERE q.host=s.host AND q.mac=s.mac) GROUP BY mac ORDER BY name COLLATE NOCASE',(host,WAN)).fetchall()
    def report(self,host,start,end,step,mac='',unit='bit/s'):
        if step<60 or end<=start or end-start>RETENTION+86400:raise ValueError('Период должен быть не более 30 дней.')
        scope='mac=?' if mac else 'mac<>?'
        args=(host,int(start),int(end),mac or WAN)
        where='host=? AND ts>=? AND ts<? AND '+scope
        # A counter interval crossing the requested beginning is excluded;
        # the end timestamp is assigned to its time bucket, never split/guessed.
        d='CASE WHEN ts-elapsed>=? THEN dl END'
        u='CASE WHEN ts-elapsed>=? THEN ul END'
        with closing(self.connect()) as db:
            buckets=db.execute(f'SELECT CAST((ts-?)/? AS INTEGER) AS b,SUM({d}),SUM({u}),COUNT({d}),COUNT({u}),COUNT(DISTINCT ts) FROM samples WHERE {where} GROUP BY b ORDER BY b',(start,step,start,start,start,start,*args)).fetchall()
            # Aggregate rate per snapshot first, then bucket averages/maxima.
            speeds=db.execute(f'SELECT CAST((ts-?)/? AS INTEGER) AS b,AVG(d),AVG(u),MAX(d),MAX(u) FROM (SELECT ts,SUM(down) d,SUM(up) u FROM samples WHERE {where} GROUP BY ts) GROUP BY b ORDER BY b',(start,step,*args)).fetchall()
            top=db.execute(f'SELECT mac,MAX(name),SUM({d}),SUM({u}),COUNT({d}),COUNT({u}) FROM samples WHERE {where} GROUP BY mac ORDER BY COALESCE(SUM(dl),0)+COALESCE(SUM(ul),0) DESC',(start,start,start,start,*args)).fetchall()
        bd={r[0]:r[1:] for r in buckets};sd={r[0]:tuple(rate(v,unit) for v in r[1:]) for r in speeds}
        timeline=[]
        for i in range(math.ceil((end-start)/step)):
            dl,ul,nd,nu,count=bd.get(i,(None,None,0,0,0))
            avgd,avgu,maxd,maxu=sd.get(i,(None,None,None,None))
            timeline.append((start+i*step,dl,ul,avgd,avgu,maxd,maxu,nd,nu,count))
        def total(index):
            values=[r[index] for r in timeline if r[index] is not None]
            return sum(values) if values else None
        return {'timeline':timeline,'top':top,'download':total(1),'upload':total(2),
                'peak_down':max((r[5] for r in timeline if r[5] is not None),default=None),
                'peak_up':max((r[6] for r in timeline if r[6] is not None),default=None),
                'samples':sum(r[9] for r in timeline),'valid_down':sum(r[7] for r in timeline),'valid_up':sum(r[8] for r in timeline)}
    def export(self,path,report):
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';')
            w.writerow(['Начало интервала','Получено байт (наблюдалось)','Отправлено байт (наблюдалось)','Средняя загрузка Мбит/с','Средняя отдача Мбит/с','Пик загрузки Мбит/с','Пик отдачи Мбит/с','Известные интервалы загрузки','Известные интервалы отдачи','Снимки'])
            for t,*row in report['timeline']:w.writerow([datetime.fromtimestamp(t).isoformat(sep=' ',timespec='minutes'),*row])
            w.writerow([]);w.writerow(['MAC','Устройство','Получено байт','Отправлено байт','Интервалы загрузки','Интервалы отдачи'])
            for mac,name,*row in report['top']:w.writerow([csv_safe(mac),csv_safe(name),*row])
