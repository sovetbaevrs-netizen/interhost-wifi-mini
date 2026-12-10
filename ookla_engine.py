"""Independent HTTP measurement against public Speedtest.net server listings.
No proprietary CLI, account, result submission, credentials or browser emulation.
"""
import base64
import http.client
import ipaddress
import json
import math
import re
import secrets
import socket
import ssl
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit, urlencode

DIRECTORY = 'https://www.speedtest.net/api/js/servers'
MIB = 1024 * 1024
HEADERS = {'User-Agent':'INTERHOST-Network-Pro/6.1',
           'Cache-Control':'no-cache, no-store','Accept-Encoding':'identity'}
PORTS = {80,443,8080,8443,5060,5061}

@dataclass(frozen=True)
class Server:
    name: str
    upload: str

def endpoint(url):
    p=urlsplit(url)
    if (p.scheme not in ('https','http') or not p.hostname or p.username or
            p.password or p.fragment or p.port not in PORTS|{None}):
        raise ValueError('Недопустимый адрес сервера')
    if not p.hostname.isascii() or any(c.isspace() for c in p.hostname):
        raise ValueError('Недопустимое имя сервера')
    return p

def parse_servers(data):
    if not isinstance(data,list):
        raise ValueError('Каталог Speedtest вернул неизвестный формат')
    seen=set(); out=[]
    for row in data[:30]:
        try:
            p=endpoint(row['url'])
            if not p.path.endswith('/upload.php') or p.query:
                continue
            label=' '.join(', '.join(str(row.get(k) or '') for k in ('sponsor','name','country') if row.get(k)).split())[:130]
            # HTTPS is attempted first when the directory advertises an HTTP
            # legacy URL. Plain HTTP is allowed only for advertised public test
            # endpoints; it carries synthetic bytes, never router information.
            urls=[urlunsplit(('https',p.netloc,p.path,'','')),p.geturl()] if p.scheme=='http' else [p.geturl()]
            for url in urls:
                if url not in seen:
                    seen.add(url);out.append(Server(label or p.hostname,url))
        except (KeyError,TypeError,AttributeError,ValueError):
            continue
    return out[:30]

def public_addresses(host,port):
    records=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    if not records or not all(ipaddress.ip_address(r[4][0]).is_global for r in records):
        raise ValueError('Сервер разрешается в непубличный адрес')
    return list(dict.fromkeys(r[4][0] for r in records))

def connection(url,timeout):
    p=endpoint(url);port=p.port or (443 if p.scheme=='https' else 80)
    ips=public_addresses(p.hostname,port)
    cls=http.client.HTTPSConnection if p.scheme=='https' else http.client.HTTPConnection
    conn=cls(p.hostname,port,timeout=timeout)
    # Pin the validated IP while retaining the original TLS hostname and Host.
    def connect():
        last=None
        for ip in ips[:3]:
            raw=None
            try:
                raw=socket.create_connection((ip,port),timeout=timeout)
                conn.sock=ssl.create_default_context().wrap_socket(raw,server_hostname=p.hostname) if p.scheme=='https' else raw
                return
            except OSError as exc:
                if raw:raw.close()
                last=exc
        raise last or OSError('Не удалось подключиться')
    conn.connect=connect
    return conn

@contextmanager
def response(url, params=None, payload=None, timeout=8):
    p=endpoint(url)
    query=urlencode(dict(params or {},r=secrets.token_hex(6)))
    path=(p.path or '/')+'?'+('&'.join(x for x in (p.query,query) if x))
    headers=dict(HEADERS)
    if payload is not None:
        headers['Content-Type']='application/x-www-form-urlencoded'
    conn=connection(url,timeout)
    try:
        conn.request('POST' if payload is not None else 'GET',path,body=payload,headers=headers)
        r=conn.getresponse()
        if r.status!=200:
            raise ConnectionError(f'HTTP {r.status}')
        yield r
    finally:
        conn.close()

def discover():
    try:
        with response(DIRECTORY,{'engine':'js','https_functional':'true','limit':20},timeout=15) as r:
            raw=r.read(512*1024+1)
        if len(raw)>512*1024:raise ValueError('Слишком большой каталог')
        servers=parse_servers(json.loads(raw))
        if not servers:raise ValueError('Нет подходящих серверов')
        return servers
    except Exception as exc:
        raise ConnectionError('Speedtest.net: каталог серверов — '+str(exc)[:160]) from exc

