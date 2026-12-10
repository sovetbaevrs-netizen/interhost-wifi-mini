"""Device names: explicit router metadata, local PTR and Windows NetBIOS only."""
import ipaddress, re, subprocess, os

GENERIC={'unknown','unnamed','device','other','null','none','n/a','undefined','--','-','未知设备','未知','неизвестно','android','iphone','ipad','phone','pc','localhost','windows','smartphone'}

def clean(value):
    if not isinstance(value,str): return ''
    value=' '.join(value.split())[:100]
    if not value or value.casefold() in {'null','none','undefined','n/a','--','-'}: return ''
    return value

def quality(value):
    s=clean(value)
    if not s or s.startswith('Устройство · '): return 0
    if re.fullmatch(r'(?:[0-9a-fA-F]{2}[:-]?){5}[0-9a-fA-F]{2}',s): return 0
    try: ipaddress.ip_address(s); return 0
    except ValueError: pass
    if s.casefold() in GENERIC or re.fullmatch(r'(?i)(?:android|unknown|device)[-_ ]?[0-9a-f]{6,}',s): return 1
    return 3

def router_identity(item,mac):
    fields=[]
    for key in ('nickname','nickName','devname','name','hostname','hostName','oname','origin_name','deviceName','model','modelName','brand','manufacturer','vendor'):
        v=clean(item.get(key))
        if v and v not in fields: fields.append(v)
    brand=next((clean(item.get(k)) for k in ('brand','manufacturer','vendor') if quality(item.get(k))>1),'')
    model=next((clean(item.get(k)) for k in ('model','modelName') if quality(item.get(k))>1),'')
    product=model if brand and model.lower().startswith(brand.lower()) else ' '.join(x for x in (brand,model) if x)
    named=next((v for v in fields if quality(v)>1 and v not in (brand,model)), '')
    if named: return named,'Роутер',product
    if product: return product,'Модель / производитель (роутер)',product
    weak=next((v for v in fields if quality(v)==1),'')
    return weak or 'Устройство · '+mac[-8:],'Общее имя' if weak else 'Не определено',''

def local_ipv4(value):
    try:
        a=ipaddress.IPv4Address(value)
        return any(a in ipaddress.IPv4Network(n) for n in ('192.168.0.0/16','10.0.0.0/8','172.16.0.0/12','169.254.0.0/16'))
    except ValueError: return False

def resolve_name(ip,router):
    if not local_ipv4(ip) or not local_ipv4(router): return '', ''
    try:
        import dns.resolver, dns.reversename
        resolver=dns.resolver.Resolver(configure=False);resolver.nameservers=[router];resolver.timeout=.65;resolver.lifetime=1.3
        answer=resolver.resolve(dns.reversename.from_address(ip),'PTR',search=False)
        for record in answer:
            name=clean(str(record.target).rstrip('.'))
            if quality(name)>1: return name,'DNS роутера'
    except Exception: pass
    # Legacy unicast mDNS PTR: some Apple/Android clients answer locally.
    try:
        import dns.message, dns.query, dns.reversename, dns.rdatatype
        reverse=dns.reversename.from_address(ip)
        query=dns.message.make_query(reverse,'PTR');query.flags=0
        response=dns.query.udp(query,ip,port=5353,timeout=.75)
        for rrset in response.answer:
            if rrset.name!=reverse or rrset.rdtype!=dns.rdatatype.PTR:continue
            for record in rrset:
                name=clean(str(record.target).rstrip('.'))
                if quality(name)>1:return name,'mDNS устройства'
    except Exception:pass
    if os.name=='nt':
        try:
            result=subprocess.run(['nbtstat','-A',ip],capture_output=True,timeout=3,creationflags=subprocess.CREATE_NO_WINDOW)
            for line in result.stdout.decode('ascii',errors='ignore').splitlines():
                m=re.match(r'^\s*([^\s<>]+)\s+<00>\s+UNIQUE\b',line,re.I)
                if m and quality(m.group(1))>1: return m.group(1),'NetBIOS'
        except (OSError,subprocess.TimeoutExpired): pass
    return '', ''
