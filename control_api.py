"""MiWiFi control operations. Fail closed on unknown firmware response shapes."""
from router import RouterError, MAC_RE, local_address


def post(r, endpoint, params):
    if not r.token: raise RouterError('Сначала выполните вход.')
    return r.check(r.request('/;stok='+r.token+'/api/'+endpoint, params, post=True))


def wifi_info(r):
    data=r.api('xqnetwork/wifi_detail_all')
    if not isinstance(data.get('info'),list): raise RouterError('Неизвестный формат Wi-Fi.')
    return data


def radio_index(row):
    # Both documented identifiers must agree when present.
    a={'wl1':1,'wl0':2}.get(row.get('ifname'))
    b={'wifi0.network1':1,'wifi1.network1':2}.get(row.get('device'))
    if row.get('device') and not b: return None
    if a and b and a!=b: return None
    return a or b


def radio_params(row,ssid,password,on,hidden):
    try: limit=min(31,int(row.get('ssid_len_limit',31)))
    except (TypeError,ValueError): raise RouterError('Неизвестное ограничение SSID.')
    if not ssid or len(ssid.encode('utf8'))>limit or any(ord(c)<32 or ord(c)==127 for c in ssid): raise RouterError(f'SSID: от 1 до {limit} байт, без управляющих символов.')
    enc=str(row.get('encryption',''))
    if enc not in ('psk2','psk-mixed','psk','sae','sae-mixed','none'): raise RouterError('Неизвестный режим шифрования; используйте веб-панель.')
    if enc=='none':
        if password: raise RouterError('Смена типа шифрования доступна в веб-панели.')
    else:
        if not 8<=len(password.encode('utf8'))<=63 or password.strip('*')=='' or any(ord(c)<32 for c in password): raise RouterError('Введите действительный пароль Wi-Fi (8–63 байта), не маску.')
    if str(row.get('status')) not in ('0','1') or str(row.get('hidden')) not in ('0','1'): raise RouterError('Неизвестный статус Wi-Fi.')
    params={'ssid':ssid,'pwd':password,'encryption':enc,'on':int(on),'hidden':int(hidden)}
    for k in ('channel','bandwidth','txpwr'):
        v=str(row.get(k,''))
        if (k=='txpwr' and v not in ('min','mid','max')) or (k!='txpwr' and (not v.isdigit() or len(v)>3)): raise RouterError('Неизвестные настройки радио; используйте веб-панель.')
        params[k]=v
    return params


def configure_wifi(r,selected,ssid,password,on,hidden,expected=None):
    data=wifi_info(r); rows={radio_index(x):x for x in data['info'] if isinstance(x,dict) and radio_index(x)}
    if str(data.get('bsd')) not in ('0','1'): raise RouterError('Неизвестен режим объединения диапазонов.')
    if selected not in rows: raise RouterError('Радиомодуль не найден.')
    if expected is not None and rows[selected].get('ssid')!=expected: raise RouterError('SSID изменился; обновите данные.')
    if any(str(x.get('mode','Master')).lower()!='master' for x in rows.values()): raise RouterError('Настраивайте Wi-Fi на главном узле Mesh.')
    if str(data['bsd'])=='1':
        if set(rows)!={1,2}: raise RouterError('Нужны сведения об обоих диапазонах.')
        if not on: raise RouterError('Отключение объединённой сети через приложение запрещено; используйте веб-панель по кабелю.')
        params={'bsd':1}
        for idx,row in rows.items():
            for k,v in radio_params(row,ssid,password,on,hidden).items(): params[k+str(idx)]=v
        return post(r,'xqnetwork/set_all_wifi',params)
    if not on and not any(i!=selected and str(x.get('status'))=='1' for i,x in rows.items()): raise RouterError('Нельзя отключить последний активный диапазон.')
    params=radio_params(rows[selected],ssid,password,on,hidden);params['wifiIndex']=selected
    return post(r,'xqnetwork/set_wifi',params)


def topology(r):
    try: return r.api('misystem/topo_graph')
    except RouterError: return r.api('xqnetwork/topo_graph')


def mesh_nodes(data):
    root=data.get('graph')
    if not isinstance(root,(dict,list)): raise RouterError('Неизвестный формат топологии Mesh.')
    found={}
    def walk(node,level=0):
        if level>15:return
        if isinstance(node,list):
            for x in node:walk(x,level+1)
        elif isinstance(node,dict):
            ip=node.get('ip') or node.get('lanip');mac=str(node.get('mac','')).upper().replace('-',':')
            # Do not treat ordinary client objects as mesh nodes.
            if isinstance(ip,str) and (node.get('hardware') or node.get('mode') is not None or node.get('locale') is not None or node.get('onlines') is not None):
                try:ip=local_address(ip)
                except RouterError:ip=None
                if ip:found[ip]={'ip':ip,'mac':mac,'name':str(node.get('name') or node.get('locale') or node.get('ssid') or ip),'model':str(node.get('hardware','—')),'clients':str(node.get('onlines','—')),'link':str(node.get('linktype',node.get('linkType',node.get('signal','—'))))}
            for k in ('children','child','nodes','list','leafs','leaf','sub','mesh','mesh_nodes','routers'):
                if k in node:walk(node[k],level+1)
    walk(root);return list(found.values())


def scan_nodes(r):
    data=r.api('xqnetwork/scan_mesh_node');out=[]
    if not isinstance(data.get('list'),list): raise RouterError('Неизвестный ответ сканирования.')
    for x in data['list']:
        if not isinstance(x,dict):continue
        mac=str(x.get('mac','')).upper().replace('-',':')
        if MAC_RE.fullmatch(mac):out.append({'mac':mac,'name':str(x.get('name') or x.get('ssid') or x.get('hardware') or mac)})
    return out


def add_node(r,mac,location):
    if not MAC_RE.fullmatch(mac) or not location.strip() or len(location.encode('utf8'))>64: raise RouterError('Укажите MAC и место (до 64 байт).')
    if mac not in {x['mac'] for x in scan_nodes(r)}:raise RouterError('Узел не найден повторным сканированием.')
    return post(r,'xqnetwork/add_mesh_node',{'mac':mac,'local':location})


def node_status(r,mac):
    if not MAC_RE.fullmatch(mac):raise RouterError('Некорректный MAC.')
    return r.api('xqnetwork/get_addnode_status',{'mac':mac})


def clean(data):
    # Never display or export secrets from raw router responses.
    if isinstance(data,dict):return {k:clean(v) for k,v in data.items() if not any(s in str(k).lower() for s in ('password','passwd','pwd','token','stok','secret','psk','key','credential','username','account','cookie'))}
    if isinstance(data,list):return [clean(x) for x in data]
    return data
