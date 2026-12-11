"""Find local IPv4 default gateways; never send credentials during discovery."""
import os, json, subprocess
from router import local_address, RouterError

def valid_hosts(values):
    result=[]
    for v in values:
        try:h=local_address(str(v))
        except RouterError:continue
        if h not in result:result.append(h)
    return result

def gateways():
    try:
        if os.name=='nt':
            script="Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -PolicyStore ActiveStore | Sort-Object @{Expression={$_.RouteMetric + (Get-NetIPInterface -AddressFamily IPv4 -InterfaceIndex $_.InterfaceIndex -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty InterfaceMetric)}} | Select-Object -ExpandProperty NextHop | ConvertTo-Json -Compress"
            raw=subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],timeout=8,creationflags=0x08000000)
            data=json.loads(raw);return valid_hosts(data if isinstance(data,list) else [data])
        raw=subprocess.check_output(['ip','-j','-4','route','show','default'],timeout=3)
        return valid_hosts([x.get('gateway','') for x in sorted(json.loads(raw),key=lambda r:r.get('metric',0))])
    except (OSError,ValueError,subprocess.SubprocessError):return []

PROFILE_KEYS=('availability_targets','traffic_limits','event_rules','guard_quarantine','devices','groups','rules','timers','owned','skip','auth_mode','allow_local_cert','remember','history')
def switch_profile(cfg,host,defaults):
    import copy
    old=cfg['host']
    if old==host:return
    if cfg.get('owned') or cfg.get('timers'):raise ValueError('Завершите активные таймеры старого роутера.')
    profiles=cfg.setdefault('profiles',{})
    profiles[old]={k:copy.deepcopy(cfg[k]) for k in PROFILE_KEYS}
    stored=profiles.get(host,{})
    for k in PROFILE_KEYS:cfg[k]=copy.deepcopy(stored.get(k,defaults[k]))
    cfg['host']=host
