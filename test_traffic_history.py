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
