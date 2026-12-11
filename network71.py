"""7.1 local availability, observed quotas, reports and consistent backups."""
import copy
import ipaddress
import json
import math
import secrets
import socket
import sqlite3
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime,timedelta
from pathlib import Path
from professional_core import ping_once,target_ip
from router import local_address
from traffic_history import WAN

DAYS=(30,90,180,365)
PERIODS=('Сутки','Неделя','Месяц')
SCOPES=('WAN','Устройство','Группа')
MAX_TARGETS=32
MAX_LIMITS=30

def new_target(host,name,ip,method='ICMP',port=443):
    ip=target_ip(host,ip)
    if method not in ('ICMP','TCP'):raise ValueError('Выберите ICMP или TCP.')
    port=int(port)
    if not 1<=port<=65535:raise ValueError('Порт 1–65535.')
    name=str(name).strip()[:100] or ip
    return dict(id=secrets.token_hex(8),name=name,ip=ip,method=method,port=port)

def probe(host,t):
    try:
        ip=target_ip(host,t['ip'])
        if t['method']=='ICMP':
            ok,ms=ping_once(ip);return t['id'],int(ok),ms
        port=int(t['port'])
        if t['method']!='TCP' or not 1<=port<=65535:raise ValueError('Некорректный TCP')
        start=time.monotonic()
        try:
            with socket.create_connection((ip,port),timeout=2):pass
            return t['id'],1,round((time.monotonic()-start)*1000,2)
        except OSError:return t['id'],0,None
    except Exception:return t.get('id',''),None,None

class Availability:
    def __init__(self,path):self.path=Path(path)
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS probes(host TEXT,id TEXT,ts INTEGER,ok INTEGER,ms REAL,PRIMARY KEY(host,id,ts))')
                db.execute('CREATE INDEX IF NOT EXISTS probe_ts ON probes(ts)')
            return db
        except Exception:db.close();raise
    def collect(self,host,targets,days=30):
        with ThreadPoolExecutor(max_workers=8) as pool:rows=list(pool.map(lambda t:probe(host,t),targets[:MAX_TARGETS]))
        ts=int(time.time())
        with closing(self.connect()) as db,db:
            db.executemany('INSERT OR REPLACE INTO probes VALUES(?,?,?,?,?)',[(host,id,ts,ok,ms) for id,ok,ms in rows])
            db.execute('DELETE FROM probes WHERE ts<?',(ts-days*86400,))
        return rows
    def stats(self,host,days=1):
        with closing(self.connect()) as db:
            return {r[0]:r[1:] for r in db.execute('SELECT id,COUNT(ok),SUM(ok),AVG(ms),MAX(ms) FROM probes WHERE host=? AND ts>=? GROUP BY id',(host,time.time()-days*86400))}
    def history(self,host,id,days=1):
        with closing(self.connect()) as db:return db.execute('SELECT ts,ok,ms FROM probes WHERE host=? AND id=? AND ts>=? ORDER BY ts',(host,id,time.time()-days*86400)).fetchall()
    def latest(self,host):
        with closing(self.connect()) as db:return {r[0]:r[1:] for r in db.execute('SELECT p.id,p.ts,p.ok,p.ms FROM probes p JOIN (SELECT id,MAX(ts) t FROM probes WHERE host=? GROUP BY id) q ON p.id=q.id AND p.ts=q.t WHERE p.host=?',(host,host))}

def transition(previous,ok):
    failures,alerted=previous
    if ok is None:return (0,alerted),None
    if ok:
        return (0,False),'restore' if alerted else None
    failures+=1
    return (failures,alerted or failures>=3),'failure' if failures>=3 and not alerted else None

def period_start(period,now=None):
    dt=datetime.fromtimestamp(time.time() if now is None else now)
    day=dt.replace(hour=0,minute=0,second=0,microsecond=0)
    if period=='Сутки':start=day
    elif period=='Неделя':start=day-timedelta(days=day.weekday())
    elif period=='Месяц':start=day.replace(day=1)
    else:raise ValueError('Некорректный период')
    return int(start.timestamp())

def new_limit(scope,key,period,gb):
    gb=float(gb)
    if scope not in SCOPES or period not in PERIODS or not math.isfinite(gb) or not 0<gb<=1000000:raise ValueError('Проверьте объект, период и лимит ГБ.')
    if scope!='WAN' and not key:raise ValueError('Выберите устройство или группу')
    return dict(id=secrets.token_hex(8),scope=scope,key=key,period=period,gb=gb)

