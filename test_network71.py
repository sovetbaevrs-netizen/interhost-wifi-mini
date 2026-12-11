import tempfile,unittest,zipfile,sqlite3,json
from pathlib import Path
from datetime import datetime
from contextlib import closing
from network71 import transition,threshold,new_target,new_limit,quota,heatmap,archive,period_start
from traffic_history import TrafficHistory,WAN
class Network71Tests(unittest.TestCase):
    def test_transition(self):
        s=(0,False)
        for _ in range(2):s,e=transition(s,0);self.assertIsNone(e)
        s,e=transition(s,0);self.assertEqual(e,'failure')
        s,e=transition(s,0);self.assertIsNone(e)
        self.assertEqual(transition(s,1),((0,False),'restore'))
    def test_target_and_limits(self):
        self.assertEqual(new_target('192.168.1.1','PC','192.168.1.2')['ip'],'192.168.1.2')
        with self.assertRaises(ValueError):new_target('192.168.1.1','PC','192.168.2.2')
        with self.assertRaises(ValueError):new_limit('WAN','','Сутки',float('nan'))
        self.assertEqual([threshold(x) for x in (None,79,80,90,101)],[0,0,80,90,100])
    def test_quota_and_heatmap(self):
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'traffic.sqlite3',365)
            b=int(datetime(2026,12,11,10).timestamp())
            h.add('x',[(WAN,'WAN',100,100,1,2),('A','a',100,100,1,2)],now=b)
            h.add('x',[(WAN,'WAN',1000000100,100,1,2),('A','a',200,200,1,2)],now=b+60)
            rule=new_limit('WAN','','Сутки',1)
            self.assertEqual(quota(h,'x',rule,{},now=b+60)['percent'],100)
            self.assertEqual(sum(v[0] for v in heatmap(h,'x',b,b+120,WAN).values()),1000000000)
    def test_archive(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            with closing(sqlite3.connect(path/'traffic.sqlite3')) as db,db:db.execute('CREATE TABLE t (a)');db.execute('INSERT INTO t VALUES(1)')
            archive(path,path/'a.zip',{'pin_lock':{'hash':'x'},'password':'x','groups':['Дети']})
            with zipfile.ZipFile(path/'a.zip') as z:
                self.assertIn('traffic.sqlite3',z.namelist());cfg=json.loads(z.read('settings.json'));self.assertNotIn('pin_lock',cfg);self.assertNotIn('password',cfg)
    def test_retention(self):
        with tempfile.TemporaryDirectory() as t:
            h=TrafficHistory(Path(t)/'t.db',365);b=1700000000
            h.add('x',[('A','a',100,100,1,2)],now=b)
            h.add('x',[('A','a',200,200,1,2)],now=b+60)
            h.prune(now=b+90*86400)
            self.assertEqual(h.report('x',b,b+120,60)['download'],100)

    def test_health(self):
        from network71 import health_score
        self.assertEqual(health_score({'a':(4,3,1,2),'b':(5,5,1,2),'c':(1,0,None,None)},['a','b','c']),(87.5,2,3))
        self.assertEqual(health_score({},['a']),(None,0,1))
    def test_group_quota_rename(self):
        from professional_core import group_change
        cfg={'groups':['Без группы','Office'],'devices':{},'rules':[],'traffic_limits':[{'scope':'Группа','key':'Office'}]}
        group_change(cfg,'rename','Office','Work',lambda:True)
        self.assertEqual(cfg['traffic_limits'][0]['key'],'Work')
        with self.assertRaises(ValueError):group_change(cfg,'delete','Work','',lambda:True)