def sibling(server,file):
    return server.upload.rsplit('/',1)[0]+'/'+file

def latency(server):
    samples=[]
    for _ in range(2):
        start=time.monotonic()
        with response(sibling(server,'latency.txt'),timeout=4) as r:
            if r.read(32).strip()!=b'test=test':
                raise ValueError('Сервер не подтвердил тест задержки')
        samples.append((time.monotonic()-start)*1000)
    return statistics.median(samples)

def choose(servers,ping=latency):
    def probe(s):
        try:
            n=ping(s)
            if math.isfinite(n) and n>=0:return n,s
        except Exception:pass
        return None
    with ThreadPoolExecutor(max_workers=10) as pool:
        valid=[x for x in pool.map(probe,servers) if x is not None]
    # Prefer HTTPS for the same endpoint, then choose by network latency.
    valid.sort(key=lambda x:x[0])
    unique={}
    for n,s in valid:
        key=urlsplit(s.upload).netloc
        if key not in unique or s.upload.startswith('https:') and not unique[key][1].upload.startswith('https:'):
            unique[key]=(n,s)
    return sorted(unique.values(),key=lambda x:x[0])

def download(server,deadline):
    total=0
    # Large real test files, repeated until the duration/volume cap.
    while time.monotonic()<deadline and total<32*MIB:
        with response(sibling(server,'random4000x4000.jpg'),timeout=7) as r:
            first=r.read(2)
            if first!=b'\xff\xd8':
                raise ValueError('Некорректный файл замера')
            total+=2
            while time.monotonic()<deadline and total<32*MIB:
                block=r.read(min(128*1024,32*MIB-total))
                if not block:break
                total+=len(block)
    return total

def upload(server,deadline,payload):
    total=0
    while time.monotonic()<deadline and total<16*MIB:
        with response(server.upload,payload=payload,timeout=7) as r:
            body=r.read(4097)
            if len(body)>4096 or not re.fullmatch(rb'(?:size=\d+|ok|OK)\s*',body.strip()):
                raise ValueError('Сервер не подтвердил отдачу')
        total+=len(payload)
    return total

def phase(server,is_upload=False,seconds=15,streams=4):
    payload=b'content1='+base64.b64encode(secrets.token_bytes(768*1024)) if is_upload else None
    start=time.monotonic();deadline=start+seconds
    with ThreadPoolExecutor(max_workers=streams) as pool:
        jobs=[pool.submit(upload,server,deadline,payload) if is_upload else pool.submit(download,server,deadline) for _ in range(streams)]
        counts=[j.result() for j in jobs]
    total=sum(counts)
    if total<64*1024:raise ValueError('Недостаточно переданных данных')
    return round(total*8/max(.001,time.monotonic()-start)/1e6,2)

def measure_speedtest(selected=''):
    servers=discover()
    if selected:
        servers=[s for s in servers if s.upload==selected]
        if not servers:raise ConnectionError('Выбранный сервер Speedtest.net не найден в каталоге')
    ranked=choose(servers)
    if not ranked:
        raise ConnectionError('Speedtest.net: ни один сервер не ответил на проверку задержки')
    # Compare the three closest using short downloads; then try the two
    # fastest candidates. A failed phase never produces a numeric result.
    near=ranked[:3]; tested=[]; errors=[]
    for ping,server in near:
        try:tested.append((phase(server,seconds=2,streams=2),ping,server))
        except Exception as exc:errors.append('пробная загрузка: '+str(exc)[:100])
    tested.sort(key=lambda x:(-x[0],x[1]))
    for probe_speed,ping,server in tested[:2]:
        stage='загрузка'
        try:
            streams=8 if probe_speed>=55 else 4
            down=phase(server,streams=streams)
            stage='отдача';up=phase(server,True,streams=streams)
            if not all(math.isfinite(v) for v in (down,up,ping)) or down<=0 or up<=0:
                raise ValueError('Неполный результат')
            protocol=urlsplit(server.upload).scheme.upper()
            return down,up,round(ping,1),f'Speedtest.net ({protocol}) • {server.name}'
        except Exception as exc:errors.append(stage+': '+str(exc)[:100])
    raise ConnectionError('Speedtest.net: '+('; '.join(errors[-3:]) or 'нет успешного замера'))
