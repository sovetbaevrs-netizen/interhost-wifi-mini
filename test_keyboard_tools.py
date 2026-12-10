import unittest
from keyboard_tools import shortcut_action
from device_editor import ping_addresses
from router import Device

class KeyboardToolsTests(unittest.TestCase):
    def test_shortcuts_in_both_layouts(self):
        for key,code,action in [('Cyrillic_es',67,'c'),('Cyrillic_em',86,'v'),('Cyrillic_ef',65,'a'),('Cyrillic_a',70,'f')]:
            self.assertEqual(shortcut_action(key,code,True),action)
            self.assertEqual(shortcut_action(key),action)
        self.assertEqual(shortcut_action('c'), 'c')
        self.assertIsNone(shortcut_action('x',88,True))
    def test_ping_uses_only_local_ipv4(self):
        d=Device('AA:BB:CC:DD:EE:01','test',('192.168.1.8','192.168.1.8','8.8.8.8','::1','https://192.168.1.1'),True,True)
        self.assertEqual(ping_addresses(d),['192.168.1.8'])
