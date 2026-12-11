"""Local administration helpers. No speculative router writes."""
import copy
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import statistics
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from router import local_address, MAC_RE
from device_types import infrastructure, classify, INFRA, UNKNOWN

DEFAULT_GROUP='Без группы'
FIXED_GROUPS={DEFAULT_GROUP,'Дети'}
RESERVED={'все','все группы','избранные'}
EDIT_FIELDS=('name','group','device_type','owner','location','notes','fav','protected')

def transaction(cfg, keys, action, persist):
    before={k:copy.deepcopy(cfg[k]) for k in keys}
    try:
        value=action()
        if not persist():raise OSError('Не удалось сохранить настройки')
        return value
    except Exception:
        for k,v in before.items():
            old=cfg[k]
            if isinstance(old,dict):old.clear();old.update(v)
            elif isinstance(old,list):old[:]=v
            else:cfg[k]=v
        raise

def group_name(value):
    value=str(value).strip()
    if not value or len(value)>60 or value.casefold() in RESERVED or any(ord(c)<32 for c in value):
        raise ValueError('Введите допустимое название группы (1–60 символов).')
    return value

def group_change(cfg,op,old,new,persist):
    if op not in ('add','rename','delete'):raise ValueError('Неизвестная операция')
    if op!='add' and (old not in cfg['groups'] or old in FIXED_GROUPS):
        raise ValueError('Системную группу нельзя переименовать или удалить.')
    if op!='delete':
        new=group_name(new)
        if any(g.casefold()==new.casefold() and g!=old for g in cfg['groups']):
            raise ValueError('Такая группа уже существует.')
    if op=='delete' and any(r.get('group')==old for r in cfg['rules']):
        raise ValueError('Сначала удалите или перенесите расписания этой группы.')
    if op=='delete' and any(r.get('scope')=='Группа' and r.get('key')==old for r in cfg.get('traffic_limits',[])):
        raise ValueError('Сначала удалите или перенесите лимиты этой группы.')
    def work():
        if op=='add':cfg['groups'].append(new)
        else:
            if op=='rename':cfg['groups'][cfg['groups'].index(old)]=new
            else:cfg['groups'].remove(old)
            for m in cfg['devices'].values():
                if m.get('group')==old:m['group']=new if op=='rename' else DEFAULT_GROUP
            for r in cfg['rules']:
                if r.get('group')==old:r['group']=new
            for r in cfg.get('traffic_limits',[]):
                if r.get('scope')=='Группа' and r.get('key')==old:r['key']=new
    keys=('groups','devices','rules')+(('traffic_limits',) if 'traffic_limits' in cfg else ())
    transaction(cfg,keys,work,persist)

def local_net(host):
    return ipaddress.IPv4Network(local_address(host)+'/24',strict=False)

def target_ip(host,target):
    addr=local_address(target)
    if ipaddress.IPv4Address(addr) not in local_net(host):
        raise ValueError('Разрешены адреса в локальном сегменте /24 текущего роутера.')
    return addr

def ping_once(ip):
    ip=local_address(ip)
    cmd=['ping','-n','1','-w','900',ip] if os.name=='nt' else ['ping','-n','-c','1','-W','1',ip]
    try:
        r=subprocess.run(cmd,capture_output=True,timeout=4,creationflags=0x08000000 if os.name=='nt' else 0)
    except (OSError,subprocess.SubprocessError) as exc:
        raise RuntimeError('Не удалось запустить ICMP-проверку') from exc
    text=(r.stdout+r.stderr).decode('oem' if os.name=='nt' else 'utf-8',errors='replace')
    for line in text.splitlines():
        if not re.search(r'\bttl\s*=',line,re.I):continue
        match=re.search(r'(?:time|время)\s*([=<])\s*(\d+(?:[.,]\d+)?)\s*(?:ms|мс)',line,re.I)
        if match:
            ms=float(match[2].replace(',','.'))
            return True,ms/2 if match[1]=='<' else ms
        return True,None
    return False,None

