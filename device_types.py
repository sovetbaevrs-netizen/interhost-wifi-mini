"""Device types for explicit, previewed bulk internet changes."""
import re
from network_v6 import kind

AUTO = 'Автоматически'
UNKNOWN = 'Не определён'
INFRA = 'Роутер / Mesh'
TYPES = ('Телефон', 'Планшет', 'Компьютер', 'Телевизор', 'Камера',
         'Принтер', 'Игровая приставка', 'Умный дом', INFRA, 'Другое', UNKNOWN)
FILTER_ALL = 'Все типы'

def infrastructure(device, nodes=()):
    mac = device.mac.upper().replace('-', ':')
    if any(mac == str(n.get('mac','')).upper().replace('-',':')
           or n.get('ip') in device.ips for n in nodes):
        return True
    raw = (device.name + ' ' + (device.model or '')).casefold()
    return bool(re.search(r'router|mesh|ax3000|роутер|репитер|repeater|access.point|точка доступа', raw))

def classify(device, meta, name=None, nodes=()):
    """Return type and source; do not turn an inferred label into a certainty."""
    if infrastructure(device, nodes):
        return INFRA, 'API / предположение'
    explicit = meta.get('device_type')
    if explicit in TYPES:
        return explicit, 'Вручную'
    label = name or device.name
    raw = (label+' '+device.name+' '+(device.model or '')).casefold()
    if re.search(r'playstation|xbox|nintendo|ps[45]\b|игровая приставка',raw):
        return 'Игровая приставка', 'Предположение'
    if re.search(r'smart plug|smart bulb|zigbee|shelly|aqara|sonoff|умная розетка|умная лампа',raw):
        return 'Умный дом', 'Предположение'
    inferred = kind(label+' '+device.name,device.model or '').replace(' (предп.)','')
    if inferred == 'Роутер':
        return INFRA, 'Предположение'
    return (inferred if inferred in TYPES else UNKNOWN,
            'Предположение' if inferred != UNKNOWN else 'Нет данных')

def in_group(meta, group):
    return group == 'Все' or (group == 'Избранные' and bool(meta.get('fav'))) or meta.get('group','Без группы') == group

def targets(rows, selected_type, group, enable, metadata, name, safe, protected, nodes=()):
    """Only known states, non-infrastructure and selected category; dedupe MACs."""
    if selected_type not in TYPES or selected_type in (INFRA, UNKNOWN):
        return []
    result = {}
    for d in rows:
        meta = metadata(d.mac)
        if not in_group(meta, group) or classify(d,meta,name(d),nodes)[0] != selected_type:
            continue
        if infrastructure(d,nodes) or protected(d) or (not enable and not safe(d)):
            continue
        if d.wan is not (not enable):
            continue
        result[d.mac] = d
    return list(result.values())
