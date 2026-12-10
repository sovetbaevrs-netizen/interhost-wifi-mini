import unittest
from unittest.mock import patch
from ookla_engine import measure_speedtest
from speed_monitor import measure_provider

class SpeedProviderTests(unittest.TestCase):
    def test_modern_catalog(self):
        from ookla_engine import parse_servers
        rows=[{'url':'http://test.example.org:8080/speedtest/upload.php','sponsor':'ISP','name':'Almaty','country':'Kazakhstan'},
              {'url':'http://user:pass@example.org/speedtest/upload.php'},
              {'url':'file:///speedtest/upload.php'}]
        result=parse_servers(rows)
        self.assertEqual(len(result),2)
        self.assertTrue(result[0].upload.startswith('https:'))
        self.assertEqual(result[1].name,'ISP, Almaty, Kazakhstan')
    def test_server_selection_and_failover(self):
        from ookla_engine import Server
        a=Server('A','https://a.example.org/speedtest/upload.php')
        b=Server('B','https://b.example.org/speedtest/upload.php')
        def phase(s,is_upload=False,seconds=10,streams=4):
            if seconds==2:return 95 if s==a else 90
            if s==a and is_upload:raise OSError('upload offline')
            return 80 if is_upload else 92
        with patch('ookla_engine.discover',return_value=[a,b]),patch('ookla_engine.choose',return_value=[(8,a),(9,b)]),patch('ookla_engine.phase',side_effect=phase):
            self.assertEqual(measure_speedtest(),(92,80,9,'Speedtest.net (HTTPS) • B'))
    def test_reject_local_dns(self):
        from ookla_engine import public_addresses
        with patch('ookla_engine.socket.getaddrinfo',return_value=[(2,1,6,'',('192.168.1.1',443))]):
            with self.assertRaises(ValueError):public_addresses('example.org',443)
    def test_auto_fallback(self):
        with patch('speed_monitor.measure_speedtest',side_effect=ConnectionError('offline')),patch('speed_monitor.measure_best',return_value=(90,80,12,'Local')) as libre:
            self.assertEqual(measure_provider('auto'),(90,80,12,'LibreSpeed • Local'))
            libre.assert_called_once_with(allow_cloudflare=False)
    def test_explicit_no_fallback(self):
        with patch('speed_monitor.measure_speedtest',side_effect=ConnectionError('offline')),patch('speed_monitor.measure_best') as libre:
            with self.assertRaises(ConnectionError):measure_provider('ookla')
            libre.assert_not_called()
    def test_auto_embedded(self):
        with patch('speed_monitor.measure_speedtest',return_value=(92,80,8,'Speedtest.net (HTTPS) • Local')),patch('speed_monitor.measure_best') as libre:
            self.assertEqual(measure_provider('auto')[0],92)
            libre.assert_not_called()
    def test_libre_only(self):
        with patch('speed_monitor.measure_speedtest') as st,patch('speed_monitor.measure_best',return_value=(91,80,9,'Local')):
            self.assertEqual(measure_provider('libre')[0],91)
            st.assert_not_called()
