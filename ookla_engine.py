"""Optional, separately installed official Ookla Speedtest CLI.
No bundled binary, silent EULA acceptance, or automatic installation.
"""
import json
import math
import subprocess
from pathlib import Path

def parse_result(data):
    if not isinstance(data, dict) or data.get('type') != 'result':
        raise ValueError('Некорректный ответ Speedtest')
    def metric(value, multiplier=1):
        n = float(value) * multiplier
        if not math.isfinite(n) or n < 0:
            raise ValueError('Некорректное значение Speedtest')
        return round(n, 2)
    # Official machine-readable output: bandwidth is bytes per second.
    down = metric(data['download']['bandwidth'], 8 / 1e6)
    up = metric(data['upload']['bandwidth'], 8 / 1e6)
    ping = metric(data['ping']['latency'])
    if down <= 0 or up <= 0:
        raise ValueError('Неполный замер Speedtest')
    server = data.get('server', {})
    label = ', '.join(str(server.get(k) or '').strip() for k in ('name','location','country') if server.get(k))
    label = ' '.join(label.split())[:160]
    return down, up, ping, 'Ookla Speedtest • ' + (label or 'сервер не указан')

def run_ookla(executable):
    if not executable:
        raise ValueError('Укажите официальный speedtest.exe в разделе Скорость')
    path = Path(executable).expanduser().resolve()
    if path.name.lower() not in ('speedtest.exe','speedtest') or not path.is_file():
        raise ValueError('Официальный speedtest.exe не найден')
    options = dict(stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8',
                   errors='replace', shell=False,
                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    version = subprocess.run([str(path),'--version'], timeout=15, **options)
    if version.returncode or 'ookla' not in version.stdout.lower():
        raise ValueError('Выбран не официальный Ookla Speedtest CLI')
    # Let the official client choose its own nearby server.
    # License/privacy prompts must be accepted by the user outside this app.
    result = subprocess.run([str(path),'--format=json','--progress=no'],
                            timeout=180, **options)
    if result.returncode:
        raise ValueError('Speedtest не выполнен. Проверьте CLI и принятие условий в консоли')
    try:
        return parse_result(json.loads(result.stdout))
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError('Speedtest: не удалось разобрать результат') from exc
