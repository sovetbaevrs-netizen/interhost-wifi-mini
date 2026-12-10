import unittest
from identity import router_identity, quality, resolve_name
from router import parse_devices

class IdentityTests(unittest.TestCase):
    def test_mac_not_name(self):
        name,src,_=router_identity({'name':'AA:BB:CC:DD:EE:01','oname':'Galaxy-A55'},'AA:BB:CC:DD:EE:01');self.assertEqual(name,'Galaxy-A55');self.assertEqual(src,'Роутер')
    def test_model(self):
        self.assertEqual(router_identity({'name':'Android','brand':'Samsung','model':'Galaxy A55'},'AA:BB:CC:DD:EE:01')[0],'Samsung Galaxy A55')
    def test_vendor_only(self):
        self.assertEqual(router_identity({'brand':'Apple'},'AA:BB:CC:DD:EE:01')[0],'Apple')
    def test_model_no_repeat(self):
        self.assertEqual(router_identity({'brand':'Samsung','model':'Samsung Galaxy A55'},'AA:BB:CC:DD:EE:01')[0],'Samsung Galaxy A55')
    def test_unknown_not_fake(self):
        name,src,_=router_identity({'name':'192.168.1.2'},'AA:BB:CC:DD:EE:01');self.assertEqual(src,'Не определено');self.assertEqual(quality(name),0)
    def test_no_public_probe(self):
        self.assertEqual(resolve_name('8.8.8.8','192.168.1.1'),('',''))
    def test_parse_metadata(self):
        d=parse_devices({'list':[{'mac':'AA:BB:CC:DD:EE:01','hostname':'DESKTOP-123','name':'unknown','model':'OptiPlex'}]},None)[0];self.assertEqual(d.name,'DESKTOP-123');self.assertEqual(d.model,'OptiPlex')
