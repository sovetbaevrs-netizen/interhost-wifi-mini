import unittest
from router import Router, RouterError, parse_devices, extract_login, local_address, password_hash

class FakeRouter(Router):
    def __init__(self, mode=0):
        self.host='192.168.31.1'; self.own_ip='192.168.31.2'; self.password='test'; self.token=None; self.wan=1; self.writes=[]; self.mode=mode
    def request(self,path,params=None,post=False,as_json=True):
        if path=='/web': return "var d e v i c e I d = '11:22:33:44:55:66'; var obj={ k e y: 'abc' };"
        if path.endswith('init_info'): return {'code':0,'newEncryptMode':self.mode}
        if path.endswith('/login'):
            assert post and params['password']==password_hash('test','abc',params['nonce'],self.mode)
            return {'code':0,'token':'testtoken123456'}
        if path.endswith('devicelist'):
            return {'code':0,'list':[{'mac':'AA:BB:CC:DD:EE:01','name':'PC','ip':'192.168.31.2','authority':{'wan':1},'online':1},{'mac':'AA:BB:CC:DD:EE:02','name':'Phone','ip':[{'ip':'192.168.31.3'}],'authority':{'wan':self.wan},'online':1},{'mac':'AA:BB:CC:DD:EE:03','name':'Other','online':0}]}
        if path.endswith('set_mac_filter'):
            self.writes.append(params); self.wan=params['wan']; return {'code':0}
        raise AssertionError(path)

class Tests(unittest.TestCase):
    def test_login_both_modes(self):
        for mode in (0,1):
            r=FakeRouter(mode); r.login(); self.assertEqual(r.token,'testtoken123456')
    def test_extract(self):
        self.assertEqual(extract_login("var deviceId='abc'; key: 'xyz'; var newEncryptMode=parseInt('1');"),('xyz','abc',1))
    def test_toggle(self):
        r=FakeRouter(); r.login(); rows,_=r.set_wan('AA:BB:CC:DD:EE:02',False); self.assertFalse(next(x for x in rows if x.name=='Phone').wan); rows,_=r.set_wan('AA:BB:CC:DD:EE:02',True); self.assertTrue(next(x for x in rows if x.name=='Phone').wan); self.assertEqual(len(r.writes),2)
    def test_protect(self):
        r=FakeRouter(); r.login();
        with self.assertRaises(RouterError): r.set_wan('AA:BB:CC:DD:EE:01',False)
        r.own_ip='192.168.31.9'
        with self.assertRaises(RouterError): r.set_wan('AA:BB:CC:DD:EE:02',False)
        self.assertEqual(r.writes,[])
    def test_unknown(self):
        r=FakeRouter(); r.login(); self.assertIsNone(next(x for x in r.devices() if x.name=='Other').wan)
    def test_local(self):
        self.assertEqual(local_address('192.168.31.1'),'192.168.31.1')
        with self.assertRaises(RouterError): local_address('8.8.8.8')
    def test_unconfirmed(self):
        r=FakeRouter(); r.login(); original=r.request
        def fake(path,*args,**kwargs):
            if path.endswith('set_mac_filter'): return {'code':0}
            return original(path,*args,**kwargs)
        r.request=fake
        with self.assertRaisesRegex(RouterError,'не подтверждено'): r.set_wan('AA:BB:CC:DD:EE:02',False)

if __name__=='__main__': unittest.main()
