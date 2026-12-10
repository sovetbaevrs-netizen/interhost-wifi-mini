"""Normalize documented MiWiFi fields; missing values never become zero."""
import math, re, sqlite3, time, csv, threading
from collections import deque
from contextlib import closing
from datetime import datetime
from router import MAC_RE
from control_api import clean

def num(v):
    if isinstance(v,bool):return None
    try:n=float(v);return n if math.isfinite(n) and n>=0 else None
    except (ValueError,TypeError,OverflowError):return None

def rate(v,unit='bit/s'):
    n=num(v);return None if n is None else n*(8 if unit=='B/s' else 1)/1e6

def fmt(v,unit='',digits=2):return '—' if v is None else f'{v:,.{digits}f}'.replace(',',' ').replace('.',',')+(' '+unit if unit else '')
def volume(v):
    n=num(v)
    if n is None:return '—'
    for u,d in [('ТБ',1e12),('ГБ',1e9),('МБ',1e6),('КБ',1e3)]:
        if n>=d:return fmt(n/d,u)
    return fmt(n,'Б',0)
def duration(v):
    n=num(v)
    if n is None:return '—'
    n=int(n);d,n=divmod(n,86400);h,n=divmod(n,3600);m,s=divmod(n,60)
    return (f'{d} д ' if d else '')+f'{h:02d}:{m:02d}:{s:02d}'

def normalize(data, status=None, unit='bit/s'):
    if not isinstance(data,dict) or not isinstance(data.get('list'),list):raise ValueError('Неизвестный формат списка устройств')
    extra={}
    if isinstance(status,dict):
        for x in status.get('dev',[]) if isinstance(status.get('dev'),list) else []:
            if isinstance(x,dict):extra[str(x.get('mac','')).upper().replace('-',':')]=x
    result={}
    for x in data['list']:
        if not isinstance(x,dict):continue
        mac=str(x.get('mac','')).upper().replace('-',':')
        if not MAC_RE.fullmatch(mac):continue
        s=dict(extra.get(mac,{}));s.update(x.get('statistics') if isinstance(x.get('statistics'),dict) else {})
        rawip=x.get('ip',[]);rawip=rawip if isinstance(rawip,list) else [rawip];ips=[v.get('ip') if isinstance(v,dict) else v for v in rawip];ips=[v for v in ips if isinstance(v,str) and v and v!='0.0.0.0'];statip=s.get('ip');
        if isinstance(statip,str) and statip and statip!='0.0.0.0':ips.append(statip)
        result[mac]={'ip':', '.join(dict.fromkeys(ips)) or '—','mac':mac,'name':str(x.get('name') or s.get('devname') or mac),'down':rate(s.get('downspeed'),unit),'up':rate(s.get('upspeed'),unit),'download':num(s.get('download')),'upload':num(s.get('upload')),'online':num(s.get('online')),'signal':str(x.get('signal')) if isinstance(x.get('signal'),(str,int,float)) else '','status':{'1':'В сети','0':'Не в сети'}.get(str(x.get('online')),'—')}
    return list(result.values())

LABELS={'code':'Код ответа','hardware':'Оборудование','platform':'Модель','version':'Прошивка','channel':'Канал','mac':'MAC','ip':'IP-адрес','lanip':'LAN IP','netmask':'Маска сети','gateway':'Шлюз','dns':'DNS','dns1':'DNS 1','dns2':'DNS 2','wan':'WAN','lan':'LAN','mem':'Память','cpu':'Процессор','load':'Нагрузка','usage':'Использование','total':'Всего','hz':'Частота','core':'Ядра','temperature':'Температура','uptime':'Время работы','count':'Устройства','online':'В сети / длительность','all':'Всего','ssid':'Имя Wi-Fi','encryption':'Шифрование','status':'Статус','download':'Получено','upload':'Отправлено','downspeed':'Скорость загрузки','upspeed':'Скорость отдачи','maxdownloadspeed':'Макс. загрузка','maxuploadspeed':'Макс. отдача','dev':'Устройства','list':'Список','name':'Имя','devname':'Имя устройства','statistics':'Счётчики','signal':'Сигнал','authority':'Доступ','on':'Включено','hidden':'Скрыто','bandwidth':'Ширина канала','type':'Тип','mode':'Режим','start':'Начало','end':'Конец','leasetime':'Срок аренды','dhcp':'DHCP','mtu':'MTU','code':'Код ответа'}

def readable(data,unit='bit/s'):
    lines=[]
    def walk(x,depth=0,key=''):
        pad='  '*depth
        if isinstance(x,dict):
            for k,v in x.items():
                if k=='code' and v in (0,'0'):continue
                label=LABELS.get(str(k).lower(),str(k))
                if isinstance(v,(dict,list)):
                    lines.append(pad+label+':');walk(v,depth+1,str(k))
                else:
                    lk=str(k).lower();s=str(v) if v is not None and v!='' else '—'
                    if lk in ('download','upload'):s=volume(v)
                    elif lk in ('downspeed','upspeed','maxdownloadspeed','maxuploadspeed'):s=fmt(rate(v,unit),'Мбит/с')
                    elif lk=='uptime':s=duration(v)
                    elif isinstance(v,bool):s='Да' if v else 'Нет'
                    lines.append(pad+label+' — '+s)
        elif isinstance(x,list):
            for i,v in enumerate(x):
                if isinstance(v,(dict,list)):lines.append(pad+f'№ {i+1}');walk(v,depth+1,key)
                else:lines.append(pad+'• '+str(v))
            if not x:lines.append(pad+'Нет данных')
        else:lines.append(pad+str(x))
    walk(clean(data));return '\n'.join(lines) or 'Нет данных'

class LiveHistory:
    def __init__(self,path):self.path=path;self.recent={};self.lock=threading.Lock()
    def connect(self):
        db=sqlite3.connect(self.path,timeout=5);db.execute('CREATE TABLE IF NOT EXISTS live (host TEXT, ts REAL, down REAL, up REAL, cpu REAL, mem REAL, PRIMARY KEY(host,ts))');return db
    def add(self,host,status,unit='bit/s',now=None):
        now=time.time() if now is None else now
        wan=status.get('wan') or {};cpu=status.get('cpu') or {};mem=status.get('mem') or {}
        if not all(isinstance(x,dict) for x in (wan,cpu,mem)):return
        # Store unconverted rates so changing units updates historic charts consistently.
        vals=(num(wan.get('downspeed')),num(wan.get('upspeed')),num(cpu.get('load')),num(mem.get('usage')))
        if all(v is None for v in vals):return
        with self.lock:self.recent.setdefault(host,deque(maxlen=180)).append((now,*vals))
        with closing(self.connect()) as db,db:
            db.execute('INSERT OR REPLACE INTO live VALUES (?,?,?,?,?,?)',(host,int(now//60)*60,*vals));db.execute('DELETE FROM live WHERE ts<?',(now-30*86400,))
    def live_rows(self,host,unit='bit/s'):
        with self.lock:rows=list(self.recent.get(host,()))
        return [(ts,rate(d,unit),rate(u,unit),c,m) for ts,d,u,c,m in rows]
    def rows(self,host,seconds=86400,unit='bit/s',now=None):
        now=time.time() if now is None else now
        with closing(self.connect()) as db,db:
            db.execute('DELETE FROM live WHERE ts<?',(now-30*86400,));rows=db.execute('SELECT ts,down,up,cpu,mem FROM live WHERE host=? AND ts>=? ORDER BY ts',(host,now-seconds)).fetchall()
        return [(ts,rate(d,unit),rate(u,unit),c,m) for ts,d,u,c,m in rows]
