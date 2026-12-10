"""Embedded independent speedtest.net Python client (not official Ookla CLI)."""
import math

def measure_speedtest():
    # Import the library directly; PyInstaller includes it in the same EXE.
    import speedtest
    try:
        client = speedtest.Speedtest(secure=True, timeout=12)
        client.get_servers()
        server = client.get_best_server()
        down = float(client.download()) / 1_000_000
        up = float(client.upload(pre_allocate=False)) / 1_000_000
        ping = float(client.results.ping)
    except Exception as exc:
        raise ConnectionError('Серверы Speedtest недоступны: ' + type(exc).__name__) from exc
    if not all(math.isfinite(v) for v in (down, up, ping)) or down <= 0 or up <= 0 or ping < 0:
        raise ValueError('Speedtest: неполный результат')
    label = ', '.join(str(server.get(k) or '').strip() for k in ('sponsor','name','country') if server.get(k))
    label = ' '.join(label.split())[:160]
    return round(down, 2), round(up, 2), round(ping, 1), 'Speedtest.net (Python) • ' + (label or 'сервер не указан')
