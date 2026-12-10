"""Bounded HTTPS measurement, SQLite retention, no router credentials transmitted."""
import csv, sqlite3, time, threading
from speed_servers import measure_best
from ookla_engine import measure_speedtest
from pathlib import Path
from contextlib import closing
from datetime import datetime
INTERVAL=1800
RETENTION=30*86400

class History:
    def __init__(self,path): self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def connect(self):
        db=sqlite3.connect(self.path,timeout=8);db.execute('CREATE TABLE IF NOT EXISTS tests (ts REAL, host TEXT, down REAL, up REAL, latency REAL, error TEXT)');db.execute('CREATE INDEX IF NOT EXISTS idx_tests_ts ON tests(ts)')
        try:db.execute("ALTER TABLE tests ADD COLUMN server TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError as exc:
            if 'duplicate column name' not in str(exc).lower():raise
        db.commit();return db
    def prune(self,now=None):
        with closing(self.connect()) as db, db:db.execute('DELETE FROM tests WHERE ts < ?',((time.time() if now is None else now)-RETENTION,))
    def add(self,host,down=None,up=None,latency=None,error='',now=None,server=''):
        now=time.time() if now is None else now
        with closing(self.connect()) as db, db:
            db.execute('INSERT INTO tests (ts,host,down,up,latency,error,server) VALUES (?,?,?,?,?,?,?)',(now,host,down,up,latency,error,server));db.execute('DELETE FROM tests WHERE ts < ?',(now-RETENTION,))
    def rows(self,host):
        self.prune()
        with closing(self.connect()) as db, db:return db.execute('SELECT ts,down,up,latency,error FROM tests WHERE host=? ORDER BY ts DESC',(host,)).fetchall()
    def detailed_rows(self,host):
        self.prune()
        with closing(self.connect()) as db, db:return db.execute('SELECT ts,down,up,latency,error,server FROM tests WHERE host=? ORDER BY ts DESC',(host,)).fetchall()
    def export(self,host,path):
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Дата','Загрузка Мбит/с','Отдача Мбит/с','Задержка мс','Ошибка','Сервер'])
            for ts,d,u,l,e,s in self.detailed_rows(host):w.writerow([datetime.fromtimestamp(ts).isoformat(sep=' ',timespec='seconds'),d,u,l,e,s])


def measure():
    return measure_best()[:3]

def measure_provider(mode='auto',selected=''):
    if mode == 'ookla':
        return measure_speedtest(selected) if selected else measure_speedtest()
    if mode == 'auto':
        try:return measure_speedtest()
        except Exception:pass
    d,u,l,server=measure_best(allow_cloudflare=False,selected=selected) if selected and mode=='libre' else measure_best(allow_cloudflare=False)
    return d,u,l,'LibreSpeed • '+server

class Monitor:
    def __init__(self,history,notify):self.history=history;self.notify=notify;self.running=False;self.last={};self.history.prune()
    def due(self,host,now=None):
        now=time.time() if now is None else now
        if host not in self.last:
            rows=self.history.rows(host);self.last[host]=rows[0][0] if rows else 0
        return not self.running and now-self.last[host]>=INTERVAL
    def start(self,host,mode='auto',selected=''):
        if self.running:return False
        self.running=True;self.last[host]=time.time()
        def worker():
            try:
                try:d,u,l,server=measure_provider(mode,selected);e=''
                except Exception as exc:d=u=l=None;server='';e='Ошибка замера: '+(str(exc) if isinstance(exc,(ValueError,ConnectionError)) else type(exc).__name__)
                self.history.add(host,d,u,l,e,server=server)
                self.notify(host,e or f'↓ {d}  ↑ {u} Мбит/с · {server}')
            except Exception:self.notify(host,'Ошибка записи журнала скорости')
            finally:self.running=False
        threading.Thread(target=worker,daemon=True).start();return True
