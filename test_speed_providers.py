import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock
from ookla_engine import measure_speedtest
from speed_monitor import measure_provider

class SpeedProviderTests(unittest.TestCase):
    def test_embedded_bits_to_mbps(self):
        client=Mock()
        client.get_best_server.return_value={'sponsor':'ISP','name':'Almaty','country':'Kazakhstan'}
        client.download.return_value=92_000_000
        client.upload.return_value=80_000_000
        client.results.ping=12.4
        lib=SimpleNamespace(Speedtest=Mock(return_value=client))
        with patch.dict('sys.modules',{'speedtest':lib}):
            self.assertEqual(measure_speedtest(),(92.0,80.0,12.4,'Speedtest.net (Python) • ISP, Almaty, Kazakhstan'))
        lib.Speedtest.assert_called_once_with(secure=True,timeout=12)
        client.upload.assert_called_once_with(pre_allocate=False)
    def test_auto_fallback(self):
        with patch('speed_monitor.measure_speedtest',side_effect=ConnectionError('offline')),patch('speed_monitor.measure_best',return_value=(90,80,12,'Local')) as libre:
            self.assertEqual(measure_provider('auto'),(90,80,12,'LibreSpeed • Local'))
            libre.assert_called_once_with(allow_cloudflare=False)
    def test_explicit_no_fallback(self):
        with patch('speed_monitor.measure_speedtest',side_effect=ConnectionError('offline')),patch('speed_monitor.measure_best') as libre:
            with self.assertRaises(ConnectionError):measure_provider('ookla')
            libre.assert_not_called()
    def test_auto_embedded(self):
        with patch('speed_monitor.measure_speedtest',return_value=(92,80,8,'Speedtest.net (Python) • Local')),patch('speed_monitor.measure_best') as libre:
            self.assertEqual(measure_provider('auto')[0],92)
            libre.assert_not_called()
    def test_libre_only(self):
        with patch('speed_monitor.measure_speedtest') as st,patch('speed_monitor.measure_best',return_value=(91,80,9,'Local')):
            self.assertEqual(measure_provider('libre')[0],91)
            st.assert_not_called()
