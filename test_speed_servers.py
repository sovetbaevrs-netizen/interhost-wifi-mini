import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from speed_servers import Server, CLOUDFLARE, parse_directory, shortlist
from speed_monitor import History

def server(name):
    return Server(name, 'https://example.org/ping', 'https://example.org/down', 'https://example.org/up')

class ServerSelectionTests(unittest.TestCase):
    def test_near_fast_not_far(self):
        a,b,c=map(server,['closest','fast','far'])
        lat={a:20,b:35,c:200}
        tested=[]
        def probe(s):
            tested.append(s)
            return {a:45,b:90,c:999}[s]
        self.assertEqual(shortlist([a,b,c],lat.get,probe),[(b,35),(a,20)])
        self.assertNotIn(c,tested)
    def test_unreachable_and_failed_probe(self):
        a,b,c=map(server,['offline','bad','good'])
        def ping(s):
            if s==a: raise OSError()
            return 10
        def probe(s):
            if s==b: raise OSError()
            return 80
        self.assertEqual(shortlist([a,b,c],ping,probe),[(c,10)])
    def test_directory_rejects_unsafe_urls(self):
        row={'name':'Public','server':'https://example.org/base','pingURL':'empty.php','dlURL':'garbage.php','ulURL':'empty.php'}
        rows=[dict(row,server='http://example.org'),dict(row,dlURL='https://other.org/file'),row]
        result=parse_directory(rows)
        self.assertEqual(len(result),2)
        self.assertEqual(result[0],CLOUDFLARE)
        self.assertEqual(result[1].download,'https://example.org/base/garbage.php')
    def test_history_migration(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'old.db'
            import time
            with closing(sqlite3.connect(p)) as db, db:
                db.execute('CREATE TABLE tests (ts REAL, host TEXT, down REAL, up REAL, latency REAL, error TEXT)')
                db.execute('INSERT INTO tests VALUES (?,?,?,?,?,?)',(time.time()-1,'router',1,2,3,''))
            h=History(p)
            self.assertEqual(h.detailed_rows('router')[0][-1],'')
            h.add('router',9,8,7,server='Chosen server')
            self.assertEqual(h.detailed_rows('router')[0][-1],'Chosen server')
            self.assertEqual(len(h.rows('router')[0]),5)
            h.export('router',Path(d)/'report.csv')
            self.assertIn('Chosen server',(Path(d)/'report.csv').read_text(encoding='utf-8-sig'))
