import tempfile,unittest
from pathlib import Path
from traffic_history import TrafficHistory,WAN,delta,counter
from traffic_views import range_params

class TrafficTests(unittest.TestCase):
    def test_deltas_and_gaps(self):
        self.assertEqual(delta(10,20,60),10);self.assertIsNone(delta(20,1,60))
        self.assertIsNone(delta(10,20,181));self.assertIsNone(delta(10,20,60,True))
        self.assertEqual(counter('9007199254740993'),9007199254740993);self.assertIsNone(counter(True))
    def test_history(self):
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'traffic.db');base=1700000000
            def add(n,d,u,uptime=100,host='r'):
                return h.add(host,[('A','Phone',d,u,1000000,2000000),(WAN,'WAN',d*2,u*2,2000000,3000000)],uptime,now=base+n)
            self.assertTrue(add(0,100,50));self.assertFalse(add(5,101,51))
            add(60,150,60,160);add(120,200,65,220)
            add(180,1,2,10);add(240,11,12,70)
            add(600,100,100,430);add(660,150,200,490)
            add(0,1000,1000,host='other')
            r=h.report('r',base,base+700,300)
            self.assertEqual(r['download'],160);self.assertEqual(r['upload'],125)
            self.assertEqual(r['samples'],7);self.assertEqual(r['peak_down'],1)
            self.assertEqual(h.report('r',base,base+700,300,WAN)['download'],320)
            self.assertEqual(len(h.devices('r')),1)
            self.assertEqual(h.report('r',base+30,base+90,60)['download'],None)
            self.assertEqual(h.report('r',base,base+60,60)['download'],None)
            self.assertEqual(h.report('r',base,base+700,300,'A','B/s')['peak_down'],8)
    def test_disappearance(self):
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'t.db');b=1700000000
            h.add('x',[('A','a',10,10,1,1)],now=b)
            h.add('x',[],now=b+60)
            h.add('x',[('A','a',40,40,1,1)],now=b+120)
            self.assertIsNone(h.report('x',b,b+180,60)['download'])
    def test_period(self):
        self.assertEqual(range_params('1 час','Авто','','',now=1700000000)[2],300)
        with self.assertRaises(ValueError):range_params('30 дней','5 минут','','',now=1700000000)

    def test_source_change_and_independent_directions(self):
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'t.db');b=1700000000
            h.add('x',[('A','a',100,50,1,2,'devicelist','devicelist')],now=b)
            h.add('x',[('A','a',10000,60,1,2,'status.dev','devicelist')],now=b+60)
            h.add('x',[('A','a',10020,None,1,2,'status.dev','')],now=b+120)
            h.add('x',[('A','a',10030,100,1,2,'status.dev','devicelist')],now=b+180)
            r=h.report('x',b,b+240,60)
            self.assertEqual(r['download'],30);self.assertEqual(r['upload'],10)
            self.assertEqual(r['valid_down'],2);self.assertEqual(r['valid_up'],1)
    def test_aligned_buckets(self):
        from datetime import datetime
        from traffic_history import bucket_origin
        start=int(datetime(2026,12,11,9,17,12).timestamp())
        self.assertEqual(datetime.fromtimestamp(bucket_origin(start,3600)).strftime('%H:%M:%S'),'09:00:00')
        self.assertEqual(datetime.fromtimestamp(bucket_origin(start,86400)).strftime('%H:%M:%S'),'00:00:00')
    def test_rate_sums_and_missing(self):
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'t.db');b=1700000000
            h.add('x',[('A','a',10,None,1000000,None),('B','b',30,30,2000000,1000000)],now=b)
            h.add('x',[('A','a',20,None,3000000,None),('B','b',50,40,1000000,1000000)],now=b+60)
            r=h.report('x',b,b+120,3600)
            self.assertEqual(r['download'],30);self.assertEqual(r['upload'],10)
            self.assertEqual(r['peak_down'],4);self.assertEqual(r['timeline'][0][3],3.5)
            self.assertEqual(h.report('x',b,b+120,3600,'A')['upload'],None)

    def test_legacy_schema_migration_preserves_data(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'legacy.db';b=1700000000
            with closing(sqlite3.connect(path)) as db,db:
                db.execute('CREATE TABLE baseline (host TEXT, mac TEXT, ts INTEGER, dl INTEGER, ul INTEGER, PRIMARY KEY(host,mac))')
                db.execute('INSERT INTO baseline VALUES (?,?,?,?,?)',('x','A',b,10,20))
            h=TrafficHistory(path)
            with closing(h.connect()) as db:
                self.assertEqual(db.execute('SELECT host,mac,ts,dl,ul,ds,us FROM baseline').fetchone(),('x','A',b,10,20,'',''))
                self.assertFalse(db.in_transaction)
            h.add('x',[('A','a',10,20,1,2)],now=b)
            h.add('x',[('A','a',30,50,1,2)],now=b+60)
            r=h.report('x',b,b+120,60)
            self.assertEqual((r['download'],r['upload']),(20,30))
    def test_schema_failure_closes_connection(self):
        import sqlite3
        from unittest.mock import MagicMock,patch
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'t.db')
            conn=MagicMock()
            conn.execute.side_effect=sqlite3.OperationalError('test schema failure')
            with patch('traffic_history.sqlite3.connect',return_value=conn):
                with self.assertRaises(sqlite3.OperationalError):h.connect()
            conn.close.assert_called_once()
