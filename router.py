import hashlib
import ssl
import http.cookiejar
import ipaddress
import json
import queue
import re
import secrets
import socket
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, messagebox
from dataclasses import dataclass
from identity import router_identity

VERSION = '3.0'
MAC_RE = re.compile(r'^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$')

class RouterError(Exception):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def local_address(value):
    try:
        value = value.strip()
        if '://' in value:
            u = urllib.parse.urlsplit(value)
            if u.scheme not in ('http','https') or u.username or u.password or u.path not in ('','/') or u.query or u.fragment or u.port not in (None,80 if u.scheme=='http' else 443): raise ValueError()
            value = u.hostname or ''
        addr = ipaddress.IPv4Address(value)
    except ValueError:
        raise RouterError('Введите локальный IPv4-адрес роутера, например 192.168.1.1.') from None
    if not any(addr in ipaddress.IPv4Network(net) for net in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','169.254.0.0/16')):
        raise RouterError('Разрешены только локальные IPv4-адреса.')
    return str(addr)

def bit(value):
    if value is True or str(value) == '1': return True
    if value is False or str(value) == '0': return False
    return None

def extract_login(html):
    def get(name):
        letters = r'\s*'.join(name)
        m = re.search(r'\b' + letters + r'\b[\'"]?\s*[=:]\s*[\'"]([^\'"]+)[\'"]', html, re.I)
        return m.group(1) if m else None
    mode = re.search(r'\b' + r'\s*'.join('newEncryptMode') + r'\b\s*[:=]\s*[\'"]?([01])\b', html, re.I)
    if not mode:
        mode = re.search(r'\bnewEncryptMode\s*=\s*parseInt\(\s*[\'\"]?([01])', html, re.I)
    return get('key'), get('deviceId'), int(mode.group(1)) if mode else None

def password_hash(password, key, nonce, mode):
    digest = hashlib.sha256 if mode == 1 else hashlib.sha1
    return digest((nonce + digest((password + key).encode('utf-8')).hexdigest()).encode('utf-8')).hexdigest()

@dataclass(frozen=True)
class Device:
    mac: str
    name: str
    ips: tuple
    online: object
    wan: object
    protected: bool = False
    name_source: str = "Роутер"
    model: str = ""

    @property
    def ip_text(self): return ', '.join(self.ips) or '—'
    @property
    def online_text(self): return {True:'В сети',False:'Не в сети',None:'Неизвестно'}[self.online]
    @property
    def wan_text(self): return {True:'Разрешён',False:'Заблокирован',None:'Неизвестно'}[self.wan]

def parse_devices(data, own_ip):
    if not isinstance(data.get('list'), list):
        raise RouterError('Прошивка вернула неизвестный формат списка устройств.')
    rows = {}
    router_mac = str(data.get('mac','')).upper()
    for item in data['list']:
        if not isinstance(item, dict): continue
        mac = str(item.get('mac','')).upper().replace('-',':')
        if not MAC_RE.fullmatch(mac): continue
        raw = item.get('ip', [])
        if not isinstance(raw, list): raw = [raw]
        ips = []
        for entry in raw:
            v = entry.get('ip') if isinstance(entry, dict) else entry
            if isinstance(v, str) and v and v != '0.0.0.0': ips.append(v)
        stats = item.get('statistics')
        if isinstance(stats, dict) and isinstance(stats.get('ip'), str) and stats['ip'] not in ('','0.0.0.0'):
            ips.append(stats['ip'])
        ips = tuple(dict.fromkeys(ips))
        authority = item.get('authority')
        wan = bit(authority.get('wan')) if isinstance(authority, dict) else None
        name, source, model = router_identity(item,mac)
        protected = mac == router_mac or (own_ip is not None and own_ip in ips) or bit(item.get('isap')) is True
        d = Device(mac,name,ips,bit(item.get('online')),wan,protected,source,model)
        if mac in rows:
            previous = rows[mac]
            d = Device(mac, d.name, tuple(dict.fromkeys(previous.ips+d.ips)), True if True in (previous.online,d.online) else d.online, d.wan if d.wan == previous.wan else None, previous.protected or d.protected, d.name_source, d.model)
        rows[mac] = d
    return sorted(rows.values(), key=lambda d: (d.wan is not False, d.online is not True, d.name.casefold(),d.mac))

class Router:
    def __init__(self, host, password, auth_mode="auto", allow_local_cert=False):
        self.host = local_address(host)
        self.base = 'http://' + self.host + '/cgi-bin/luci'
        self.auth_mode = auth_mode
        self.allow_local_cert = allow_local_cert
        self.diagnostics = []
        self.discovery = True
        self.password = password
        self.token = None
        context = ssl._create_unverified_context() if allow_local_cert else ssl.create_default_context()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.own_ip = None
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
                s.connect((self.host, 80)); self.own_ip = s.getsockname()[0]
        except OSError: pass

    def request(self, path, params=None, post=False, as_json=True):
        origin = self.base.split('/cgi-bin/luci')[0]
        url = origin + path[1:] if path.startswith('//') else self.base + path
        encoded = urllib.parse.urlencode(params or {}).encode('ascii')
        if not post and encoded: url += '?' + encoded.decode('ascii')
        for redirect in range(5):
            headers = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36','Accept':'application/json, text/html, */*', 'Referer':self.base+'/web', 'X-Requested-With':'XMLHttpRequest'}
            if post: headers['Origin'] = origin; headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'
            req = urllib.request.Request(url, data=encoded if post else None, headers=headers, method='POST' if post else 'GET')
            try:
                with self.opener.open(req, timeout=5) as r:
                    raw = r.read(4*1024*1024+1)
                    if len(raw)>4*1024*1024: raise RouterError('Слишком большой ответ роутера.')
                    raw = raw.decode('utf-8',errors='replace')
                break
            except urllib.error.HTTPError as e:
                if e.code in (301,302,303,307,308) and not post and self.discovery and path in ('/web','//'):
                    loc=urllib.parse.urlsplit(urllib.parse.urljoin(url,e.headers.get('Location','')))
                    if loc.scheme in ('http','https') and loc.hostname in (self.host,'miwifi.com','www.miwifi.com') and not loc.username and not loc.password and loc.port in (None,80 if loc.scheme=='http' else 443) and not (url.startswith('https:') and loc.scheme=='http'):
                        origin=loc.scheme+'://'+self.host
                        self.base=origin+'/cgi-bin/luci'
                        url=origin+(loc.path or '/')+('?' + loc.query if loc.query else '')
                        continue
                    raise RouterError('Перенаправление на другой адрес или небезопасный протокол. Проверьте IP роутера.') from None
                raise RouterError(f'{path.split("/")[-1]}: HTTP {e.code}.') from None
            except urllib.error.URLError as e:
                if isinstance(e.reason, ssl.SSLCertVerificationError):
                    raise RouterError('HTTPS: сертификат не проверен. Если это ваш роутер, разрешите локальный сертификат в окне входа.') from None
                raise RouterError(f'{path.split("/")[-1]}: нет ответа ({type(e.reason).__name__}).') from None
            except (TimeoutError,OSError) as e:
                raise RouterError(f'{path.split("/")[-1]}: нет ответа ({type(e).__name__}).') from None
        else: raise RouterError('Слишком много перенаправлений.')
        if not as_json: return raw
        try: result = json.loads(raw)
        except ValueError: raise RouterError('Роутер вернул HTML или неизвестный ответ вместо JSON. Возможно, сессия истекла.') from None
        if not isinstance(result,dict): raise RouterError('Неизвестный формат ответа роутера.')
        return result

    @staticmethod
    def check(data):
        if str(data.get('code')) != '0':
            code = re.sub(r'[^0-9-]', '', str(data.get('code','')))[:12] or '?'
            raise RouterError(f'Роутер отклонил операцию (код {code}).')
        return data

    def probe(self):
        # Read-only diagnostics. No password or token is transmitted.
        self.discovery = True
        report = []
        for scheme in ('http','https'):
            self.base = scheme+'://'+self.host+'/cgi-bin/luci'
            for path in ('//','/web','/api/xqsystem/init_info','//api/xqsystem/init_info'):
                try:
                    body = self.request(path, as_json=False)
                    low = body.lower()
                    if 'openwrt' in low or 'luci-static' in low and ('luci_username' in low or 'luci_password' in low):
                        report.append(f'{scheme.upper()} {path}: обнаружен OpenWrt / LuCI')
                    elif extract_login(body)[0]: report.append(f'{scheme.upper()} {path}: найден ключ MiWiFi')
                    else:
                        try:
                            data = json.loads(body)
                            code = data.get('code') if isinstance(data,dict) else None
                            report.append(f'{scheme.upper()} {path}: JSON, код {code}' if isinstance(code,int) else f'{scheme.upper()} {path}: JSON')
                        except ValueError: report.append(f'{scheme.upper()} {path}: HTML, ключ MiWiFi не найден')
                except RouterError as e: report.append(f'{scheme.upper()} {path}: {e}')
            if any('найден ключ MiWiFi' in x for x in report): break
        return '\n'.join(report)

    def login(self):
        if not self.password: raise RouterError('Введите пароль администратора роутера.')
        self.token = None
        self.discovery = True
        self.diagnostics = []
        if hasattr(self,'base'):
            schemes = ['https'] if self.base.startswith('https:') else ['http','https']
        else: schemes = ['http']
        key = device = mode = None
        for scheme in schemes:
            if hasattr(self,'base'): self.base = scheme+'://'+self.host+'/cgi-bin/luci'
            for path in (('/web','//') if hasattr(self,'base') else ('/web',)):
                try:
                    html = self.request(path, as_json=False)
                    low = html.lower()
                    if 'openwrt' in low or ('luci-static' in low and ('luci_username' in low or 'luci_password' in low)):
                        raise RouterError('Обнаружен OpenWrt / LuCI. Эта версия управляет только штатной MiWiFi.')
                    key, device, mode = extract_login(html)
                    if key and device: break
                    self.diagnostics.append(scheme+' '+path+': ключ или deviceId не найден')
                except RouterError as e:
                    self.diagnostics.append(scheme+' '+path+': '+str(e))
                    if 'сертификат не проверен' in str(e) or 'OpenWrt / LuCI' in str(e): raise
            if key and device: break
        self.discovery = False
        if not key or not device: raise RouterError('Страница входа несовместима. Используйте «Диагностика» в окне входа. '+'; '.join(self.diagnostics))
        info_mode = None
        for path in ('/api/xqsystem/init_info','//api/xqsystem/init_info'):
            try:
                info = self.check(self.request(path))
                if bit(info.get('inited')) is False: raise RouterError('Сначала настройте роутер в браузере.')
                if bit(info.get('newEncryptMode')) is not None:
                    info_mode = int(bit(info['newEncryptMode'])); break
            except RouterError as e:
                if 'Сначала настройте' in str(e): raise
        selected = getattr(self,'auth_mode','auto')
        mode = (1 if selected=='SHA256' else 0) if selected in ('SHA1','SHA256') else (info_mode if info_mode is not None else (mode or 0))
        if not device:
            raise RouterError('Не найден идентификатор deviceId на странице входа. Нужна диагностика прошивки.')
        nonce = f'0_{device}_{int(time.time())}_{1000+secrets.randbelow(9000)}'
        result = self.request('/api/xqsystem/login', {'username':'admin','password':password_hash(self.password,key,nonce,mode),'logtype':2,'nonce':nonce}, post=True)
        try: self.check(result)
        except RouterError as e:
            raise RouterError(f'Вход SHA{256 if mode else 1}: {e} Проверьте пароль администратора. Если он верный, выберите другой SHA в окне входа.') from None
        token = result.get('token','')
        if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}',token):
            raise RouterError('Роутер не выдал корректный токен.')
        self.token = token

    def api(self, endpoint, params=None):
        if not self.token: raise RouterError('Сначала подключитесь к роутеру.')
        return self.check(self.request('/;stok='+self.token+'/api/'+endpoint,params))

    def devices(self):
        # Re-evaluate the local interface after DHCP changes (real transport only).
        if hasattr(self, 'base'):
            self.own_ip = None
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.connect((self.host, 80)); self.own_ip = s.getsockname()[0]
            except OSError: pass
        return parse_devices(self.api('misystem/devicelist'),self.own_ip)

    def set_wan(self, mac, enable):
        if not MAC_RE.fullmatch(mac): raise RouterError('Некорректный MAC-адрес.')
        devices = {d.mac:d for d in self.devices()}
        d = devices.get(mac)
        if d is None: raise RouterError('Устройство отсутствует в актуальном списке.')
        if not enable and (d.protected or self.own_ip is None or not any(self.own_ip in item.ips for item in devices.values())):
            raise RouterError('Блокировка отменена: защищённое устройство или не удалось определить управляющий компьютер.')
        if d.wan is enable: return list(devices.values()), 'Состояние уже установлено.'
        self.api('xqsystem/set_mac_filter', {'mac':mac,'wan':int(enable)})
        for attempt in range(3):
            if attempt: time.sleep(0.7)
            try: rows = self.devices()
            except RouterError: break
            if any(row.mac == mac and row.wan is enable for row in rows):
                return rows, 'Изменение подтверждено роутером.'
        raise RouterError('Команда принята, но новое состояние не подтверждено. Обновите список перед повторной попыткой.')

