"""V6 UI-independent helpers. No router credentials are persisted or logged."""
import time, statistics, re, ipaddress, socket, os
from datetime import datetime
import telemetry as tm

def qr_payload(ssid,password,encryption,hidden=False):
    if not isinstance(ssid,str) or not ssid or len(ssid.encode('utf8'))>32 or any(ord(c)<32 for c in ssid):raise ValueError('Некорректное имя сети')
    kind={'psk':'WPA','psk2':'WPA','psk-mixed':'WPA','sae-mixed':'WPA','sae':'SAE','none':'nopass'}.get(encryption)
    if not kind:raise ValueError('Тип защиты не поддерживается QR')
    if kind!='nopass' and not valid_password(password):raise ValueError('Введите действительный пароль Wi-Fi')
    esc=lambda s:''.join('\\'+c if c in '\\;,":' else c for c in s)
    return 'WIFI:T:'+kind+';S:'+esc(ssid)+';'+('P:'+esc(password)+';' if kind!='nopass' else '')+('H:true;' if hidden else '')+';'

def valid_password(s):
    return isinstance(s,str) and 8<=len(s.encode('utf8'))<=63 and bool(s.strip('*•●xX')) and not any(ord(c)<32 for c in s)

def wifi_password(row):
    for k in ('pwd','password','passwd','psk'):
        if valid_password(row.get(k)):return row[k]
    return ''

def qr_image(payload,limit=170):
    import qrcode
    q=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=1,border=4);q.add_data(payload);q.make(fit=True)
    q.box_size=max(1,limit//(q.modules_count+8));return q.make_image(fill_color='black',back_color='white').convert('RGB')

def system_summary(data,host):
    def obj(x):return x if isinstance(x,dict) else {}
    status=obj(data.get('Система')); hw=obj(status.get('hardware')); cpu=obj(status.get('cpu')); mem=obj(status.get('mem')); wan=obj(data.get('WAN')); lan=obj(data.get('LAN')); dhcp=obj(data.get('DHCP'))
    def val(*values):
        for v in values:
            if isinstance(v,(str,int,float)) and v!='':return str(v)
        return '—'
    def ratio(v):
        n=tm.num(v);return n*100 if n is not None and n<=1 else None
    return {'model':val(hw.get('platform'),hw.get('model'),status.get('model')),'version':val(hw.get('version'),status.get('version')),'host':host,'uptime':tm.duration(status.get('upTime',status.get('uptime'))),'cpu':ratio(cpu.get('load')),'ram':ratio(mem.get('usage')),'temperature':val(status.get('temperature'),hw.get('temperature')),'cores':val(cpu.get('core'),cpu.get('cores')),'frequency':val(cpu.get('hz')),'memory':val(mem.get('total')),'wan':val(wan.get('ip'),obj(wan.get('info')).get('ip'),obj(status.get('wan')).get('ip')),'lan':val(lan.get('lanip'),lan.get('ip'),host),'mask':val(lan.get('netmask'),dhcp.get('netmask')),'gateway':val(wan.get('gateway'),obj(wan.get('info')).get('gateway')),'dns':val(wan.get('dns1'),obj(wan.get('info')).get('dns1')),'dhcp':val(dhcp.get('start'),dhcp.get('startip'))+' — '+val(dhcp.get('end'),dhcp.get('endip'))}

def report_rows(speed,watch,days=30,now=None):
    now=time.time() if now is None else now;cut=now-days*86400
    s=[r for r in speed if cut<=r[0]<=now];w=sorted((r for r in watch if cut<=r[0]<=now),key=lambda x:x[0]);d=[r[1] for r in s if r[1] is not None and not r[4]];u=[r[2] for r in s if r[2] is not None and not r[4]]
    fails=[r for r in w if r[2]==0];episodes=0;prev=None;seconds=0
    for r in w:
        if r[2]==0 and (prev is None or prev[2]!=0 or r[0]-prev[0]>150):episodes+=1
        if prev and prev[2]==0 and r[2]==0 and r[0]-prev[0]<=150:seconds+=r[0]-prev[0]
        prev=r
    fmt=lambda a,f:round(f(a),2) if a else None
    rows=[('Период, дней',days),('Замеры скорости',len(s)),('Неудачные замеры',sum(bool(x[4]) for x in s)),('Загрузка минимум, Мбит/с',fmt(d,min)),('Загрузка средняя, Мбит/с',fmt(d,statistics.mean)),('Загрузка максимум, Мбит/с',fmt(d,max)),('Отдача средняя, Мбит/с',fmt(u,statistics.mean)),('Проверки TCP',len(w)),('Успешные проверки, %',round(100*sum(r[2]==1 for r in w)/len(w),2) if w else None),('Эпизоды отсутствия TCP',episodes),('Подтверждённые интервалы без TCP, мин',round(seconds/60,1))]
    return rows,s,w

def wifi_scan_parse(text):
    """Windows netsh English/Russian, preserve unknown fields as absent."""
    rows=[];ssid='';current=None
    for line in text.splitlines():
        m=re.match(r'\s*SSID\s+\d+\s*:\s*(.*)',line,re.I)
        if m:ssid=m.group(1).strip();current=None;continue
        m=re.match(r'\s*BSSID\s+\d+\s*:\s*(.*)',line,re.I)
        if m:current={'ssid':ssid or '(скрыто)','bssid':m.group(1).strip(),'signal':None,'channel':None,'band':''};rows.append(current);continue
        if current and ':' in line:
            k,v=(x.strip() for x in line.split(':',1));k=k.lower()
            if k in ('signal','сигнал') and re.fullmatch(r'\d+\s*%',v):current['signal']=int(v.rstrip('% '))
            elif k in ('channel','канал') and v.isdigit():current['channel']=int(v)
            elif k in ('band','диапазон'):current['band']=v
    return rows

def wake(mac):
    from router import MAC_RE
    if not MAC_RE.fullmatch(mac):raise ValueError('Введите MAC вида AA:BB:CC:DD:EE:FF')
    data=bytes.fromhex(mac.replace(':',''));packet=b'\xff'*6+data*16
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1);s.sendto(packet,('255.255.255.255',9))

def recovery_allowed(values,elapsed,last_attempt,now,enabled=False,blocked=False):
    # Never restart for loss of gateway, a single DNS failure or an active write.
    return bool(enabled and not blocked and tuple(values)==(1,0,0) and elapsed>=300 and now-last_attempt>=86400)

def duplicate_ips(devices):
    known={}
    for d in devices:
        if d.online is not True:continue
        for ip in d.ips:known.setdefault(ip,set()).add(d.mac)
    return {ip:sorted(macs) for ip,macs in known.items() if len(macs)>1}

def kind(name,model=''):
    s=(name+' '+model).casefold()
    for title,keys in [('Камера',('camera','hikvision','dahua','камера','imou')),('Принтер',('printer','laserjet','epson','принтер')),('Телевизор',('smart tv','android tv','телевизор','bravia','chromecast')),('Планшет',('ipad','tablet','планшет','galaxy tab','lenovo tab')),('Телефон',('iphone','phone','redmi','poco','телефон','galaxy')),('Компьютер',('desktop','laptop','thinkpad','ноутбук','компьютер','macbook')),('Роутер',('router','mesh','ax3000','роутер'))]:
        if any(k in s for k in keys):return title+' (предп.)'
    return 'Не определён'
