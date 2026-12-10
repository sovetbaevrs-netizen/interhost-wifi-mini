"""Local read-only diagnostics and exports. No guessed firmware writes."""
import socket, time, subprocess, os, json, csv
from pathlib import Path
from router import local_address
import control_api as api

def diagnostics(host):
    host=local_address(host);out={}
    for port in (80,443):
        t=time.monotonic()
        try:
            with socket.create_connection((host,port),timeout=2):pass
            out[f'Роутер TCP {port}']=f'{(time.monotonic()-t)*1000:.1f} мс'
        except OSError:out[f'Роутер TCP {port}']='Нет ответа'
    t=time.monotonic()
    try:socket.getaddrinfo('cloudflare.com',443, socket.AF_INET);out['DNS']=f'{(time.monotonic()-t)*1000:.1f} мс'
    except OSError:out['DNS']='Ошибка разрешения имени'
    t=time.monotonic()
    try:
        with socket.create_connection(('1.1.1.1',443),timeout=4):pass
        out['Интернет TCP']=f'{(time.monotonic()-t)*1000:.1f} мс'
    except OSError:out['Интернет TCP']='Нет ответа'
    return out

def read_sections(r,sections):
    from router import RouterError
    out={}
    for name,ep in sections:
        try:out[name]=api.clean(r.api(ep))
        except RouterError:out[name]='API не подтвердил поддержку. Откройте веб-панель.'
    return out

def backup_config(cfg,path):
    # Local app settings only; no router secrets, no active automation tokens.
    keys=('devices','groups','rules','dark','auto','identify','notify','speed_auto')
    data={k:cfg[k] for k in keys if k in cfg};data['host']=cfg['host']
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

def export_devices(app,path):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,delimiter=';');w.writerow(['Имя','IP','MAC','Модель','Группа','Сеть','Интернет'])
        def safe(v):
            v=str(v);return "'"+v if v.lstrip().startswith(('=','+','-','@')) else v
        for d in app.rows:w.writerow([safe(v) for v in (app.name(d),d.ip_text,d.mac,d.model,app.meta(d.mac).get('group','Без группы'),d.online_text,d.wan_text)])
