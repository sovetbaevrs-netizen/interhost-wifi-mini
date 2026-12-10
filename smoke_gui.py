"""Offline GUI smoke test. Run explicitly in a graphical session."""
import copy, tempfile, tkinter as tk, time
from pathlib import Path
from unittest.mock import patch
import mini
from test_router import FakeRouter

with tempfile.TemporaryDirectory() as tmp, patch.object(mini,'BASE',Path(tmp)), patch.object(mini,'CONFIG',Path(tmp)/'settings.json'), patch.object(mini.App,'init_tray',lambda self:None):
    root=tk.Tk(); cfg=copy.deepcopy(mini.DEFAULT);cfg['speed_auto']=False; app=mini.App(root,cfg,startup_setup=False);app.open_mini(); r=FakeRouter();r.login(); app.router=r;app.connected=True;app.accept_rows(r.devices());app.render();root.update();
    mac='AA:BB:CC:DD:EE:02';app.tree.selection_set(mac);app.buttons();assert not app.block.instate(['disabled']);app.star(mac);app.meta(mac)['name']='Тестовый телефон';app.meta(mac)['group']='Дети';app.persist();app.tab.set('Избранные');app.render();assert len(app.tree.get_children())==1;assert 'Тестовый телефон' in app.tree.item(mac)['values'][1];
    def wait():
        until=time.monotonic()+5
        while app.busy and time.monotonic()<until:root.update();time.sleep(.03)
        assert not app.busy
    app.apply([mac],False);wait();assert r.wan==0;app.apply([mac],True);wait();assert r.wan==1;app.timer_start([mac],15);wait();assert r.wan==0 and mac in app.cfg['owned'];app.cfg['timers'][mac]=time.time()-1;app.next_auto=0;app.automate();wait();assert r.wan==1 and mac not in app.cfg['owned'];
    app.cfg['dark']=True;app.theme();root.update(); assert mini.load()['devices'][mac]['name']=='Тестовый телефон';app.schedule_window();root.update();app.history();root.update();app.settings();root.update();print('GUI smoke passed; main window:',root.winfo_width(),root.winfo_height());app.closing=True;root.destroy()
