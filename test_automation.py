import unittest, copy
from datetime import datetime
from automation import plan, active, manual_confirm, minute
from mini import DEFAULT, speed_text
from router import Device
M='AA:BB:CC:DD:EE:02'
R={'group':'Дети','start':'22:00','end':'07:00','days':[0],'enabled':True}
class Tests(unittest.TestCase):
    def setUp(self):
        self.cfg=copy.deepcopy(DEFAULT); self.cfg['devices'][M]={'group':'Дети'}
        self.now=datetime(2026,12,7,23,0)
    def row(self,wan=True,protected=False):return [Device(M,'Phone',(),True,wan,protected)]
    def test_night(self):
        self.assertTrue(active(R,self.now));self.assertTrue(active(R,datetime(2026,12,8,6,59)));self.assertFalse(active(R,datetime(2026,12,8,7)));self.assertFalse(active(R,datetime(2026,12,8,23)))
    def test_schedule(self):
        self.cfg['rules']=[R];self.assertEqual(plan(self.row(),self.cfg,self.now),(M,False));self.cfg['owned'][M]=True;self.assertIsNone(plan(self.row(False),self.cfg,self.now));self.assertEqual(plan(self.row(False),self.cfg,datetime(2026,12,8,7)),(M,True))
    def test_existing_block(self):
        self.cfg['rules']=[R];self.assertIsNone(plan(self.row(False),self.cfg,self.now));self.assertIsNone(plan(self.row(False),self.cfg,datetime(2026,12,8,7)))
    def test_timer(self):
        self.cfg['timers'][M]=self.now.timestamp()+60;self.assertEqual(plan(self.row(),self.cfg,self.now),(M,False));self.cfg['owned'][M]=True;self.assertEqual(plan(self.row(False),self.cfg,datetime(2026,12,7,23,2)),(M,True));self.assertNotIn(M,self.cfg['timers'])
    def test_overlap(self):
        self.cfg['rules']=[R];self.cfg['owned'][M]=True;self.cfg['timers'][M]=self.now.timestamp()-1;self.assertIsNone(plan(self.row(False),self.cfg,self.now))
    def test_manual_override(self):
        self.cfg['rules']=[R];self.cfg['owned'][M]=True;manual_confirm(self.cfg,M,self.now);self.assertIsNone(plan(self.row(),self.cfg,self.now));self.assertNotIn(M,self.cfg['owned']);plan(self.row(),self.cfg,datetime(2026,12,8,8));self.assertNotIn(M,self.cfg['skip'])
    def test_protection(self):
        self.cfg['rules']=[R];self.assertIsNone(plan(self.row(True,True),self.cfg,self.now));self.cfg['devices'][M]['protected']=True;self.assertIsNone(plan(self.row(),self.cfg,self.now))
    def test_unknown(self):
        self.cfg['rules']=[R];self.assertIsNone(plan(self.row(None),self.cfg,self.now));self.cfg['owned'][M]=True;self.assertIsNone(plan([],self.cfg,self.now));self.assertIn(M,self.cfg['owned'])
    def test_external_allow(self):
        self.cfg['rules']=[R];self.cfg['owned'][M]=True;self.assertIsNone(plan(self.row(),self.cfg,self.now));self.assertNotIn(M,self.cfg['owned']);self.assertIn(M,self.cfg['skip'])
    def test_speed(self):self.assertIn('1.00',speed_text({'downspeed':1000000,'upspeed':0}));self.assertEqual(speed_text({}),'Скорость: н/д')
    def test_bad_time(self):
        for x in ('24:00','2:00','00:60'):
            with self.assertRaises(ValueError):minute(x)
if __name__=='__main__':unittest.main()
