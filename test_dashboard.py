import unittest,tempfile,time
from pathlib import Path
from unittest.mock import patch
import control_api as a
from router import RouterError
from speed_monitor import History,Monitor,RETENTION,INTERVAL

class Fake:
    token='testtoken123'; host='192.168.1.1'; own_ip='192.168.1.20'
    def __init__(self,bsd=0):self.bsd=bsd;self.posts=[];self.rows=[dict(ifname='wl1',device='wifi0.network1',ssid='Home',encryption='psk2',status='1',hidden='0',channel='0',bandwidth='0',txpwr='max',mode='Master'),dict(ifname='wl0',device='wifi1.network1',ssid='Home',encryption='psk2',status='1',hidden='0',channel='36',bandwidth='80',txpwr='mid',mode='Master')]
    def api(self,ep,params=None):
        if ep.endswith('wifi_detail_all'):return {'code':0,'info':self.rows,'bsd':self.bsd}
        if ep.endswith('scan_mesh_node'):return {'code':0,'list':[{'mac':'AA:BB:CC:DD:EE:FF','name':'Mesh 2'}]}
        if ep.endswith('topo_graph'):return {'code':0,'graph':{'ip':'192.168.1.1','hardware':'AX3000T','name':'Main','onlines':3,'children':[{'ip':'192.168.1.2','hardware':'AX3000T','name':'Node','onlines':2},{'ip':'192.168.1.50','name':'Phone'}]}}
        if ep=='misystem/devicelist':return {'code':0,'list':[{'mac':'AA:BB:CC:DD:EE:FF','name':'Test phone','online':1,'ip':['192.168.1.20'],'authority':{'wan':1},'statistics':{'download':'1234567890','upload':'123456','downspeed':'1000000','upspeed':'200000','online':'300'}}]}
        if ep=='misystem/status':return {'code':0,'cpu':{'load':0.25},'mem':{'usage':0.5},'wan':{'downspeed':'1000000','upspeed':'200000','download':'1000000000'},'hardware':{'platform':'AX3000T','version':'test'},'upTime':'86400'}
        raise RouterError('unsupported')
    def devices(self):
        from router import parse_devices
        return parse_devices(self.api('misystem/devicelist'),self.own_ip)
    def request(self,path,params,post=False):self.posts.append((path,params,post));return {'code':0,'status':0}
    def check(self,data):return data

class NewTests(unittest.TestCase):
    def test_radio_single(self):
        r=Fake();a.configure_wifi(r,1,'New','testpass123',True,False,'Home');path,p,post=r.posts[0];self.assertTrue(post);self.assertTrue(path.endswith('set_wifi'));self.assertEqual(p['wifiIndex'],1);self.assertEqual(p['txpwr'],'max')
    def test_combined(self):
        r=Fake(1);a.configure_wifi(r,2,'New','testpass123',True,False);path,p,_=r.posts[0];self.assertTrue(path.endswith('set_all_wifi'));self.assertEqual(p['ssid1'],p['ssid2']);self.assertEqual(p['channel2'],'36');self.assertEqual(p['bandwidth2'],'80')
    def test_stale(self):
        r=Fake();self.assertRaises(RouterError,a.configure_wifi,r,1,'New','testpass123',True,False,'Old');self.assertFalse(r.posts)
    def test_invalid(self):
        r=Fake();self.assertRaises(RouterError,a.configure_wifi,r,1,'New','********',True,False);self.assertFalse(r.posts)
    def test_last_radio(self):
        r=Fake();r.rows[1]['status']='0';self.assertRaises(RouterError,a.configure_wifi,r,1,'New','testpass123',False,False);self.assertFalse(r.posts)
    def test_unknown_radio(self):self.assertIsNone(a.radio_index({'ifname':'wl1','device':'wifi1.network1'}))
    def test_mesh(self):
        r=Fake();self.assertEqual([n['ip'] for n in a.mesh_nodes(a.topology(r))],['192.168.1.1','192.168.1.2']);a.add_node(r,'AA:BB:CC:DD:EE:FF','Комната');self.assertEqual(r.posts[0][1]['local'],'Комната');self.assertRaises(RouterError,a.add_node,r,'AA:BB:CC:DD:EE:01','X')
    def test_redaction(self):self.assertEqual(a.clean({'password':'x','a':[{'token':'x','ssid':'a'}]}),{'a':[{'ssid':'a'}]})
    def test_retention_and_export(self):
        with tempfile.TemporaryDirectory() as t:
            h=History(Path(t)/'speed.sqlite3');now=time.time();h.add('router',1,2,3,now=now-RETENTION-1);h.add('router',10,20,30,now=now);h.add('router',error='timeout',now=now);h.add('other',5,5,5,now=now);self.assertEqual(len(h.rows('router')),2);self.assertEqual(len(h.rows('other')),1);h.export('router',Path(t)/'out.csv');self.assertIn('timeout',(Path(t)/'out.csv').read_text(encoding='utf-8-sig'))
    def test_due(self):
        with tempfile.TemporaryDirectory() as t:
            h=History(Path(t)/'speed.sqlite3');now=time.time();h.add('router',1,2,3,now=now);m=Monitor(h,lambda *a:None);self.assertFalse(m.due('router',now+INTERVAL-1));self.assertTrue(m.due('router',now+INTERVAL))
