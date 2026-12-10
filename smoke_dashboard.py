"""Run with a display; no router or Internet connection is made."""
import tkinter as tk,copy,tempfile
from unittest.mock import patch
from pathlib import Path
import mini
from test_dashboard import Fake
from router import parse_devices

with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None):
 root=tk.Tk();cfg=copy.deepcopy(mini.DEFAULT);cfg.update(speed_auto=False,identify=False,watch_enabled=False);app=mini.App(root,cfg,startup_setup=False);app.router=Fake(1);app.connected=True;app.accept_rows(app.router.devices());app.open_panel();panel=app.panel;root.update();panel.load_wifi(app.router.api('xqnetwork/wifi_detail_all'));panel.load_mesh(app.router.api('misystem/topo_graph'));app.monitor.history.add(cfg['host'],77.5,33.8,45.1);panel.update_speed();panel.show_over(panel.read_over(app.router));panel.show_traffic(panel.read_traffic(app.router));root.update();assert panel.over_metrics[6].get()=='25 %';assert len(panel.traffic.get_children())==1;assert 'ГБ' in str(panel.traffic.item(panel.traffic.get_children()[0],'values'));assert panel.over.cget('columns')==('group','key','value')
 assert len(panel.wt.get_children())==2
 assert len(panel.mt.get_children())==2
 assert len(panel.st.get_children())==1
 for name,page in panel.pages.items():
  panel.book.select(page);root.update();assert page.winfo_ismapped(),name
  # All visible buttons fit inside the page on standard DPI.
  def visit(w):
   for child in w.winfo_children():
    if child.winfo_ismapped() and isinstance(child,mini.ttk.Button):
     assert child.winfo_width()>=child.winfo_reqwidth(),(name,child.cget('text'))
     assert child.winfo_rooty()+child.winfo_height()<=page.winfo_rooty()+page.winfo_height(),(name,child.cget('text'))
    visit(child)
  visit(page)
 assert app.mode=='pro';app.open_mini();root.update();assert app.body.winfo_ismapped() and not panel.base.winfo_ismapped();app.open_panel();root.update();assert panel.base.winfo_ismapped() and not app.body.winfo_ismapped();print('12 dashboard pages, Wi-Fi, Mesh, speed history, mode switching: OK')
 app.closing=True;[root.after_cancel(i) for i in root.tk.call('after','info')];app.hotkey.stop();app.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy()
