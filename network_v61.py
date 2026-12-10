"""Readable network data and conservative MiWiFi settings validation."""
import ipaddress, re, time, socket, subprocess, os, csv
from datetime import datetime
import control_api as api
from router import RouterError
import telemetry as tm

ENDPOINTS=[('WAN','xqnetwork/wan_info'),('LAN','xqnetwork/lan_info'),('DHCP','xqnetwork/lan_dhcp')]
LABELS={'ip':'IP-адрес','mask':'Маска подсети','netmask':'Маска подсети','mac':'MAC-адрес','proto':'Тип подключения','wantype':'Интерфейс WAN','gateway':'Шлюз','dns':'DNS-серверы','dns1':'Первичный DNS','dns2':'Вторичный DNS','peerdns':'DNS провайдера','mtu':'MTU','start':'Начало пула','end':'Конец пула','ignore':'DHCP отключён','leasetime':'Срок аренды','linklist':'Состояние портов','status':'Состояние','name':'Имя','ssid':'Имя сети','encryption':'Защита','channel':'Канал','bandwidth':'Ширина канала','ifname':'Интерфейс','ipaddr':'IP-адрес','uptime':'Время работы','on':'Включено','hidden':'Скрытый SSID','speed':'Скорость порта','duplex':'Дуплекс','disabled':'Отключён','info':'Сведения','ipv6':'IPv6','ipv4':'IPv4','up':'Активен','link':'Линк','port':'Порт','type':'Тип','mode':'Режим'}

def rows(data):
    result=[]
    def walk(section,obj,path=''):
        if isinstance(obj,dict):
            for k,v in obj.items():
                if k=='code':continue
                label=LABELS.get(str(k).lower(),tm.LABELS.get(str(k).lower(),str(k)))
                walk(section,v,path+' / '+label if path else label)
        elif isinstance(obj,list):
            if all(not isinstance(v,(dict,list)) for v in obj):result.append((section,path or 'Сведения',', '.join(map(str,obj)) or '—'))
            else:
                for i,v in enumerate(obj,1):walk(section,v,(path+' / ' if path else '')+str(i))
        else:
            value='—' if obj is None or obj=='' else str(obj)
            if path.endswith(('Включено','Скрытый SSID','DHCP отключён','Отключён','Активен','DNS провайдера')):value={'1':'Да','0':'Нет','True':'Да','False':'Нет'}.get(value,value)
            if path.endswith('Тип подключения'):value={'dhcp':'Динамический IP (DHCP)','static':'Статический IP','pppoe':'PPPoE'}.get(value,value)
            result.append((section,path or 'Состояние',value))
    for section,obj in api.clean(data).items():walk(section,obj)
    return result

def info(data):
    if not isinstance(data,dict):return {}
    x=data.get('info',data)
    if isinstance(x,list):
        if len(x)==1 and isinstance(x[0],dict):return x[0]
        return {}
    return x if isinstance(x,dict) else {}

def ipv4(s,private=False):
    try:a=ipaddress.IPv4Address(str(s).strip())
    except ValueError:raise RouterError('Введите корректный IPv4-адрес.')
    if a.is_unspecified or a.is_loopback or a.is_multicast or a.is_reserved or a.is_link_local:raise RouterError('Недопустимый IPv4-адрес.')
    if private and not any(a in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):raise RouterError('LAN должен использовать частный IPv4-адрес.')
    return str(a)

def lan_address(data):
    i=info(data);raw=i.get('ip') or i.get('ipaddr')
    if isinstance(raw,list) and len(raw)==1 and isinstance(raw[0],dict):return raw[0].get('ip',''),raw[0].get('mask','')
    return (raw if isinstance(raw,str) else ''),i.get('mask') or i.get('netmask') or ''

def set_lan(r,address,expected):
    address=ipv4(address,True);net=ipaddress.IPv4Network(address+'/24',strict=False)
    if ipaddress.IPv4Address(address) in (net.network_address,net.broadcast_address):raise RouterError('Адрес сети или broadcast нельзя использовать.')
    current,mask=lan_address(r.api('xqnetwork/lan_info'))
    if current!=expected or mask!='255.255.255.0':raise RouterError('LAN изменился или маска не /24. Используйте веб-панель.')
    wan=info(r.api('xqnetwork/wan_info'));wi,wm=lan_address(wan)
    if wi and wm:
        try:overlap=net.overlaps(ipaddress.IPv4Network(wi+'/'+wm,strict=False))
        except ValueError:raise RouterError('Не удалось проверить подсеть WAN.')
        if overlap:raise RouterError('LAN пересекается с WAN.')
    else:raise RouterError('Не удалось подтвердить подсеть WAN. Используйте веб-панель.')
    return api.post(r,'xqnetwork/set_lan_ip',{'ip':address})

