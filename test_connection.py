import unittest
from unittest.mock import patch
from router import Router, RouterError, local_address
from test_router import FakeRouter

class ConnectionTests(unittest.TestCase):
    def test_user_url(self):
        self.assertEqual(local_address('http://192.168.1.1/'),'192.168.1.1')
        self.assertEqual(local_address('https://192.168.1.1/'),'192.168.1.1')
        for address in ('http://8.8.8.8/','http://user:pass@192.168.1.1','http://192.168.1.1/path'):
            with self.assertRaises(RouterError): local_address(address)
    def test_root_fallback(self):
        r=FakeRouter();r.host='192.168.1.1';r.base='http://192.168.1.1/cgi-bin/luci';orig=r.request
        def request(path,*a,**kw):
            if path=='/web':raise RouterError('HTTP 404')
            if path=='//':return orig('/web')
            return orig(path,*a,**kw)
        r.request=request;r.login();self.assertEqual(r.token,'testtoken123456')
    def test_openwrt_no_credentials(self):
        r=FakeRouter();r.host='192.168.1.1';r.base='http://192.168.1.1/cgi-bin/luci';paths=[]
        def request(path,*a,**kw):
            paths.append(path)
            return '<html><title>OpenWrt - LuCI</title></html>'
        r.request=request
        with self.assertRaisesRegex(RouterError,'OpenWrt / LuCI'):r.login()
        self.assertEqual(paths,['/web'])
    def test_diagnostics_read_only(self):
        r=FakeRouter();r.host='192.168.1.1';r.base='http://192.168.1.1/cgi-bin/luci';paths=[]
        def request(path,params=None,post=False,as_json=True):
            paths.append(path);self.assertFalse(post);self.assertIsNone(params)
            return "var deviceId='abc'; key: 'xyz';" if path=='/web' else '{"code":0}'
        r.request=request;report=r.probe();self.assertIn('найден ключ MiWiFi',report);self.assertFalse(any('login' in p for p in paths))

if __name__=='__main__':unittest.main()