def ping_stats(samples):
    replies=[ms for ok,ms in samples if ok and ms is not None]
    received=sum(ok for ok,_ in samples)
    return {'sent':len(samples),'received':received,
            'loss':round(100*(len(samples)-received)/len(samples),1) if samples else None,
            'min':min(replies) if replies else None,'avg':round(statistics.mean(replies),2) if replies else None,
            'max':max(replies) if replies else None,
            'jitter':round(statistics.mean(abs(b-a) for a,b in zip(replies,replies[1:])),2) if len(replies)>1 else None}

def scan(host,check=ping_once):
    net=local_net(host)
    def probe(addr):
        ip=str(addr)
        try:
            ok,ms=check(ip)
            if ok:return ip,ms
        except Exception:pass
        return None
    with ThreadPoolExecutor(max_workers=16) as pool:
        return [r for r in pool.map(probe,net.hosts()) if r is not None]

def scan_ports(host,ip,ports):
    ip=target_ip(host,ip)
    ports=sorted(set(int(p) for p in ports))
    if not ports or len(ports)>32 or not all(1<=p<=65535 for p in ports):
        raise ValueError('Укажите от 1 до 32 TCP-портов (1–65535).')
    def check(p):
        try:
            with socket.create_connection((ip,p),timeout=.7):return p,'Открыт'
        except OSError:return p,'Нет подтверждённого ответа'
    with ThreadPoolExecutor(max_workers=8) as pool:return list(pool.map(check,ports))

DNS_PROFILES={
    'Cloudflare':('1.1.1.1','1.0.0.1'),
    'Google':('8.8.8.8','8.8.4.4'),
    'Quad9 (фильтрация угроз)':('9.9.9.9','149.112.112.112'),
    'AdGuard (реклама)':('94.140.14.14','94.140.15.15'),
    'Cloudflare Family':('1.1.1.3','1.0.0.3'),
    'AdGuard Family':('94.140.14.15','94.140.15.16')}

def dns_benchmark():
    import dns.resolver
    def check(item):
        label,(ip,second)=item
        resolver=dns.resolver.Resolver(configure=False);resolver.nameservers=[ip];resolver.timeout=1.5;resolver.lifetime=2.0
        samples=[]
        for domain in ('example.com','www.iana.org','www.python.org'):
            start=time.monotonic()
            try:
                resolver.resolve(domain,'A');samples.append((time.monotonic()-start)*1000)
            except Exception:pass
        return label,ip,second,round(statistics.median(samples),1) if samples else None,len(samples)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(check,DNS_PROFILES.items()))
    return sorted(rows,key=lambda x:(x[4]!=3,x[3] is None,x[3] or 0))

def read_oui(path):
    """Import IEEE MA-L CSV or simple OUI text; no network lookup of MACs."""
    import csv
    result={}
    p=Path(path)
    if p.stat().st_size>30*1024*1024:raise ValueError('Слишком большой файл OUI.')
    with p.open(encoding='utf-8-sig',errors='replace',newline='') as f:
        for row in csv.DictReader(f):
            prefix=re.sub(r'[^0-9a-fA-F]','',row.get('Assignment','')).upper()
            name=(row.get('Organization Name') or '').strip()
            if len(prefix)==6 and name:result[prefix]=name[:150]
    if not result:raise ValueError('Не найдено записей IEEE MA-L CSV.')
    return result

def vendor(mac,oui):
    mac=mac.upper().replace('-',':')
    if not MAC_RE.fullmatch(mac):return 'Не определён'
    if int(mac[:2],16)&2:return 'Локальный / случайный MAC'
    return oui.get(mac.replace(':','')[:6],'Нет в локальной базе OUI')

def export_inventory(cfg,path):
    data={'format':'INTERHOST-inventory-v1','devices':{mac:{k:m[k] for k in EDIT_FIELDS if k in m} for mac,m in cfg['devices'].items() if MAC_RE.fullmatch(mac)}}
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