def quota(history,host,rule,devices,now=None):
    end=int(time.time() if now is None else now)+1
    start=period_start(rule['period'],end-1)
    scope,key=rule['scope'],rule['key']
    mac=WAN if scope=='WAN' else key if scope=='Устройство' else ''
    report=history.report(host,start,end,86400,mac)
    rows=report['top']
    if scope=='Группа':rows=[r for r in rows if devices.get(r[0],{}).get('group','Без группы')==key]
    known=[v for r in rows for v in r[2:4] if v is not None]
    used=sum(known) if known else None
    percent=None if used is None else used/(rule['gb']*1e9)*100
    return dict(id=rule['id'],start=start,used=used,percent=percent,intervals=sum(r[4]+r[5] for r in rows),samples=report['samples'])

def threshold(percent):
    return max((v for v in (80,90,100) if percent is not None and percent>=v),default=0)

def heatmap(history,host,start,end,mac=''):
    # Hour/day-of-week mean observed bytes per measured hour; no fake zero.
    with closing(history.connect()) as db:
        sql="SELECT strftime('%w',ts,'unixepoch','localtime'),strftime('%H',ts,'unixepoch','localtime'),strftime('%Y-%m-%d',ts,'unixepoch','localtime'),SUM(CASE WHEN ts-elapsed>=? THEN dl END),SUM(CASE WHEN ts-elapsed>=? THEN ul END) FROM samples WHERE host=? AND ts>=? AND ts<? AND "+('mac=?' if mac else 'mac<>?')+" GROUP BY 1,2,3"
        rows=db.execute(sql,(start,start,host,start,end,mac or WAN)).fetchall()
    groups={}
    for day,hour,date,d,u in rows:
        if d is None and u is None:continue
        groups.setdefault(((int(day)+6)%7,int(hour)),[]).append((d or 0)+(u or 0))
    return {key:(sum(v)/len(v),len(v)) for key,v in groups.items()}

def comparison(history,host,start,end,mac=''):
    length=end-start
    a=history.report(host,start,end,86400,mac)
    b=history.report(host,start-length,start,86400,mac)
    def total(r):
        vals=[r[k] for k in ('download','upload') if r[k] is not None]
        return sum(vals) if vals else None
    current,previous=total(a),total(b)
    pct=None if current is None or previous is None or previous<=0 else (current/previous-1)*100
    return current,previous,pct,a['samples'],b['samples']

def archive(base,path,config):
    """Snapshot each SQLite database via online backup; never copy live DB bytes."""
    base=Path(base);path=Path(path)
    allowed=('speed.sqlite3','live.sqlite3','watch.sqlite3','traffic.sqlite3','availability.sqlite3')
    with tempfile.TemporaryDirectory() as temp:
        temp=Path(temp)
        cfg=copy.deepcopy(config)
        # Credentials are kept outside JSON; strip any legacy secrets as well.
        def scrub(x):
            if isinstance(x,dict):
                return {k:scrub(v) for k,v in x.items() if not any(s in k.casefold() for s in ('password','token','secret','pin_lock'))}
            if isinstance(x,list):return [scrub(v) for v in x]
            return x
        (temp/'settings.json').write_text(json.dumps(scrub(cfg),ensure_ascii=False,indent=2),encoding='utf-8')
        for name in allowed:
            source=base/name
            if not source.exists():continue
            with closing(sqlite3.connect(source,timeout=10)) as db,closing(sqlite3.connect(temp/name)) as dest:db.backup(dest,pages=128,sleep=.05)
        tmp=path.with_name(path.name+'.tmp')
        try:
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
                for item in temp.iterdir():z.write(item,item.name)
                z.writestr('README.txt','INTERHOST 7.1. Local archive; no Windows credential vault or PIN. Databases are individually consistent snapshots, not one simultaneous transaction. Restore only with application closed; preserve existing files first.')
            tmp.replace(path)
        finally:
            if tmp.exists():tmp.unlink()

