"""Explicit GUI regression check: python test_layout_gui.py (requires display)."""
import copy,tempfile,tkinter as tk,time
from pathlib import Path
from unittest.mock import patch
import mini
from test_router import FakeRouter

def run():
 with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None):
    root=tk.Tk();cfg=copy.deepcopy(mini.DEFAULT);cfg['speed_auto']=False;cfg['identify']=False;app=mini.App(root,cfg,startup_setup=False);app.open_mini();r=FakeRouter();r.login();app.router=r;app.connected=True;app.accept_rows(r.devices());app.render();root.update()
    for w,h in [(460,550),(430,480)]:
        root.geometry(f'{w}x{h}+100+100');root.update()
        for btn in (app.block,app.allow,app.edit,app.timer,app.fav,app.qos):
            assert btn.winfo_ismapped() and btn.winfo_rooty()+btn.winfo_height()<=root.winfo_rooty()+root.winfo_height(),btn
        assert app.tree.winfo_height()>45
    mac='AA:BB:CC:DD:EE:02';app.meta(mac)['group']='Дети';app.select_tab('Дети');assert list(app.tree.get_children())==[mac];app.select_tab('Все');assert len(app.tree.get_children())==3
    app.cfg['groups'].append('Школа');app.rebuild_tabs();assert 'Школа' in app.tab_buttons;app.select_tab('Школа');assert not app.tree.get_children();app.select_tab('Все')
    root.update();before=root.geometry();app.chrome.controls['max'].invoke();root.update();assert root.winfo_width()==root.winfo_screenwidth();app.chrome.controls['max'].invoke();root.update();assert root.geometry()==before
    app.tree.selection_set(mac);app.tree.focus_force();root.update();app.tree.event_generate('<F2>');root.update();dialogs=[x for x in root.winfo_children() if isinstance(x,tk.Toplevel)];assert len(dialogs)==1
    dialog=dialogs[0];assert abs((dialog.winfo_rootx()+dialog.winfo_width()/2)-root.winfo_screenwidth()/2)<5;assert abs((dialog.winfo_rooty()+dialog.winfo_height()/2)-root.winfo_screenheight()/2)<5;dialog.destroy();root.update()
    app.tree.focus_force();root.update();app.tree.event_generate('<Control-d>');root.update();assert app.meta(mac)['fav']
    app.accept_name((app.router.host,mac,'192.168.31.3'),app.identity_epoch,('MyPhone','DNS роутера'));assert not app.meta(mac).get('detected_name')
    app.qos_result({'code':0,'on':1},None);root.update();q=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel)];assert len(q)==1;q[0].destroy();root.update();assert app.connected and not r.writes
    app.closing=True;app.hotkey.stop();app.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy()
    print('GUI: minimum layout, footer, tabs, maximize/restore, centered dialogs, F2/Ctrl+D, QoS read-only passed')
if __name__=='__main__':run()