def import_inventory(cfg,path,persist):
    from device_types import TYPES
    p=Path(path)
    if p.stat().st_size>2*1024*1024:raise ValueError('Слишком большой файл.')
    data=json.loads(p.read_text(encoding='utf-8'))
    if data.get('format')!='INTERHOST-inventory-v1' or not isinstance(data.get('devices'),dict):raise ValueError('Неизвестный формат.')
    clean={}
    for mac,m in data['devices'].items():
        if not MAC_RE.fullmatch(mac) or not isinstance(m,dict):raise ValueError('Некорректная запись MAC.')
        item={}
        for k in ('name','owner','location','notes'):
            if isinstance(m.get(k),str):item[k]=m[k][:120 if k=='name' else 250]
        if 'group' in m:item['group']=group_name(m['group'])
        if m.get('device_type') in TYPES:item['device_type']=m['device_type']
        if isinstance(m.get('fav'),bool):item['fav']=m['fav']
        # Never import a request to remove protection or activate blocking.
        if m.get('protected') is True:item['protected']=True
        clean[mac]=item
    def work():
        for mac,m in clean.items():
            if 'group' in m:
                g=next((x for x in cfg['groups'] if x.casefold()==m['group'].casefold()),m['group'])
                if g not in cfg['groups']:cfg['groups'].append(g)
                m['group']=g
            cfg['devices'].setdefault(mac,{}).update(m)
    transaction(cfg,('groups','devices'),work,persist)
    return len(clean)

def pin_hash(pin,salt=None):
    if not re.fullmatch(r'\d{4,12}',pin):raise ValueError('PIN должен содержать 4–12 цифр.')
    salt=salt or secrets.token_hex(16)
    digest=hashlib.pbkdf2_hmac('sha256',pin.encode(),bytes.fromhex(salt),300000).hex()
    return {'salt':salt,'hash':digest}

def pin_valid(pin,record):
    try:return hmac.compare_digest(pin_hash(pin,record['salt'])['hash'],record['hash'])
    except (ValueError,KeyError,TypeError):return False

def latest_release():
    req=urllib.request.Request('https://api.github.com/repos/sovetbaevrs-netizen/interhost-wifi-mini/releases/latest',headers={'User-Agent':'INTERHOST-Network-Pro','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=8) as r:data=json.loads(r.read(512*1024))
    tag=str(data['tag_name'])
    if not re.fullmatch(r'v?\d+(?:\.\d+){1,3}',tag):raise ValueError('Неизвестный формат версии релиза')
    return tag,'https://github.com/sovetbaevrs-netizen/interhost-wifi-mini/releases/tag/'+tag

def version_tuple(s):
    nums=tuple(int(v) for v in s.lstrip('v').split('.'))
    return nums+(0,)*(4-len(nums))

def history_event(meta,kind,value='',now=None):
    events=meta.setdefault('events',[])
    events.append({'ts':time.time() if now is None else now,'kind':kind,'value':str(value)[:200]})
    del events[:-100]

EVENTS={'new':'Новое устройство','ip':'Изменение IP','offline':'Устройство отключилось','low':'Низкая скорость','outage':'Сбой связи'}
ACTIONS={'log':'Записать в журнал','telegram':'Telegram-уведомление','retest':'Повторный замер скорости'}

def event_rule(event,action,category='Все типы',threshold=10):
    from device_types import TYPES,FILTER_ALL
    if event not in EVENTS or action not in ACTIONS:
        raise ValueError('Выберите событие и действие.')
    if category not in (FILTER_ALL,)+TYPES:raise ValueError('Неизвестный тип устройства.')
    if action=='retest' and event!='low':raise ValueError('Повторный замер доступен только для низкой скорости.')
    threshold=float(threshold)
    if not 0<threshold<=10000:raise ValueError('Порог: больше 0 и до 10000 Мбит/с.')
    return {'id':secrets.token_hex(8),'event':event,'action':action,'category':category,'threshold':threshold,'enabled':True}

def event_matches(rule,event,category='',value=None):
    if not rule.get('enabled',True) or rule.get('event')!=event or rule.get('action') not in ACTIONS:return False
    if event in ('new','ip','offline') and rule.get('category','Все типы') not in ('Все типы',category):return False
    if event=='low':
        try:return value is not None and 0<=float(value)<float(rule['threshold'])
        except (KeyError,TypeError,ValueError):return False
    return True
