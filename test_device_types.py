import unittest
from router import Device
from device_types import classify, targets, INFRA, UNKNOWN

def dev(n,name,wan=True,protected=False,model=''):
    return Device(f'AA:BB:CC:DD:EE:{n:02X}',name,(f'192.168.1.{n}',),True,wan,protected,model=model)

class DeviceTypeTests(unittest.TestCase):
    def test_inferred_and_override(self):
        d=dev(2,'iPhone')
        self.assertEqual(classify(d,{}),('Телефон','Предположение'))
        self.assertEqual(classify(d,{'device_type':'Планшет'}),('Планшет','Вручную'))
    def test_mesh_cannot_be_overridden(self):
        d=dev(3,'AX3000T')
        self.assertEqual(classify(d,{'device_type':'Телефон'})[0],INFRA)
        d=dev(4,'unknown')
        self.assertEqual(classify(d,{'device_type':'Телефон'},nodes=[{'ip':d.ips[0]}])[0],INFRA)
    def test_bulk_safety_group_state_and_dedupe(self):
        a,b,c,d,e,f,g=[dev(n,'iPhone',wan=w,protected=p) for n,w,p in [(2,True,False),(3,False,False),(4,None,False),(5,True,True),(6,True,False),(7,True,False),(8,True,False)]]
        meta={x.mac:{'group':'Дети'} for x in (a,b,c,d,e,f,g)}
        meta[e.mac]['group']='Взрослые'
        meta[f.mac]['protected']=True
        def run(enable):
            return targets([a,a,b,c,d,e,f,g],'Телефон','Дети',enable,meta.get,lambda x:x.name,lambda x:not x.protected,lambda x:x.protected or meta[x.mac].get('protected',False),[{'mac':g.mac}])
        self.assertEqual(run(False),[a])
        self.assertEqual(run(True),[b])
    def test_unknown_type_not_actionable(self):
        d=dev(9,'unidentified')
        self.assertEqual(classify(d,{})[0],UNKNOWN)
        self.assertEqual(targets([d],UNKNOWN,'Все',False,lambda m:{},lambda x:x.name,lambda x:True,lambda x:False),[])
