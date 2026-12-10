import unittest,copy,tempfile,json
from pathlib import Path
from unittest.mock import patch
from discovery import gateways,valid_hosts,switch_profile
from mini import DEFAULT
from pro_tools import backup_config

class ProTests(unittest.TestCase):
    def test_local_only(self):self.assertEqual(valid_hosts(['192.168.1.1','0.0.0.0','8.8.8.8','192.168.1.1','http://192.168.0.1/']),['192.168.1.1','192.168.0.1'])
    def test_gateway_windows(self):
        with patch('discovery.os.name','nt'),patch('discovery.subprocess.check_output',return_value=b'["192.168.1.1","192.168.0.1"]'):
            self.assertEqual(gateways(),['192.168.1.1','192.168.0.1'])
    def test_profile(self):
        c=copy.deepcopy(DEFAULT);c['devices']['A']={'name':'old'};c['rules']=[{'enabled':True}];switch_profile(c,'192.168.0.1',DEFAULT);self.assertFalse(c['devices']);self.assertFalse(c['rules']);c['devices']['B']={'name':'new'};switch_profile(c,'192.168.1.1',DEFAULT);self.assertIn('A',c['devices']);self.assertNotIn('B',c['devices'])
    def test_active_profile(self):
        c=copy.deepcopy(DEFAULT);c['owned']['A']=True
        with self.assertRaises(ValueError):switch_profile(c,'192.168.0.1',DEFAULT)
    def test_backup(self):
        c=copy.deepcopy(DEFAULT);c['password']='secret';c['timers']['A']=3
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'backup.json';backup_config(c,p);d=json.loads(p.read_text(encoding='utf-8'));self.assertNotIn('password',d);self.assertNotIn('timers',d)
