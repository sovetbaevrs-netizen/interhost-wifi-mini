"""Offline GUI regression test: first start, gateway discovery, modal and tray behavior."""
import copy, tempfile, tkinter as tk, time
from pathlib import Path
from unittest.mock import patch
import mini
from tkinter import ttk


def wait(root, predicate, seconds=4):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update()
        if predicate(): return
        time.sleep(.02)
    raise AssertionError('GUI wait timed out')


def children(w, kind):
    return [c for child in w.winfo_children() for c in ([child] if isinstance(child,kind) else [])+children(child,kind)]


def run():
    with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None),patch.object(mini.App,'update_tray',lambda self:None),patch.object(mini,'gateways',return_value=['192.168.1.254']):
        root=tk.Tk();cfg=copy.deepcopy(mini.DEFAULT);cfg.update(speed_auto=False,identify=False,watch_enabled=False,auto=False);app=mini.App(root,cfg)
        wait(root,lambda:app.connection_window is not None and app.connection_window.winfo_viewable())
        w=app.connection_window;ip=children(w,ttk.Combobox)[0];wait(root,lambda:ip.get()=='192.168.1.254');assert w.title()=='Настройка роутера';assert root.state()=='normal';assert app.mode=='pro'
        # Loss of focus and explicit hide while modal must not hide the panel.
        assert not root.bind('<Unmap>')
        app.tray=object();root.event_generate('<FocusOut>');app.hide();app.toggle_window();root.update();assert root.state()=='normal' and w.winfo_viewable(),(root.state(),w.winfo_viewable(),root.grab_current());assert root.grab_current()==w
        app.connect_dialog();assert app.connection_window is w
        next(b for b in children(w,ttk.Button) if b.cget('text')=='Позже').invoke();root.update();assert root.state()=='normal' and not w.winfo_exists()
        # Tab changes and interaction with a separate window never hide the panel.
        other=tk.Toplevel(root);other.title('Other window');other.update();other.focus_force();root.update();assert root.state()=='normal';other.destroy()
        for name in ('Wi-Fi','Mesh','Трафик','Обзор'):
            app.panel.select(name);root.update();assert root.state()=='normal'
        # Explicit close or tray shortcut still works.
        app.hide();root.update();assert root.state()=='withdrawn';app.show();root.update();assert root.state()=='normal'
        app.tray=None;app.closing=True;[root.after_cancel(i) for i in root.tk.call('after','info')];app.hotkey.stop();app.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy()
        print('First start, automatic gateway, focus changes, modal protection, tabs, explicit tray: OK')
    # Remembered credentials should connect without showing setup on a normal launch.
    with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None),patch.object(mini,'credential',return_value='test-only'),patch.object(mini.App,'connect',autospec=True) as conn:
        root=tk.Tk();cfg=copy.deepcopy(mini.DEFAULT);cfg.update(remember=True,speed_auto=False,watch_enabled=False);app=mini.App(root,cfg);wait(root,lambda:conn.called);conn.assert_called_once_with(app,cfg['host'],'test-only');assert app.connection_window is None and root.state()=='normal';app.closing=True;[root.after_cancel(i) for i in root.tk.call('after','info')];app.hotkey.stop();app.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy();print('Saved credential startup: OK')

if __name__=='__main__':run()
