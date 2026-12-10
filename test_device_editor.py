import unittest
from device_editor import save_metadata
from device_types import AUTO

class DeviceEditorTests(unittest.TestCase):
    def setUp(self):
        self.mac='AA:BB:CC:DD:EE:01'
        self.cfg={'groups':['Дети','Без группы'],'devices':{self.mac:{'seen':True,'name':'Старое','device_type':'Телефон'}}}
    def test_edit_all_and_preserve_identity(self):
        group=save_metadata(self.cfg,self.mac,{'name':' ПК ','group':'Офис','device_type':'Компьютер','owner':'Владелец','location':'Кабинет','notes':'Тест','fav':True,'protected':True},lambda:True)
        m=self.cfg['devices'][self.mac]
        self.assertEqual(group,'Офис')
        self.assertIn('Офис',self.cfg['groups'])
        self.assertEqual(m['name'],'ПК')
        self.assertEqual(m['device_type'],'Компьютер')
        self.assertTrue(m['seen'])
        self.assertTrue(m['protected'])
        self.assertEqual(m['location'],'Кабинет')
    def test_auto_and_existing_group(self):
        save_metadata(self.cfg,self.mac,{'group':'дети','device_type':AUTO},lambda:True)
        self.assertEqual(self.cfg['devices'][self.mac]['group'],'Дети')
        self.assertNotIn('device_type',self.cfg['devices'][self.mac])
        self.assertEqual(len(self.cfg['groups']),2)
    def test_rollback(self):
        before=dict(self.cfg['devices'][self.mac])
        with self.assertRaises(OSError):
            save_metadata(self.cfg,self.mac,{'name':'Новый','group':'Новая','device_type':'Камера'},lambda:False)
        self.assertEqual(self.cfg['devices'][self.mac],before)
        self.assertNotIn('Новая',self.cfg['groups'])
    def test_reserved_and_invalid(self):
        for values in ({'group':'ВСЕ'},{'group':'A'*61},{'device_type':'invalid'}):
            with self.assertRaises(ValueError):
                save_metadata(self.cfg,self.mac,values,lambda:True)
