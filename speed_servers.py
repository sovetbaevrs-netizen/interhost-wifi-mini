"""HTTPS server selection and bounded parallel throughput tests.
Only public test endpoints; no router credentials, proxies, redirects or telemetry.
"""
import ipaddress
import json
import math
import secrets
import socket
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import urlsplit, urljoin, urlencode
from router import NoRedirect

DIRECTORY = 'https://librespeed.org/backend-servers/servers.php'
MIB = 1048576
STREAMS = 4
DOWN = 24 * MIB
UP = 12 * MIB
HEADERS = {'User-Agent': 'INTERHOST-Network-Pro/6.1',
           'Cache-Control': 'no-store', 'Accept-Encoding': 'identity'}

@dataclass(frozen=True)
class Server:
    name: str
    ping: str
    download: str
    upload: str
    cloudflare: bool = False

CLOUDFLARE = Server('Cloudflare (Anycast)', 'https://speed.cloudflare.com/__down',
                    'https://speed.cloudflare.com/__down',
                    'https://speed.cloudflare.com/__up', True)

def secure_origin(url):
    p = urlsplit(url)
    if (p.scheme != 'https' or not p.hostname or p.username or p.password
            or p.port not in (None, 443) or p.fragment):
        raise ValueError('HTTPS endpoint required')
    return p.hostname.lower(), p.port or 443

def public_host(url):
    host, port = secure_origin(url)
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses or not all(ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('Not a public test server')

def parse_directory(data):
    if not isinstance(data, list):
        raise ValueError('Invalid server directory')
    servers = [CLOUDFLARE]
    seen = {secure_origin(CLOUDFLARE.download)}
    for row in data[:64]:
        try:
            base = row['server']
            if base.startswith('//'):
                base = 'https:' + base
            origin = secure_origin(base)
            if origin in seen:
                continue
            urls = [urljoin(base.rstrip('/') + '/', row[key])
                    for key in ('pingURL', 'dlURL', 'ulURL')]
            if any(secure_origin(u) != origin for u in urls):
                continue
            name = ' '.join(str(row['name']).split())[:120]
            servers.append(Server(name or origin[0], *urls))
            seen.add(origin)
        except (KeyError, TypeError, AttributeError, ValueError):
            continue
        if len(servers) >= 32:
            break
    return servers

def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

def request(url, params, data=None, timeout=8):
    query = urlencode(dict(params, r=secrets.token_hex(8)))
    headers = dict(HEADERS)
    if data is not None:
        headers['Content-Type'] = 'application/octet-stream'
    req = urllib.request.Request(url + ('&' if '?' in url else '?') + query,
                                 data=data, headers=headers)
    return opener().open(req, timeout=timeout)

def candidates():
    try:
        with request(DIRECTORY, {}, timeout=5) as r:
            data = json.loads(r.read(512 * 1024))
        return parse_directory(data)
    except Exception:
        return [CLOUDFLARE]

def ping_server(server):
    public_host(server.ping)
    # Fresh HTTPS requests include TCP/TLS latency; do not call this ICMP ping.
    timings = []
    for _ in range(2):
        start = time.monotonic()
        with request(server.ping, {'bytes': 1} if server.cloudflare else {}, timeout=4) as r:
            if r.status != 200 or len(r.read(2)) > 1:
                raise ValueError('Unexpected ping response')
        timings.append((time.monotonic() - start) * 1000)
    return statistics.median(timings)

def transfer(server, n, upload=False, timeout=15):
    url = server.upload if upload else server.download
    params = {'bytes': n} if server.cloudflare else (
        {} if upload else {'ckSize': math.ceil(n / MIB)})
    with request(url, params, data=secrets.token_bytes(n) if upload else None,
                 timeout=timeout) as r:
        if r.status != 200:
            raise ValueError('HTTP status')
        if upload:
            body = r.read(4097)
            if len(body) > 4096 or 'text/html' in r.headers.get('Content-Type', '').lower():
                raise ValueError('Unexpected upload response')
            return n
        if 'text/html' in r.headers.get('Content-Type', '').lower():
            raise ValueError('Unexpected download response')
        count = 0
        start = time.monotonic()
        while count < n:
            chunk = r.read(min(262144, n - count))
            if not chunk:
                break
            count += len(chunk)
            if time.monotonic() - start > 90:
                raise TimeoutError('Download deadline')
        if count != n:
            raise ValueError('Incomplete download')
        return count

def phase(server, n, upload=False, streams=STREAMS):
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=streams) as pool:
        jobs = [pool.submit(transfer, server, n, upload) for _ in range(streams)]
        total = sum(job.result() for job in jobs)
    return round(total * 8 / max(.001, time.monotonic() - start) / 1e6, 2)

def shortlist(servers, ping=ping_server, probe=None):
    """Prefer network proximity, then compare actual throughput sequentially."""
    if probe is None:
        probe = lambda s: phase(s, 2 * MIB, streams=2)
    def check(server):
        try:
            latency = ping(server)
            if math.isfinite(latency) and latency >= 0:
                return latency, server
        except Exception:
            pass
        return None
    with ThreadPoolExecutor(max_workers=12) as pool:
        reachable = [x for x in pool.map(check, servers) if x is not None]
    reachable.sort(key=lambda x: x[0])
    if not reachable:
        raise ConnectionError('No reachable test servers')
    best_latency = reachable[0][0]
    nearby = [x for x in reachable if x[0] <= best_latency + max(30, best_latency * .5)][:3]
    # Do not benchmark several servers simultaneously: they would compete for bandwidth.
    ranked = []
    for latency, server in nearby:
        try:
            speed = probe(server)
            if math.isfinite(speed) and speed > 0:
                ranked.append((speed, latency, server))
        except Exception:
            pass
    ranked.sort(key=lambda x: (-x[0], x[1]))
    return [(server, latency) for _, latency, server in ranked]

def measure_best(allow_cloudflare=True,selected=''):
    servers = candidates()
    if not allow_cloudflare:
        servers = [s for s in servers if not s.cloudflare]
    if selected:servers=[s for s in servers if s.download==selected]
    if not servers:
        raise ConnectionError('Выбранный сервер LibreSpeed не найден в каталоге' if selected else 'Каталог LibreSpeed недоступен')
    ranked = shortlist(servers)
    # One fallback if the selected server fails during the actual test.
    for server, latency in ranked[:2]:
        try:
            transfer(server, MIB)
            down = phase(server, DOWN)
            up = phase(server, UP, True)
            if down <= 0 or up <= 0:
                raise ValueError('Invalid speed')
            return down, up, round(latency, 1), server.name
        except Exception:
            continue
    raise ConnectionError('No test server completed both phases')