def report_files(history,host,start,end,folder,label):
    from report_v6 import xlsx,pdf
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    r=history.report(host,start,end,86400,WAN)
    def text(v):return '—' if v is None else f'{v/1e9:.3f} ГБ'
    rows=[('Период',datetime.fromtimestamp(start).isoformat(sep=' ',timespec='minutes')+' — '+datetime.fromtimestamp(end).isoformat(sep=' ',timespec='minutes')),('WAN получено (наблюдалось)',text(r['download'])),('WAN отправлено (наблюдалось)',text(r['upload'])),('Снимки',r['samples']),('Известные интервалы ↓/↑',f"{r['valid_down']}/{r['valid_up']}"),('Пик загрузки Мбит/с',r['peak_down']),('Пик отдачи Мбит/с',r['peak_up']),('Примечание','Наблюдаемые данные API, неполный учёт возможен.')]
    # Use existing report writer, which accepts summary rows + speed / watch rows.
    x=folder/(label+'.xlsx');p=folder/(label+'.pdf')
    xlsx(x,host,rows,[],[]);pdf(p,host,rows,[],[])
    return str(x),str(p)


def health_score(stats,ids):
    """Unweighted average of per-target successful probe ratios (not an SLA)."""
    values=[]
    for id in ids:
        count,success,*_=stats.get(id,(0,None))
        if count>=3 and success is not None:values.append(100*success/count)
    return (round(sum(values)/len(values),1) if values else None,len(values),len(ids))

def release_asset():
    import urllib.request,re
    from professional_core import version_tuple
    url='https://api.github.com/repos/sovetbaevrs-netizen/interhost-wifi-mini/releases/latest'
    req=urllib.request.Request(url,headers={'User-Agent':'INTERHOST-Network-Pro','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=12) as r:
        data=json.loads(r.read(1024*1024))
    tag=str(data.get('tag_name',''))
    if not re.fullmatch(r'v\d+(?:\.\d+){1,3}',tag):raise ValueError('Неизвестная версия релиза')
    asset=next((a for a in data.get('assets',[]) if a.get('name')=='INTERHOST_Network_Pro.exe'),None)
    if not asset:raise ValueError('В релизе отсутствует EXE')
    digest=str(asset.get('digest',''))
    if not re.fullmatch(r'sha256:[a-f0-9]{64}',digest):raise ValueError('GitHub не предоставил SHA-256 файла')
    size=int(asset.get('size',0))
    if not 0<size<=250*1024*1024:raise ValueError('Недопустимый размер файла')
    return {'tag':tag,'digest':digest[7:],'size':size,'url':'https://github.com/sovetbaevrs-netizen/interhost-wifi-mini/releases/download/'+tag+'/INTERHOST_Network_Pro.exe'}

def download_release(asset,path):
    import hashlib,urllib.request
    from urllib.parse import urlsplit
    path=Path(path);tmp=path.with_name(path.name+'.partial')
    if path.exists() or tmp.exists():raise FileExistsError('Выберите новое имя файла, существующий EXE не перезаписывается.')
    # Only the repository's release URL, followed by GitHub's HTTPS CDN.
    import re
    tag=asset['tag']
    if not re.fullmatch(r'v\d+(?:\.\d+){1,3}',tag):raise ValueError('Недопустимый тег')
    expected='https://github.com/sovetbaevrs-netizen/interhost-wifi-mini/releases/download/'+tag+'/INTERHOST_Network_Pro.exe'
    if asset['url']!=expected:raise ValueError('Недопустимый URL')
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            p=urlsplit(newurl)
            if p.scheme!='https' or p.hostname not in ('github.com','release-assets.githubusercontent.com','objects.githubusercontent.com','github-releases.githubusercontent.com') or p.username or p.password:
                raise ValueError('Неподдерживаемый адрес перенаправления')
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    opener=urllib.request.build_opener(Redirect())
    hash=hashlib.sha256();total=0
    try:
        with opener.open(urllib.request.Request(expected,headers={'User-Agent':'INTERHOST-Network-Pro'}),timeout=30) as r,tmp.open('xb') as f:
            while True:
                block=r.read(1024*1024)
                if not block:break
                total+=len(block)
                if total>asset['size']:raise ValueError('Размер не совпал с метаданными GitHub')
                hash.update(block);f.write(block)
        if total!=asset['size'] or hash.hexdigest()!=asset['digest']:raise ValueError('Размер или SHA-256 не совпали')
        # No launching, self-overwrite or elevation; move only after verification.
        if path.exists():raise FileExistsError('Файл уже существует')
        tmp.rename(path)
        return str(path)
    finally:
        if tmp.exists():tmp.unlink()
