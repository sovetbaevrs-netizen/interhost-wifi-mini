import unittest,tempfile,time
from pathlib import Path
from network_v6 import *
from test_dashboard import Fake
from report_v6 import xlsx,pdf
from notify_v6 import valid
from telemetry import LiveHistory
from router import parse_devices

class V6(unittest.TestCase):
    def test_qr(self):self.assertEqual(qr_payload('Home;Net','abcd:1234','psk2',True),'WIFI:T:WPA;S:Home\\;Net;P:abcd\\:1234;H:true;;')
    def test_qr_specials(self):self.assertIn(r'S:a\\b\,c\"d;',qr_payload('a\\b,c"d','12345678','psk2'))
    def test_mask(self):
        for password in ('********','••••••••','123',''):
            self.assertEqual(wifi_password({'pwd':password}),'');self.assertRaises(ValueError,qr_payload,'Home',password,'psk2')
    def test_open(self):self.assertEqual(qr_payload('Guest','','none'),'WIFI:T:nopass;S:Guest;;')
    def test_unknown(self):self.assertRaises(ValueError,qr_payload,'Home','12345678','unknown')
    def test_qr_image(self):self.assertGreater(qr_image(qr_payload('Home','12345678','psk2')).width,80)
    def test_sys(self):
        r=system_summary({'Система':Fake().api('misystem/status')},'192.168.1.1');self.assertEqual(r['cpu'],25);self.assertEqual(r['ram'],50);self.assertEqual(r['model'],'AX3000T');self.assertEqual(r['uptime'],'1 д 00:00:00');self.assertIsNone(system_summary({},'192.168.1.1')['cpu'])
    def test_reports(self):
        now=time.time();summary,s,w=report_rows([(now-60,12,3,20,''),(now,15,4,21,''),(now,None,None,None,'err')],[(now-300,1,0,0),(now-240,1,0,0),(now,1,1,1)],now=now)
        self.assertEqual(dict(summary)['Загрузка средняя, Мбит/с'],13.5);self.assertEqual(dict(summary)['Подтверждённые интервалы без TCP, мин'],1)
        with tempfile.TemporaryDirectory() as tmp:
            x=Path(tmp)/'r.xlsx';p=Path(tmp)/'r.pdf';xlsx(x,'192.168.1.1',summary,s,w);pdf(p,'192.168.1.1',summary,s,w);self.assertGreater(x.stat().st_size,1000);self.assertTrue(p.read_bytes().startswith(b'%PDF'))
    def test_recovery(self):
        self.assertTrue(recovery_allowed((1,0,0),301,0,100000,True));self.assertFalse(recovery_allowed((1,0,0),301,99999,100000,True));self.assertFalse(recovery_allowed((1,0,1),301,0,100000,True));self.assertFalse(recovery_allowed((1,0,0),301,0,100000,False));self.assertFalse(recovery_allowed((1,0,0),301,0,100000,True,True))
    def test_wifi_parse(self):
        a=wifi_scan_parse('SSID 1 : test\n BSSID 1 : aa:aa:aa:aa:aa:aa\n Сигнал : 85%\n Канал : 6\n BSSID 2 : bb:bb:bb:bb:bb:bb\n Signal : 55%\n Channel : 36');self.assertEqual(len(a),2);self.assertEqual(a[0]['signal'],85);self.assertEqual(a[1]['channel'],36)
    def test_telegram(self):self.assertTrue(valid('123456:'+('a'*35),'123'));self.assertFalse(valid('token','https://a'))
    def test_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            h=LiveHistory(Path(tmp)/'x.db');d=Fake().api('misystem/status');now=time.time();h.add('a',d,now=now-10);h.add('a',d,now=now);self.assertEqual(len(h.live_rows('a')),2);self.assertEqual(h.live_rows('a')[0][1],1);self.assertEqual(h.live_rows('b'),[])
    def test_duplicates(self):
        rows=parse_devices({'list':[{'mac':'AA:BB:CC:DD:EE:01','ip':'192.168.1.2','online':1},{'mac':'AA:BB:CC:DD:EE:02','ip':'192.168.1.2','online':1}]},None);self.assertEqual(len(duplicate_ips(rows)),1)
    def test_kind(self):self.assertEqual(kind('iPhone'),'Телефон (предп.)')
