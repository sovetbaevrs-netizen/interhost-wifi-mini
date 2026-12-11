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
RETENTION=365*86400
DEFAULT_RETENTION=30*86400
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
    # Use known counters from devicelist or status.dev, recording source for
    # each direction so an endpoint change never looks like consumption.
    raw=normalize(data,status)
    own={};extra={}
    for x in status.get('dev',[]) if isinstance(status.get('dev'),list) else []:
        if isinstance(x,dict):extra[str(x.get('mac','')).upper().replace('-',':')]=x
    def value(stat,other,key):
        v=counter(stat.get(key))
        if v is not None:return v,'devicelist'
        v=counter(other.get(key))
        return v,'status.dev' if v is not None else ''
    for x in data['list']:
        if isinstance(x,dict):
            mac=str(x.get('mac','')).upper().replace('-',':')
            own[mac]=x.get('statistics') if isinstance(x.get('statistics'),dict) else {}
    rows=[]
    for x in raw:
        s=own.get(x['mac'],{})
        other=extra.get(x['mac'],{})
        d,ds=value(s,other,'download');u,us=value(s,other,'upload')
        rows.append((x['mac'],x['name'][:150],d,u,None if x['down'] is None else x['down']*1e6,None if x['up'] is None else x['up']*1e6,ds,us))
    wan=status.get('wan') if isinstance(status,dict) else None
    if isinstance(wan,dict):
        rows.append((WAN,'WAN (роутер)',counter(wan.get('download')),counter(wan.get('upload')),num(wan.get('downspeed')),num(wan.get('upspeed'))))
    uptime=num(status.get('upTime',status.get('uptime'))) if isinstance(status,dict) else None
    return rows,uptime

def delta(old,new,elapsed,reboot=False):
    if reboot or old is None or new is None or not 0<elapsed<=MAX_GAP or new<old:return None
    return new-old

def bucket_origin(start,step):
    local=datetime.fromtimestamp(start)
    seconds=local.hour*3600+local.minute*60+local.second
    return int(start)-seconds%step

def csv_safe(v):
    s=str(v)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s

