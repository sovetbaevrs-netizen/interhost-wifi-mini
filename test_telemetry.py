import unittest, tempfile, time
from pathlib import Path
from telemetry import normalize,rate,volume,duration,readable,LiveHistory
from auto_refresh import RefreshPlan
from smart_tools import WatchHistory
from test_dashboard import Fake

class TelemetryTests(unittest.TestCase):
    def test_known(self):
        r=Fake();x=normalize(r.api('misystem/devicelist'),r.api('misystem/status'))[0];self.assertEqual(x['down'],1);self.assertEqual(x['upload'],123456);self.assertEqual(x['online'],300);self.assertEqual(x['status'],'В сети')
    def test_missing(self):
        x=normalize({'list':[{'mac':'AA:BB:CC:DD:EE:FF','name':'Phone'}]})[0];self.assertIsNone(x['down']);self.assertIsNone(x['download']);self.assertEqual(x['status'],'—')
    def test_status_merge(self):
        x=normalize({'list':[{'mac':'AA:BB:CC:DD:EE:FF','statistics':{'download':'2'}}]},{'dev':[{'mac':'aa:bb:cc:dd:ee:ff','download':'1','upload':'3'}]})[0];self.assertEqual(x['download'],2);self.assertEqual(x['upload'],3)
    def test_bad_values(self):
        for x in ('NaN','Infinity',-1,True,None):self.assertIsNone(rate(x))
        self.assertEqual(normalize({'list':[{'mac':'bad'}]}),[])
    def test_units(self):
        self.assertEqual(rate(1000000,'B/s'),8);self.assertEqual(rate(1000000),1);self.assertEqual(volume(1000000000),'1,00 ГБ');self.assertEqual(duration(90061),'1 д 01:01:01')
    def test_readable(self):
        s=readable({'wan':{'download':'1000','upspeed':'1000000','password':'secret'},'hardware':{'platform':'AX3000T'}});self.assertNotIn('secret',s);self.assertNotIn('{',s);self.assertIn('1,00 КБ',s);self.assertIn('AX3000T',s)
    def test_live_storage(self):
        with tempfile.TemporaryDirectory() as t:
            h=LiveHistory(Path(t)/'x.db');now=int(time.time()//60)*60+20;status={'wan':{'downspeed':'1000000'},'cpu':{'load':0.3}};h.add('a',status,now=now-31*86400);h.add('a',status,now=now);h.add('a',status,now=now+1);h.add('b',status,now=now);rows=h.rows('a',86400,'B/s',now);self.assertEqual(len(rows),1);self.assertEqual(rows[0][1:],(8,None,.3,None));self.assertEqual(len(h.rows('b',86400,now=now)),1)
    def test_watch_storage(self):
        with tempfile.TemporaryDirectory() as t:
            h=WatchHistory(Path(t)/'watch.db');h.add('a',(1,0,0),time.time()-31*86400);h.add('a',(1,1,1));h.add('b',(0,0,0));self.assertEqual(len(h.rows('a')),1);self.assertEqual(h.rows('b')[0][1:],(0,0,0))
    def test_tab_refresh(self):
        p=RefreshPlan();self.assertTrue(p.select('Обзор',10));self.assertTrue(p.ready(10));p.accepted(10);self.assertFalse(p.ready(11));g=p.generation;self.assertFalse(p.select('Обзор',11));self.assertEqual(p.generation,g);self.assertTrue(p.select('Wi-Fi',11));self.assertTrue(p.ready(11));p.retry(11);self.assertFalse(p.ready(11.5));self.assertTrue(p.ready(12))
