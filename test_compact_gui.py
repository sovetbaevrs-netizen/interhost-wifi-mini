"""Explicit layout regression: requires a display; run python test_compact_gui.py."""
import tkinter as tk,copy,tempfile
from pathlib import Path
from unittest.mock import patch
import mini
from test_router import FakeRouter
from router import parse_devices
def run():
 for scale in (1.0,1.333,1.667,2.0,2.667):
  for dark in (False,True):
   with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None):
    root=tk.Tk();root.tk.call('tk','scaling',scale);cfg=copy.deepcopy(mini.DEFAULT);cfg['speed_auto']=False;cfg.update(dark=dark,identify=False);a=mini.App(root,cfg,startup_setup=False);a.open_mini();r=FakeRouter();r.login();a.router=r;a.connected=True;a.status.set('Подключено • 192.168.1.1');a.accept_rows(parse_devices({'list':[{'mac':'AA:BB:CC:DD:EE:01','name':'Рабочий компьютер','ip':'192.168.31.2','authority':{'wan':1},'online':1},{'mac':'AA:BB:CC:DD:EE:02','name':'Телефон ребёнка','ip':'192.168.31.3','authority':{'wan':1},'online':1},{'mac':'AA:BB:CC:DD:EE:03','name':'Планшет','ip':'192.168.31.4','authority':{'wan':0},'online':1},{'mac':'AA:BB:CC:DD:EE:04','name':'Smart TV','ip':'192.168.31.5','authority':{'wan':1},'online':0}]},r.own_ip));a.meta('AA:BB:CC:DD:EE:02').update(group='Дети',fav=True);a.meta('AA:BB:CC:DD:EE:03').update(group='Дети',fav=True);a.render();a.tree.selection_set('AA:BB:CC:DD:EE:02');a.buttons();root.update()
    w,h=a.chrome.minimum;root.geometry(f'{w}x{h}+0+0');root.update();a.status.set('Ошибка: '+'длинная строка '*40);a.details.set('очень длинное название '*30);root.update()
    buttons=[a.block,a.allow,a.edit,a.fav,a.timer,a.qos,a.more,a.connect_btn,a.refresh_btn,*a.chrome.controls.values(),a.tab_buttons['Все'],a.tab_buttons['Дети']]
    boxes=[]
    for b in buttons:
     assert b.winfo_ismapped(),(scale,dark,b)
     x,y=b.winfo_rootx()-root.winfo_rootx(),b.winfo_rooty()-root.winfo_rooty();bw,bh=b.winfo_width(),b.winfo_height();assert 0<=x and 0<=y and x+bw<=w and y+bh<=h,(scale,dark,b,(x,y,bw,bh),(w,h));assert bw>=b.winfo_reqwidth() and bh>=b.winfo_reqheight(),(scale,dark,b,bw,bh,b.winfo_reqwidth(),b.winfo_reqheight());boxes.append((x,y,x+bw,y+bh))
    for i,(x,y,xx,yy) in enumerate(boxes):
     for X,Y,XX,YY in boxes[i+1:]:assert not (x<XX and X<xx and y<YY and Y<yy),(scale,dark,boxes)
    assert a.tree.winfo_height()>50
    print(scale,dark,'min',w,h,'list',a.tree.winfo_height())
    a.closing=True;[root.after_cancel(i) for i in root.tk.call("after","info")];a.hotkey.stop();a.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy()

if __name__=="__main__":
 run()