class TrafficHistory:
    def __init__(self,path,days=30):
        self.retention=(days if days in (30,90,180,365) else 30)*86400
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            # Serialize schema initialization/migration across reader and collector.
            # Commit before returning so callers may begin their own transaction.
            with db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS samples (host TEXT, ts INTEGER, mac TEXT, name TEXT, dl INTEGER, ul INTEGER, down REAL, up REAL, elapsed INTEGER, PRIMARY KEY(host,ts,mac))')
                db.execute("CREATE TABLE IF NOT EXISTS baseline (host TEXT, mac TEXT, ts INTEGER, dl INTEGER, ul INTEGER, ds TEXT NOT NULL DEFAULT '', us TEXT NOT NULL DEFAULT '', PRIMARY KEY(host,mac))")
                db.execute('CREATE TABLE IF NOT EXISTS checkpoint (host TEXT PRIMARY KEY, ts INTEGER, uptime REAL)')
                columns={c[1] for c in db.execute('PRAGMA table_info(baseline)')}
                for col in ('ds','us'):
                    if col not in columns:db.execute(f"ALTER TABLE baseline ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
                db.execute('CREATE INDEX IF NOT EXISTS traffic_mac_ts ON samples(host,mac,ts)')
                db.execute('CREATE INDEX IF NOT EXISTS traffic_expiry ON samples(ts)')
            return db
        except BaseException:
            db.close()
            raise
    def add(self,host,rows,uptime=None,now=None):
        ts=int(time.time() if now is None else now)
        with closing(self.connect()) as db,db:
            prev=db.execute('SELECT ts,uptime FROM checkpoint WHERE host=?',(host,)).fetchone()
            if prev and ts-prev[0]<INTERVAL-5:return False
            elapsed=ts-prev[0] if prev else 0
            reboot=bool(prev and uptime is not None and prev[1] is not None and uptime<prev[1])
            old={mac:(t,d,u,ds,us) for mac,t,d,u,ds,us in db.execute('SELECT mac,ts,dl,ul,ds,us FROM baseline WHERE host=?',(host,))}
            batch=[];base=[]
            for mac,name,d,u,down,up,*sources in rows:
                ds,us=sources if len(sources)==2 else ('wan','wan') if mac==WAN else ('devicelist','devicelist')
                before=old.get(mac)
                same=bool(prev and before and before[0]==prev[0])
                valid=elapsed if same else 0
                d,u=counter(d),counter(u)
                dd=delta(before[1] if same and before[3]==ds else None,d,valid,reboot)
                du=delta(before[2] if same and before[4]==us else None,u,valid,reboot)
                batch.append((host,ts,mac,name,dd,du,num(down),num(up),valid if 0<valid<=MAX_GAP and not reboot else 0))
                base.append((host,mac,ts,d,u,ds,us))
            db.executemany('INSERT OR REPLACE INTO samples VALUES (?,?,?,?,?,?,?,?,?)',batch)
            db.execute('DELETE FROM baseline WHERE host=?',(host,))
            db.executemany('INSERT OR REPLACE INTO baseline(host,mac,ts,dl,ul,ds,us) VALUES (?,?,?,?,?,?,?)',base)
            db.execute('INSERT OR REPLACE INTO checkpoint VALUES (?,?,?)',(host,ts,uptime))
            db.execute('DELETE FROM samples WHERE ts<?',(ts-self.retention,))
            db.execute('DELETE FROM baseline WHERE ts<?',(ts-self.retention,))
            db.execute('DELETE FROM checkpoint WHERE ts<?',(ts-self.retention,))
        return True
    def collect(self,router):
        rows,uptime=snapshot(router)
        return self.add(router.host,rows,uptime)
    def prune(self,now=None):
        cutoff=int(time.time() if now is None else now)-self.retention
        with closing(self.connect()) as db,db:
            db.execute('DELETE FROM samples WHERE ts<?',(cutoff,))
            db.execute('DELETE FROM baseline WHERE ts<?',(cutoff,))
            db.execute('DELETE FROM checkpoint WHERE ts<?',(cutoff,))
    def devices(self,host):
        with closing(self.connect()) as db:
            return db.execute('SELECT s.mac,s.name FROM samples s JOIN (SELECT mac,MAX(ts) AS latest FROM samples WHERE host=? AND mac<>? GROUP BY mac) q ON q.mac=s.mac AND q.latest=s.ts WHERE s.host=? ORDER BY s.name COLLATE NOCASE',(host,WAN,host)).fetchall()
    def report(self,host,start,end,step,mac='',unit='bit/s'):
        if step<60 or end<=start or end-start>RETENTION+86400:raise ValueError('Период должен быть не более 365 дней.')
        origin=bucket_origin(start,step)
        scope='mac=?' if mac else 'mac<>?'
        args=(host,int(start),int(end),mac or WAN)
        where='host=? AND ts>=? AND ts<? AND '+scope
        # A counter interval crossing the requested beginning is excluded;
        # the end timestamp is assigned to its time bucket, never split/guessed.
        d='CASE WHEN ts-elapsed>=? THEN dl END'
        u='CASE WHEN ts-elapsed>=? THEN ul END'
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            buckets=db.execute(f'SELECT CAST((ts-?)/? AS INTEGER) AS b,SUM({d}),SUM({u}),COUNT({d}),COUNT({u}),COUNT(DISTINCT ts) FROM samples WHERE {where} GROUP BY b ORDER BY b',(origin,step,start,start,start,start,*args)).fetchall()
            # Aggregate rate per snapshot first, then bucket averages/maxima.
            speeds=db.execute(f'SELECT CAST((ts-?)/? AS INTEGER) AS b,AVG(d),AVG(u),MAX(d),MAX(u) FROM (SELECT ts,SUM(down) d,SUM(up) u FROM samples WHERE {where} GROUP BY ts) GROUP BY b ORDER BY b',(origin,step,*args)).fetchall()
            top=db.execute(f'SELECT mac,MAX(name),SUM({d}),SUM({u}),COUNT({d}),COUNT({u}) FROM samples WHERE {where} GROUP BY mac ORDER BY COALESCE(SUM(dl),0)+COALESCE(SUM(ul),0) DESC',(start,start,start,start,*args)).fetchall()
        bd={r[0]:r[1:] for r in buckets};sd={r[0]:tuple(rate(v,unit) for v in r[1:]) for r in speeds}
        timeline=[]
        for i in range(math.ceil((end-origin)/step)):
            dl,ul,nd,nu,count=bd.get(i,(None,None,0,0,0))
            avgd,avgu,maxd,maxu=sd.get(i,(None,None,None,None))
            timeline.append((origin+i*step,dl,ul,avgd,avgu,maxd,maxu,nd,nu,count))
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
