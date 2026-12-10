import unittest
from unittest.mock import patch
from ookla_engine import parse_result
from speed_monitor import measure_provider

class SpeedProviderTests(unittest.TestCase):
    def test_ookla_bytes_to_mbps(self):
        data={'type':'result','download':{'bandwidth':11500000},'upload':{'bandwidth':10000000},'ping':{'latency':12.4},'server':{'name':'ISP','location':'Almaty','country':'Kazakhstan'}}
        self.assertEqual(parse_result(data),(92.0,80.0,12.4,'Ookla Speedtest • ISP, Almaty, Kazakhstan'))
    def test_auto_fallback(self):
        with patch('speed_monitor.run_ookla',side_effect=ValueError('offline')),patch('speed_monitor.measure_best',return_value=(90,80,12,'Local')) as libre:
            self.assertEqual(measure_provider('auto','speedtest.exe'),(90,80,12,'LibreSpeed • Local'))
            libre.assert_called_once_with(allow_cloudflare=False)
    def test_explicit_ookla_no_fallback(self):
        with patch('speed_monitor.run_ookla',side_effect=ValueError('offline')),patch('speed_monitor.measure_best') as libre:
            with self.assertRaises(ValueError):measure_provider('ookla','speedtest.exe')
            libre.assert_not_called()
    def test_auto_uses_ookla_when_available(self):
        with patch('speed_monitor.run_ookla',return_value=(92,80,8,'Ookla Speedtest • Local')),patch('speed_monitor.measure_best') as libre:
            self.assertEqual(measure_provider('auto','speedtest.exe')[0],92)
            libre.assert_not_called()
    def test_invalid_output(self):
        with self.assertRaises(ValueError):parse_result({'type':'log'})
