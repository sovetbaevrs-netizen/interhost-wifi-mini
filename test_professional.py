import unittest,copy,tempfile
from pathlib import Path
from professional_core import group_change,ping_stats,target_ip,export_inventory,import_inventory,pin_hash,pin_valid,vendor
from automation import plan
from router import Device
from datetime import datetime

class ProfessionalTests(unittest.TestCase):
    def setUp(self):
        self.mac='AA:BB:CC:DD:EE:01'
        self.cfg={'groups':['Без группы','Дети','Работа'],'devices':{self.mac:{'group':'Работа','name':'PC'}},'rules':[{'group':'Работа','start':'22:00','end':'07:00'}],'timers':{},'owned':{},'skip':{}}
    def test_group_rename(self):
        group_change(self.cfg,'rename','Работа','Офис',lambda:True)
        self.assertEqual(self.cfg['devices'][self.mac]['group'],'Офис')
        self.assertEqual(self.cfg['rules'][0]['group'],'Офис')
        with self.assertRaises(ValueError):group_change(self.cfg,'delete','Офис','',lambda:True)
    def test_group_rollback(self):
        old=copy.deepcopy(self.cfg)
        with self.assertRaises(OSError):group_change(self.cfg,'rename','Работа','Офис',lambda:False)
        self.assertEqual(self.cfg,old)
    def test_guard(self):
        self.cfg['rules']=[]
        self.cfg['devices'][self.mac]['guard_block']='blacklist'
        d=Device(self.mac,'PC',(),True,True)
        self.assertEqual(plan([d],self.cfg,datetime.now()),(self.mac,False))
        self.cfg['devices'][self.mac]['protected']=True
        self.assertIsNone(plan([d],self.cfg,datetime.now()))
    def test_ping_stats(self):
        s=ping_stats([(True,2),(False,None),(True,4)])
        self.assertEqual(s['received'],2);self.assertEqual(s['avg'],3);self.assertEqual(s['jitter'],2)
    def test_local_scope(self):
        self.assertEqual(target_ip('192.168.1.1','192.168.1.8'),'192.168.1.8')
        with self.assertRaises(ValueError):target_ip('192.168.1.1','192.168.2.8')
    def test_pin(self):
        p=pin_hash('1234')
        self.assertTrue(pin_valid('1234',p));self.assertFalse(pin_valid('1235',p))
    def test_vendor(self):
        self.assertEqual(vendor('00:11:22:AA:BB:CC',{'001122':'Vendor'}),'Vendor')
        self.assertIn('Локальный',vendor('02:11:22:AA:BB:CC',{}))
    def test_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'i.json'
            self.cfg['devices'][self.mac]['guard_block']='blacklist'
            export_inventory(self.cfg,p)
            new={'groups':['Без группы'],'devices':{}}
            self.assertEqual(import_inventory(new,p,lambda:True),1)
            self.assertEqual(new['devices'][self.mac]['name'],'PC')
            self.assertNotIn('guard_block',new['devices'][self.mac])

    def test_event_rules(self):
        from professional_core import event_rule,event_matches
        r=event_rule('low','retest',threshold=50)
        self.assertTrue(event_matches(r,'low',value=49))
        self.assertFalse(event_matches(r,'low',value=50))
        r=event_rule('offline','telegram','Камера')
        self.assertTrue(event_matches(r,'offline','Камера'))
        self.assertFalse(event_matches(r,'offline','Телефон'))
        with self.assertRaises(ValueError):event_rule('new','retest')