def set_dhcp(r,start,end,lease,enabled,expected):
    current=info(r.api('xqnetwork/lan_dhcp'))
    if not current or current!=expected or not {'start','end','leasetime','ignore'}<=current.keys():raise RouterError('DHCP изменился или формат не поддерживается.')
    ip,mask=lan_address(r.api('xqnetwork/lan_info'))
    if mask!='255.255.255.0' or not ip:raise RouterError('Поддерживается только подтверждённая сеть /24.')
    try:start,end=int(start),int(end);last=int(ip.split('.')[-1])
    except (ValueError,TypeError):raise RouterError('Введите последние октеты IP.')
    m=re.fullmatch(r'(\d+)([hm])',lease)
    if not 2<=start<=end<=254 or start<=last<=end or not m or not (1<=int(m[1])<=48 if m[2]=='h' else 2<=int(m[1])<=2880):raise RouterError('Проверьте диапазон DHCP и срок аренды (1–48h или 2–2880m).')
    return api.post(r,'xqnetwork/set_lan_dhcp',{'start':start,'end':end,'leasetime':lease,'ignore':0 if enabled else 1})

def set_dns(r,first,second,automatic,expected):
    current=info(r.api('xqnetwork/wan_info'))
    if any(current.get(k)!=expected.get(k) for k in ('proto','mtu','dns','dns1','dns2','peerdns')) or current.get('proto')!='dhcp' or not str(current.get('mtu','')).isdigit():raise RouterError('Безопасная запись DNS доступна только при подтверждённом WAN DHCP и MTU. Для PPPoE/static — веб-панель.')
    if not automatic:
        first=ipv4(first);second=ipv4(second) if second.strip() else ''
    else:first=second=''
    return api.post(r,'xqnetwork/set_wan',{'wanType':'dhcp','client':'web','dns1':first,'dns2':second,'peerDns':'1' if automatic else '0','mtu':int(current['mtu'])})

def security(data,devices,meta):
    from network_v6 import duplicate_ips
    out=[]
    for x in data.get('Wi-Fi',{}).get('info',[]) if isinstance(data.get('Wi-Fi'),dict) else []:
        if not isinstance(x,dict):continue
        enc=x.get('encryption');level='Норма' if enc in ('psk2','sae','sae-mixed') else 'Внимание' if enc in ('none','psk','psk-mixed') else 'Нет данных'
        out.append(('Защита '+str(x.get('ssid','Wi-Fi')),level,str(enc or '—')))
    if not out:out.append(('Защита Wi-Fi','Нет данных','API не подтвердил параметры'))
    conflicts=duplicate_ips(devices);out.append(('Конфликты IP','Внимание' if conflicts else 'Норма' if devices else 'Нет данных',str(conflicts) if conflicts else 'В активном списке не обнаружены' if devices else 'Список отсутствует'))
    unknown=[d for d in devices if d.online is True and not meta(d.mac).get('name') and not meta(d.mac).get('owner')]
    out.append(('Активные без ручной маркировки','Внимание' if unknown else 'Норма' if devices else 'Нет данных',str(len(unknown))+' (не означает посторонние устройства)' if devices else 'Список отсутствует'))
    for label in ('Удалённый доступ','MAC-фильтр','Переадресация портов'):
        raw=data.get(label);out.append((label,'Требует проверки' if isinstance(raw,dict) else 'Нет данных','Получено: см. подробности' if isinstance(raw,dict) else 'API не подтвердил поддержку'))
    return out

def log_rows(history):
    result=[]
    for i,line in enumerate(history):
        line=str(line)
        try:dt=datetime.strptime(line[:19],'%d.%m.%Y %H:%M:%S');stamp=dt.timestamp();msg=line[19:].strip()
        except ValueError:stamp=0;msg=line
        low=msg.casefold();kind='Ошибка' if any(w in low for w in ('ошиб','сбой','не удалось','недоступ')) else 'Доступ' if any(w in low for w in ('блок','интернет','таймер','доступ')) else 'Сеть' if any(w in low for w in ('wi-fi','mesh','роутер','dns','dhcp','lan')) else 'Событие'
        result.append((i,stamp,kind,msg))
    return result
