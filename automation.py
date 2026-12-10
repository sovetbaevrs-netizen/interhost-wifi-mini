"""Pure scheduling rules. All timestamps are local wall time for schedules, epoch for timers."""
from datetime import datetime, timedelta
from device_types import infrastructure


def minute(s):
    if not isinstance(s, str) or len(s)!=5 or s[2]!=':': raise ValueError('Формат времени: ЧЧ:ММ')
    h,m=map(int,s.split(':'))
    if not 0<=h<24 or not 0<=m<60: raise ValueError('Некорректное время')
    return h*60+m


def active(rule, now):
    if not rule.get('enabled',True): return False
    a,b=minute(rule['start']),minute(rule['end']); t=now.hour*60+now.minute
    if a==b: return False
    day=now.weekday()
    if a<b: inside=a<=t<b
    else:
        inside=t>=a or t<b
        if t<b: day=(day-1)%7
    return inside and day in rule.get('days',list(range(7)))


def target(meta, rules, now):
    return bool(meta.get('guard_block')) or any(r['group']==meta.get('group','Без группы') and active(r,now) for r in rules)


def plan(rows, cfg, now):
    """Return at most one safe change. Only confirmed app-owned blocks may auto-release."""
    ts=now.timestamp(); devices=cfg['devices']; timers=cfg['timers']; owned=cfg['owned']; skip=cfg['skip']; rules=cfg['rules']
    by_mac={r.mac:r for r in rows}
    for mac in list(timers):
        if timers[mac]<=ts: del timers[mac]
    for mac in list(skip):
        if not target(devices.get(mac,{}),rules,now): del skip[mac]
    for mac in sorted(set(by_mac)|set(owned)):
        d=by_mac.get(mac); m=devices.get(mac,{})
        if d is None or d.wan is None: continue
        protected=d.protected or m.get('protected',False) or infrastructure(d) or m.get('device_type')=='Роутер / Mesh'
        want=not protected and (mac in timers or (mac not in skip and target(m,rules,now)))
        if mac in owned:
            if d.wan is True:
                # Someone manually allowed it outside this app. Respect that choice.
                owned.pop(mac,None); timers.pop(mac,None)
                if target(m,rules,now): skip[mac]=True
                continue
            if not want: return mac,True
        elif want and d.wan is True: return mac,False
    return None


def manual_confirm(cfg, mac, now):
    cfg['owned'].pop(mac,None); cfg['timers'].pop(mac,None)
    if target(cfg['devices'].get(mac,{}),cfg['rules'],now): cfg['skip'][mac]=True
