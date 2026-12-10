"""Integration test with simulated router; no real network I/O."""
import tkinter as tk,copy,tempfile,time
from unittest.mock import patch
from pathlib import Path
import mini
from test_dashboard import Fake
from router import RouterError
class Logged(Fake):
    def __init__(self):super().__init__(1);self.calls=[]
    def api(self,ep,params=None):self.calls.append(ep);return super().api(ep,params)

def wait(root,condition,timeout=4):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        root.update()
        if condition():return
        time.sleep(.02)
    raise AssertionError('Auto refresh timeout')
with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None),patch('pro_tools.diagnostics',return_value={'DNS':'OK'}):
    root=tk.Tk();cfg=copy.deepcopy(mini.DEFAULT);cfg.update(speed_auto=False,identify=False,watch_enabled=False,auto=False);a=mini.App(root,cfg,startup_setup=False);r=Logged();a.router=r;a.connected=True;a.accept_rows(r.devices());p=a.panel;root.update();p.reset_router();wait(root,lambda: p.over_data and not a.busy)
    for page,ep,condition in [('Wi-Fi','xqnetwork/wifi_detail_all',lambda:len(p.wt.get_children())==2),('Mesh','misystem/topo_graph',lambda:len(p.mt.get_children())==2),('Трафик','misystem/devicelist',lambda:len(p.traffic.get_children())==1),('Устройства','misystem/devicelist',lambda:len(p.ct.get_children())==1)]:
        r.calls.clear();p.select(page);wait(root,lambda:ep in r.calls and not a.busy and condition());print(page,'automatic load OK')
    p.traffic_search.set('not found');assert len(p.traffic.get_children())==0;p.traffic_search.set('test');assert len(p.traffic.get_children())==1
    p.select('Обзор');wait(root,lambda:not a.busy);root.geometry('800x560+0+0');root.update();
    for name,page in p.pages.items():
        p.select(name) if name!='Диагностика' else p.book.select(page);root.update()
        def verify(w):
            for child in w.winfo_children():
                if child.winfo_ismapped() and isinstance(child,mini.ttk.Button):assert child.winfo_rooty()+child.winfo_height()<=page.winfo_rooty()+page.winfo_height(),(name,child.cget('text'))
                verify(child)
        verify(page)
    a.closing=True;[root.after_cancel(i) for i in root.tk.call('after','info')];a.hotkey.stop();a.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy()
    print('Automatic tab loads, traffic search, 800x560 footer: OK')
