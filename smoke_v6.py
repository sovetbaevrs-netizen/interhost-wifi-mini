"""Offline GUI tests: QR and unsaved Wi-Fi values, structured System view."""
import tkinter as tk,copy,tempfile,time,os
from unittest.mock import patch
from pathlib import Path
import mini
from test_dashboard import Fake
from router import RouterError
from PIL import ImageGrab

def run():
 with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None):
    root=tk.Tk();cfg=copy.deepcopy(mini.DEFAULT);cfg.update(speed_auto=False,identify=False,watch_enabled=False,auto=False);a=mini.App(root,cfg,startup_setup=False);r=Fake(1);a.router=r;a.connected=True;a.accept_rows(r.devices());p=a.panel;root.update();p.select('Wi-Fi');r.rows[0]['pwd']='TestOnly123';r.rows[1]['pwd']='********';p.load_wifi(r.api('xqnetwork/wifi_detail_all'));root.update();assert p.wifi_pwd.get()=='TestOnly123';assert p.wifi_image is not None;assert 'pwd' not in str(p.wifi_data);assert 'TestOnly123' not in str(a.cfg);p.wifi_name.set('Edited');p.wifi_pwd.set('NewPass123');p.load_wifi(r.api('xqnetwork/wifi_detail_all'));root.update();assert p.wifi_name.get()=='Edited' and p.wifi_pwd.get()=='NewPass123';p.update_wifi_qr();assert p.wifi_image is not None;assert not p.wifi_stale;r.rows[0]['ssid']='Other';p.load_wifi(r.api('xqnetwork/wifi_detail_all'));assert p.wifi_stale;p.wifi_restore();assert p.wifi_name.get()=='Other';p.wt.selection_set('2');p.wifi_select();assert not p.wifi_pwd.get() and p.wifi_image is None
    p.wt.selection_set('1');p.wifi_select();root.update();root.geometry('800x560+0+0');root.update();assert p.qr_save.winfo_ismapped();assert p.wifi_entry.winfo_ismapped();assert p.qr_save.winfo_rooty()+p.qr_save.winfo_height()<=p.pages['Wi-Fi'].winfo_rooty()+p.pages['Wi-Fi'].winfo_height();root.geometry('1120x710+0+0');root.update();
    if os.getenv('V6_PREVIEW'):ImageGrab.grab((root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height())).save('/mnt/data/network-v6-wifi-preview.png')
    p.select('Система');p.show_system({'Система':r.api('misystem/status')});root.update();assert p.system_vars['cpu'].get()=='25 %';assert p.system_vars['model'].get()=='AX3000T';assert p.sys_bars['ram']['value']==50;assert len(p.sys_table.get_children())==10
    if os.getenv('V6_PREVIEW'):ImageGrab.grab((root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height())).save('/mnt/data/network-v6-system-preview.png')
    p.clear_wifi();assert p.wifi_pwd.get()=='' and p.wifi_image is None and p.wifi_secret=={};assert root.state()=='normal';a.closing=True;[root.after_cancel(i) for i in root.tk.call('after','info')];a.hotkey.stop();a.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy();print('QR, masked password, draft preservation, stale guard, System, minimum size: OK')
if __name__=='__main__':run()
