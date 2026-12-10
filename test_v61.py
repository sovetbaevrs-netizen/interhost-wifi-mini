import unittest
from network_v61 import rows, log_rows, set_lan, set_dns, set_dhcp
from router import RouterError
from test_dashboard import Fake
class R(Fake):
    def api(self,ep,params=None):
        if ep.endswith('lan_info'):return {'info':{'ip':'192.168.1.1','mask':'255.255.255.0'}}
        if ep.endswith('wan_info'):return {'info':{'ip':'10.10.0.10','mask':'255.255.255.0','proto':'dhcp','mtu':1500}}
        if ep.endswith('lan_dhcp'):return {'info':{'start':100,'end':200,'leasetime':'12h','ignore':0}}
        return super().api(ep,params)
class Tests(unittest.TestCase):
    def test_details(self):self.assertEqual(rows({'WAN':{'info':{'dns':['1.1.1.1','8.8.8.8'],'pwd':'secret'}}}),[('WAN','Сведения / DNS-серверы','1.1.1.1, 8.8.8.8')])
    def test_log(self):self.assertEqual(log_rows(['10.12.2026 20:00:00  Ошибка DNS'])[0][2],'Ошибка')
    def test_lan(self):
        r=R();set_lan(r,'192.168.2.1','192.168.1.1');self.assertEqual(r.posts[-1][1],{'ip':'192.168.2.1'});self.assertRaises(RouterError,set_lan,r,'10.10.0.1','192.168.1.1')
    def test_dhcp(self):
        r=R();d=r.api('xqnetwork/lan_dhcp')['info'];set_dhcp(r,50,220,'24h',True,d);self.assertEqual(r.posts[-1][1]['ignore'],0);self.assertRaises(RouterError,set_dhcp,r,2,300,'24h',True,d)
    def test_dns(self):
        r=R();d=r.api('xqnetwork/wan_info')['info'];set_dns(r,'1.1.1.1','8.8.8.8',False,d);self.assertEqual(r.posts[-1][1]['peerDns'],'0');self.assertRaises(RouterError,set_dns,r,'bad','',False,d)
