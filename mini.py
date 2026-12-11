import json, os, sys, time, queue, threading, subprocess, copy, logging, math, webbrowser
import network_v6 as v6
from notify_v6 import Notifier
from pathlib import Path
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from router import Router, RouterError, local_address, MAC_RE
from automation import plan, manual_confirm, target, minute
from modern_ui import Chrome, Dialog, center, round_window, rounded_styles, input_styles, GlobalHotkey, message, integer_dialog
from identity import resolve_name, quality, local_ipv4
from speed_monitor import History, Monitor
import device_types as dt
from device_editor import open_card
from keyboard_tools import install_shortcuts
import professional_core as pc
from dashboard import Dashboard
from telemetry import LiveHistory
from traffic_history import TrafficHistory
import network71 as n71
from smart_tools import Watchdog, health_text
from discovery import gateways, valid_hosts, switch_profile
from concurrent.futures import ThreadPoolExecutor

NAME='INTERHOST Network Pro'; VERSION='7.1'; GROUPS=['Без группы','Дети','Взрослые','Телевизоры','Гости']
BASE=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'INTERHOST'/'WiFiMini'
CONFIG=BASE/'settings.json'; SERVICE='INTERHOST.WiFiMini'; RUN_KEY=r'Software\Microsoft\Windows\CurrentVersion\Run'
DEFAULT={'traffic_days':30,'availability_targets':[],'traffic_limits':[],'auto_reports':False,'traffic_recording':True,'guard_quarantine':False,'event_rules':[],'check_updates':False,'pin_lock':{},'oui':{},'watch_enabled':True,'watch_notify':True,'watch_minutes':5,'watch_low_speed':10,'rate_unit':'bit/s','profiles':{},'speed_auto':True,'speed_engine':'auto','speed_servers':{},'client_columns':[],'auth_mode':'auto','allow_local_cert':False,'host':'192.168.1.1','remember':False,'autostart':False,'top':False,'dark':True,'notify':True,'auto':True,'identify':True,'devices':{},'rules':[],'timers':{},'owned':{},'skip':{},'history':[],'groups':GROUPS}

def save(cfg):
    BASE.mkdir(parents=True,exist_ok=True); temp=CONFIG.with_suffix('.tmp'); temp.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8'); os.replace(temp,CONFIG)

def load():
    cfg=copy.deepcopy(DEFAULT)
    if CONFIG.exists():
        data=json.loads(CONFIG.read_text(encoding='utf-8'))
        if not isinstance(data,dict): raise ValueError('Некорректный файл настроек')
        cfg.update(data)
    return cfg

def credential(host,pwd=None,delete=False):
    if os.name!='nt': raise RuntimeError('Хранилище Windows доступно только в Windows')
    from keyring.backends.Windows import WinVaultKeyring
    k=WinVaultKeyring()
    if delete:
        if k.get_password(SERVICE,host) is not None: k.delete_password(SERVICE,host)
    elif pwd is not None: k.set_password(SERVICE,host,pwd)
    else: return k.get_password(SERVICE,host)

def startup(enable):
    if os.name!='nt': raise RuntimeError('Автозапуск доступен только в Windows')
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,RUN_KEY) as k:
        if enable:
            if getattr(sys,'frozen',False): cmd=[sys.executable,'--tray']
            else:
                exe=Path(sys.executable); w=exe.with_name('pythonw.exe'); cmd=[str(w if w.exists() else exe),str(Path(__file__).resolve()),'--tray']
            winreg.SetValueEx(k,'INTERHOSTWiFiMini',0,winreg.REG_SZ,subprocess.list2cmdline(cmd))
        else:
            try: winreg.DeleteValue(k,'INTERHOSTWiFiMini')
            except FileNotFoundError: pass

def icon_image():
    from PIL import Image, ImageDraw
    im=Image.new('RGBA',(64,64),(0,0,0,0)); d=ImageDraw.Draw(im); d.rounded_rectangle((2,2,62,62),radius=13,fill='#016660');
    for box in [(10,12,54,52),(17,21,47,49),(24,30,40,46)]: d.arc(box,215,325,fill='white',width=4)
    d.ellipse((29,43,35,49),fill='white'); return im

def speed_text(data,unit='bit/s'):
    try:
        v=[float(data[x]) for x in ('downspeed','upspeed')]
        if not all(math.isfinite(n) and n>=0 for n in v): return 'Скорость: н/д'
        # misystem/status WAN fields are documented as bit/s; firmware may vary.
        return f'WAN ↓ {v[0]*(8 if unit=='B/s' else 1)/1e6:.2f}  ↑ {v[1]*(8 if unit=='B/s' else 1)/1e6:.2f} Мбит/с (API)'
    except (KeyError,TypeError,ValueError): return 'Скорость: н/д'

class App:
    def __init__(self,root,cfg,*,startup_setup=True):
        self.root=root; self.cfg=cfg; self.router=None; self.rows=[]; self.busy=False; self.connected=False; self.last=0; self.next_auto=0; self.events=queue.Queue(); self.results=queue.Queue(); self.tray=None; self.seen_session=False; self.online_seen=set(); self.retry_at=0; self.retry_login=None; self.closing=False; self.connection_window=None; self.startup_pending=startup_setup
        self.panel=None;self.panel_callback=None;self.monitor=Monitor(History(BASE/'speed.sqlite3'),lambda host,msg:self.events.put(lambda:self.speed_done(host,msg)));self.speed_last_prune=0;BASE.mkdir(parents=True,exist_ok=True);self.live_history=LiveHistory(BASE/'live.sqlite3');self.traffic_history=TrafficHistory(BASE/'traffic.sqlite3',cfg.get('traffic_days',30));self.availability=n71.Availability(BASE/'availability.sqlite3');self.n71_due=0;self.n71_busy=False;self.n71_state={};self.n71_quota_due=0;self.n71_quota_busy=False;self.n71_quota_state={};self.n71_report_due=0;self.n71_report_busy=False;self.traffic_due=0;self.traffic_record_error='';self.watchdog=Watchdog(BASE/'watch.sqlite3',lambda host,v:self.events.put(lambda:self.watch_done(host,v)));self.watch_outages={};self.watch_alerted=set();self.recovery_since={};self.recovery_sample={};self.notifier=Notifier();self.telegram_token='';self.telegram_chat='';self.last_backup=0;self.rule_cooldowns={}
        root.title(NAME+' '+VERSION); root.geometry('390x480'); root.minsize(360,390); root.protocol('WM_DELETE_WINDOW',self.hide); root.withdraw(); self.identity_pool=ThreadPoolExecutor(max_workers=3,thread_name_prefix='identity'); self.identity_pending=set(); self.identity_cache={}; self.identity_host=cfg['host']; self.identity_epoch=0
        try: root.iconphoto(True,self._tk_icon())
        except Exception: pass
        self.search=tk.StringVar(); self.tab=tk.StringVar(value='Все'); self.group=tk.StringVar(value='Все группы'); self.status=tk.StringVar(value='Не подключено'); self.summary=tk.StringVar(value=''); self.speed=tk.StringVar(value='Скорость: н/д'); self.details=tk.StringVar(value='Выберите устройство'); self.style=ttk.Style(root); self.style.theme_use('clam'); self.style.configure('.',font=('Segoe UI',9)); self.style.configure('Treeview',rowheight=38); self.style.configure('TButton',padding=(9,6))
        self.chrome=Chrome(root,'WiFi Mini  /  INTERHOST',self.hide,minimum=(360,390),main=True,settings=self.settings,managed=os.name=='nt')
        self.chrome.controls['min'].configure(command=self.hide)
        body=ttk.Frame(root,padding=(8,6));body.pack(fill='both',expand=True);self.body=body
        # Fixed command dock, elastic device list. Grid cells never overlap.
        bottom=ttk.Frame(body,style='Dock.TFrame',padding=(6,5));bottom.pack(side='bottom',fill='x');self.dock=bottom
        self.detail_label=ttk.Label(bottom,textvariable=self.details,style='Dock.TLabel',width=1,anchor='w');self.detail_label.pack(fill='x',pady=(0,4));self.detail_label.bind('<Button-1>',lambda e:self.edit_device())
        primary=ttk.Frame(bottom,style='Dock.TFrame');primary.pack(fill='x');self.primary=primary
        self.block=ttk.Button(primary,text='Отключить',style='Danger.TButton',command=lambda:self.manual_selected(False));self.allow=ttk.Button(primary,text='Включить',style='Green.TButton',command=lambda:self.manual_selected(True))
        for i,btn in enumerate((self.block,self.allow)):
            primary.columnconfigure(i,weight=1,uniform='primary');btn.grid(row=0,column=i,sticky='ew',padx=(0,3) if i==0 else (3,0))
        tools=ttk.Frame(bottom,style='Dock.TFrame');tools.pack(fill='x',pady=(4,0));self.tools=tools
        self.edit=ttk.Button(tools,text='Имя',command=self.edit_device);self.fav=ttk.Button(tools,text='★',command=self.toggle_fav);self.timer=ttk.Button(tools,text='Таймер',command=self.timer_menu);self.qos=ttk.Button(tools,text='QoS',command=self.qos_check);self.more=ttk.Button(tools,text='⋯',command=self.more_menu)
        for i,btn in enumerate((self.edit,self.fav,self.timer,self.qos,self.more)):
            tools.columnconfigure(i,weight=1,uniform='tools');btn.grid(row=0,column=i,sticky='ew',padx=(0,2) if i<4 else 0)
        # One compact connection row. Long errors are clipped visually, but available by clicking.
        top=ttk.Frame(body);top.pack(fill='x');self.top_row=top;top.columnconfigure(1,weight=1)
        self.signal=tk.Canvas(top,width=18,height=22,highlightthickness=0,borderwidth=0);self.signal.grid(row=0,column=0,padx=(0,3));self.signal.bind('<Button-1>',lambda e:self.show_status())
        self.status_label=ttk.Label(top,textvariable=self.status,width=1,style='Status.TLabel',cursor='hand2');self.status_label.grid(row=0,column=1,sticky='ew',padx=(0,4));self.status_label.bind('<Button-1>',lambda e:self.show_status())
        self.connect_btn=ttk.Button(top,text='Подключить',command=self.connect_dialog,style='Accent.TButton');self.connect_btn.grid(row=0,column=2,padx=(0,3));self.refresh_btn=ttk.Button(top,text='↻',width=2,command=self.refresh);self.refresh_btn.grid(row=0,column=3)
        telemetry=ttk.Frame(body);telemetry.pack(fill='x',pady=(2,4));telemetry.columnconfigure(0,weight=1);self.metrics=[tk.StringVar(value='—') for _ in range(3)];self.short_summary=tk.StringVar(value='—')
        ttk.Label(telemetry,textvariable=self.short_summary,style='Muted.TLabel',width=1).grid(row=0,column=0,sticky='ew');ttk.Button(telemetry,text='Панель',command=self.open_panel).grid(row=0,column=1)
        # Fixed first two tabs and a horizontal viewport for all other groups.
        tabs=ttk.Frame(body);tabs.pack(fill='x',pady=(0,4));self.tab_buttons={};self.tabs=tabs
        for t in ('Все','Дети'):
            btn=ttk.Button(tabs,text=t,command=lambda t=t:self.select_tab(t));btn.pack(side='left',padx=(0,3));self.tab_buttons[t]=btn
        self.extra_tabs=ttk.Frame(tabs);self.extra_tabs.pack(side='left',fill='x',expand=True)
        self.tab_canvas=tk.Canvas(self.extra_tabs,width=48,height=25,highlightthickness=0,borderwidth=0);self.tab_canvas.pack(side='left',fill='x',expand=True)
        self.tab_inner=ttk.Frame(self.tab_canvas);self.tab_canvas.create_window(0,0,anchor='nw',window=self.tab_inner);self.tab_inner.bind('<Configure>',lambda e:self.tab_canvas.configure(scrollregion=self.tab_canvas.bbox('all')))
        ttk.Button(self.extra_tabs,text='‹',width=1,command=lambda:self.tab_canvas.xview_scroll(-2,'units')).pack(side='left');ttk.Button(self.extra_tabs,text='›',width=1,command=lambda:self.tab_canvas.xview_scroll(2,'units')).pack(side='left')
        ttk.Button(tabs,text='▾',width=2,command=self.group_picker).pack(side='right',padx=(3,0));self.rebuild_tabs()
        filt=ttk.Frame(body);filt.pack(fill='x',pady=(0,5));filt.columnconfigure(1,weight=1);ttk.Label(filt,text='⌕',style='Muted.TLabel').grid(row=0,column=0,padx=(2,5));self.search_entry=ttk.Entry(filt,textvariable=self.search,width=1);self.search_entry.grid(row=0,column=1,sticky='ew');ttk.Button(filt,text='×',width=2,command=lambda:self.search.set('')).grid(row=0,column=2,padx=(3,0));self.search.trace_add('write',lambda *a:self.render())
        frame=ttk.Frame(body,style='Card.TFrame',padding=1);frame.pack(fill='both',expand=True,pady=(0,5));self.tree=ttk.Treeview(frame,columns=('star','name','state'),show='headings',selectmode='browse',height=3)
        for c,label,w in [('star','★',26),('name','Устройство',145),('state','Доступ',90)]:self.tree.heading(c,text=label);self.tree.column(c,width=w,minwidth=w if c!='name' else 60,stretch=c=='name',anchor='w' if c=='name' else 'center')
        sb=ttk.Scrollbar(frame,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');self.tree.pack(fill='both',expand=True);self.tree.bind('<<TreeviewSelect>>',lambda e:self.buttons());self.tree.bind('<Double-1>',lambda e:self.edit_device());self.tree.bind('<Button-3>',self.context);self.tree.bind('<Button-1>',self.star_click,add='+')
        foot=ttk.Frame(body);foot.pack(side='bottom',fill='x',before=bottom,pady=(0,3));ttk.Label(foot,text='F1 помощь · F5 обновить',style='Muted.TLabel').pack(side='left');self.chrome.add_grip(foot)
        self.status.trace_add('write',lambda *a:self.draw_signal());self.theme();self.render();self.init_tray();self.setup_keys();self.check_release_startup();root.update_idletasks();self.fit_minimum();center(root,(max(390,self.chrome.minimum[0]),max(480,self.chrome.minimum[1])));root.deiconify();round_window(root,cfg['dark']);root.after(100,self.poll);root.after(1000,self.tick)
        self.mode='mini';self.open_panel()
        # A normal launch always opens the panel. Only explicit --tray autostart
        # with stored credentials can start hidden; setup must remain visible.
        if startup_setup:root.after_idle(self.startup_connection)
        if cfg.get('telegram_enabled') and os.name=='nt':
            try:self.telegram_token=credential('telegram-bot') or '';self.telegram_chat=cfg.get('telegram_chat','')
            except Exception:pass
    def check_release_startup(self):
        if not self.cfg.get('check_updates',False):return
        def worker():
            try:tag,url=pc.latest_release();newer=pc.version_tuple(tag)>pc.version_tuple(VERSION)
            except Exception:return
            if newer:self.events.put(lambda:self.log('Доступно обновление '+tag+' • раздел Network Pro / Проверка обновлений'))
        threading.Thread(target=worker,daemon=True).start()
    def startup_connection(self):
        if self.closing or not self.startup_pending or self.connected:return
        pwd=None
        if self.cfg['remember']:
            try:pwd=credential(self.cfg['host'])
            except Exception:self.status.set('Хранилище пароля недоступно')
        if pwd:
            if '--tray' in sys.argv and self.tray:self.root.withdraw()
            self.connect(self.cfg['host'],pwd)
        else:
            self.show();self.connect_dialog(initial=True)
    def _tk_icon(self):
        from PIL import ImageTk
        self.icon_ref=ImageTk.PhotoImage(icon_image()); return self.icon_ref
    def persist(self):
        try: save(self.cfg); return True
        except OSError as e: self.status.set('Не удалось сохранить настройки'); logging.exception('save'); return False
    def log(self,msg):
        self.cfg['history'].append(datetime.now().strftime('%d.%m.%Y %H:%M:%S')+'  '+msg); self.cfg['history']=self.cfg['history'][-1000:]; self.persist()
    def meta(self,mac): return self.cfg['devices'].setdefault(mac,{})
    def name(self,d):
        m=self.cfg['devices'].get(d.mac,{})
        return m.get('name') or (m.get('detected_name') if (quality(d.name)<=1 or d.name_source=='Не определено') and m.get('detected_host')==self.cfg['host'] else '') or d.name
    def name_origin(self,d):
        m=self.cfg['devices'].get(d.mac,{})
        if m.get('name'):return 'Своё имя'
        if (quality(d.name)<=1 or d.name_source=='Не определено') and m.get('detected_name') and m.get('detected_host')==self.cfg['host']:return m.get('detected_source','Локальная сеть')
        return d.name_source
    def discover_names(self):
        if not self.cfg.get('identify',True) or not self.router:return
        host=self.router.host
        if host!=self.identity_host:
            self.identity_host=host;self.identity_cache.clear();self.identity_epoch+=1
        for d in self.rows:
            if len(self.identity_pending)>=12:break
            if d.online is not True or (quality(d.name)>1 and d.name_source!='Не определено'):continue
            if self.meta(d.mac).get('name'):continue
            ip=next((a for a in d.ips if local_ipv4(a)),None)
            if not ip:continue
            key=(host,d.mac,ip);now=time.monotonic()
            if key in self.identity_pending or now-self.identity_cache.get(key,-10000)<300:continue
            self.identity_pending.add(key);self.identity_cache[key]=now;epoch=self.identity_epoch
            future=self.identity_pool.submit(resolve_name,ip,host)
            def completed(f,key=key,epoch=epoch):
                try:result=f.result()
                except Exception:result=('','')
                self.events.put(lambda:self.accept_name(key,epoch,result))
            future.add_done_callback(completed)
    def accept_name(self,key,epoch,result):
        self.identity_pending.discard(key)
        host,mac,ip=key;name,source=result
        if self.closing or epoch!=self.identity_epoch or not self.router or host!=self.router.host or not self.cfg.get('identify',True):return
        if name and any(d.mac==mac and ip in d.ips and d.online is True for d in self.rows):
            self.meta(mac).update(detected_name=name,detected_source=source,detected_host=host);self.persist();self.render()
    def dialog(self,parent=None):
        return Dialog(parent or self.root,self.cfg['dark'])
    def warn(self,title,text,parent=None):return message(parent or self.root,self.cfg['dark'],title,text,'warning')
    def error(self,title,text,parent=None):return message(parent or self.root,self.cfg['dark'],title,text,'error')
    def confirm(self,title,text,parent=None):return message(parent or self.root,self.cfg['dark'],title,text,'question')
    def ask_integer(self,title,text,minvalue=1,maxvalue=1440,parent=None):return integer_dialog(parent or self.root,self.cfg['dark'],title,text,minvalue,maxvalue)
    def setup_keys(self):
        def key(fn,seq):
            def invoke(event):
                if event.widget.winfo_toplevel()!=self.root or self.root.grab_current():return
                if getattr(self,'mode','mini')=='pro' and seq not in ('<Control-p>','<F1>','<F5>','<Control-h>'):
                    selected=self.panel.ct.selection() if self.panel.book.tab(self.panel.book.select(),'text')=='Устройства' else ()
                    self.open_mini();self.tree.selection_remove(*self.tree.selection())
                    if selected:
                        self.search.set('');self.select_tab('Все')
                        if self.tree.exists(selected[0]):self.tree.selection_set(selected[0])
                fn();return 'break'
            return invoke
        for seq,fn in [('<Control-p>',self.toggle_panel),('<F9>',self.qos_check),('<Control-1>',lambda:self.select_tab('Все')),('<Control-2>',lambda:self.select_tab('Дети')),('<F1>',self.hotkey_help),('<F2>',self.edit_device),('<F5>',self.refresh),('<Control-d>',self.toggle_fav),('<Control-t>',self.timer_menu),('<Control-h>',self.hide),('<Control-b>',lambda:self.key_change(False)),('<Control-u>',lambda:self.key_change(True)),('<F7>',lambda:self.key_change(False)),('<F8>',lambda:self.key_change(True))]:
            self.root.bind(seq,key(fn,seq),add='+')
        install_shortcuts(self.root,self.focus_search)
        self.hotkey=GlobalHotkey(self.events,self.toggle_window)
    def focus_search(self):
        if getattr(self,'mode','mini')=='pro' and self.panel and self.panel.exists():
            self.panel.focus_search()
        else:
            self.search_entry.focus_set();self.search_entry.selection_range(0,'end')
    def key_change(self,enable):
        d=self.selected()
        if not d or not self.connected or self.busy or (not enable and not self.safe_block(d)):return
        if not enable and not self.confirm(NAME,'Отключить интернет: '+self.name(d)+'?',parent=self.root):return
        self.apply([d.mac],enable)
    def toggle_window(self):
        if self.root.grab_current():self.show();return
        if self.root.state() in ('withdrawn','iconic'):self.show()
        else:self.hide()
    def hotkey_help(self):
        w=self.dialog();w.title('Горячие клавиши');w.transient(self.root);w.grab_set();f=ttk.Frame(w,padding=20);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Быстрое управление',font=('Segoe UI',16,'bold')).pack(anchor='w',pady=(0,10))
        for a,b in [('Ctrl + Alt + W','Открыть / скрыть из любой программы'),('F5','Обновить устройства'),('F2','Переименовать'),('Ctrl + F','Поиск в текущем разделе'),('Ctrl + C / V / A','Копировать / вставить / выделить текст'),('Ctrl + D','Избранное'),('Ctrl + B / F7','Отключить с подтверждением'),('Ctrl + U / F8','Включить интернет'),('Ctrl + T','Таймер'),('F9','Диагностика QoS'),('Ctrl + 1 / 2','Все / Дети'),('Ctrl + P','Панель роутера'),('Ctrl + H','В трей'),('Esc','Закрыть диалог')]:
            line=ttk.Frame(f);line.pack(fill='x',pady=3);ttk.Label(line,text=a,width=16,font=('Segoe UI',10,'bold')).pack(side='left');ttk.Label(line,text=b).pack(side='left')
        ttk.Label(f,text='Глобальная клавиша: '+('активна' if self.hotkey.active else 'не зарегистрирована / недоступна'),style='Muted.TLabel').pack(anchor='w',pady=8);ttk.Button(f,text='Закрыть',style='Accent.TButton',command=w.destroy).pack(fill='x')
    def protected(self,d): return d.protected or self.cfg['devices'].get(d.mac,{}).get('protected',False)
    def safe_block(self,d): return self.router and self.router.own_ip and any(self.router.own_ip in r.ips for r in self.rows) and not self.protected(d) and not dt.infrastructure(d,self.panel.nodes if self.panel and self.panel.exists() else ()) and self.meta(d.mac).get('device_type')!=dt.INFRA
    def selected(self):
        sel=self.tree.selection(); return next((d for d in self.rows if sel and d.mac==sel[0]),None)
    def fit_minimum(self):
        self.root.update_idletasks()
        if getattr(self,'mode','mini')=='pro':return
        # Derive the minimum from actual font/DPI geometry, not a fixed Windows pixel assumption.
        width=max(360,self.body.winfo_reqwidth()+4,sum(b.winfo_reqwidth() for b in self.chrome.controls.values())+95)
        height=max(390,self.body.winfo_reqheight()+self.chrome.bar.winfo_reqheight()+4)
        self.chrome.minimum=(width,height);self.root.minsize(width,height)
    def show_status(self):
        message(self.root,self.cfg['dark'],'Состояние сети',self.status.get()+'\n'+self.speed.get()+'\n'+self.summary.get(),'info')
    def draw_signal(self):
        dark=self.cfg['dark'];bg='#101C20' if dark else '#F3F6F5';self.signal.configure(bg=bg);self.signal.delete('all');color='#37BFA5' if self.connected else '#D5A347' if self.busy else '#849296'
        for i,h in enumerate((5,9,13)):
            self.signal.create_rectangle(1+i*5,18-h,4+i*5,18,fill=color,outline='')
    def group_picker(self):
        self.popup([(t,lambda t=t:self.select_tab(t)) for t in self.tab_buttons])
    def more_menu(self):
        self.popup([('Панель роутера',self.open_panel),('Действия группы',self.group_menu),('Режимы',self.modes),('Расписание',self.schedule_window),('История',self.history),(None,None),('Настройки',self.settings),('Горячие клавиши',self.hotkey_help),('В трей',self.hide),('Выход',self.quit)])
    def open_panel(self):
        if self.active_dialog() is not None:self.show();return
        if getattr(self,'mode','mini')=='mini':
            self.mini_geometry=self.root.geometry();self.body.pack_forget();self.chrome.normal=None;self.chrome.controls['max'].configure(text='□')
        if not self.panel or not self.panel.exists():self.panel=Dashboard(self,embedded=True)
        self.mode='pro';self.panel.base.pack(fill='both',expand=True);self.chrome.title.configure(text='NETWORK PRO  /  INTERHOST');self.root.minsize(800,560);self.chrome.minimum=(800,560);center(self.root,(min(1120,self.root.winfo_screenwidth()),min(710,self.root.winfo_screenheight())));self.show();self.panel.refresh_plan.select(self.panel.current_page(),time.monotonic(),True)
    def open_mini(self):
        if self.active_dialog() is not None:self.show();return
        if getattr(self,'mode','mini')=='mini':return
        self.panel.base.pack_forget();self.body.pack(fill='both',expand=True);self.mode='mini';self.chrome.normal=None;self.chrome.controls['max'].configure(text='□');self.chrome.title.configure(text='WiFi Mini  /  INTERHOST');self.fit_minimum();center(self.root,(max(390,self.chrome.minimum[0]),max(480,self.chrome.minimum[1])));self.show()
    def toggle_panel(self):
        if self.mode=='pro':self.open_mini()
        else:self.open_panel()
    def watch_done(self,host,v):
        if host!=self.cfg['host']:return
        failed=not all(v);now=time.monotonic()
        if failed:
            since=self.watch_outages.setdefault(host,now)
            if host not in self.watch_alerted and now-since>=self.cfg.get('watch_minutes',5)*60:
                self.watch_alerted.add(host);self.emit_rule_event('outage',health_text(v));self.log('Сбой связи: '+health_text(v));self.telegram('Сбой связи: '+health_text(v),'outage')
                if self.tray and self.cfg.get('watch_notify',True):
                    try:self.tray.notify(health_text(v),NAME)
                    except Exception:pass
        else:
            self.watch_outages.pop(host,None)
            if host in self.watch_alerted:
                self.watch_alerted.discard(host);self.log('Связь восстановлена');self.telegram('Связь восстановлена','restore')
                if self.tray and self.cfg.get('watch_notify',True):
                    try:self.tray.notify('Связь восстановлена',NAME)
                    except Exception:pass
        if tuple(v)==(1,0,0):
            if now-self.recovery_sample.get(host,-1e9)>150:self.recovery_since[host]=now
            self.recovery_since.setdefault(host,now)
        else:self.recovery_since.pop(host,None)
        self.recovery_sample[host]=now
        # Default disabled; persisted 24h rate limit; don't touch an active session or protected schedule.
        enabled=self.cfg.get('recovery_hosts',{}).get(host,False);last=self.cfg.get('recovery_last',{}).get(host,0)
        if v6.recovery_allowed(v,now-self.recovery_since.get(host,now),last,time.time(),enabled,not self.connected or self.busy or bool(self.cfg.get('owned') or self.cfg.get('timers'))):
            if self.panel and self.panel.exists():
                self.cfg.setdefault('recovery_last',{})[host]=time.time()
                if self.persist():
                    self.log('Автовосстановление: запрос перезагрузки (не более 1/24 ч)');self.panel.work(lambda r:r.api('xqsystem/reboot'),lambda d:self.log('Автовосстановление: команда принята'),automatic=True,page='recovery',generation=-1)
        if self.panel and self.panel.exists() and self.panel.current_page()=='Обзор':self.panel.render_over()
    def telegram(self,text,category):
        if self.cfg.get('telegram_enabled') and self.telegram_token and self.telegram_chat:self.notifier.queue(self.telegram_token,self.telegram_chat,NAME+' • '+self.cfg['host']+'\n'+text,category)
    def emit_rule_event(self,event,text,device=None,value=None):
        host=self.cfg['host'];category=dt.classify(device,self.meta(device.mac),self.name(device),self.panel.nodes if self.panel and self.panel.exists() else ())[0] if device else ''
        now=time.monotonic()
        for rule in self.cfg.get('event_rules',[]):
            if not pc.event_matches(rule,event,category,value):continue
            action=rule['action'];key=(host,rule.get('id'),device.mac if device else '')
            interval=900 if action=='retest' else 60
            if now-self.rule_cooldowns.get(key,-1e9)<interval:continue
            self.rule_cooldowns[key]=now;msg='Автоматизация: '+text
            if action=='log':self.log(msg)
            elif action=='telegram':self.telegram(msg,'rule-'+str(rule.get('id')))
            elif action=='retest':
                def again(host=host,rule_id=rule.get('id')):
                    if not self.closing and self.connected and self.cfg['host']==host and any(r.get('id')==rule_id and r.get('enabled',True) for r in self.cfg.get('event_rules',[])):
                        mode=self.cfg.get('speed_engine','auto');self.monitor.start(host,mode,self.cfg.get('speed_servers',{}).get(mode,''))
                self.root.after(60000,again)
    def speed_done(self,host,msg):
        if host==self.cfg['host']:
            if self.panel and self.panel.exists():self.panel.update_speed()
            try:
                latest=self.monitor.history.rows(host)[0];threshold=float(self.cfg.get('watch_low_speed',10))
                if latest[1] is not None and not latest[4]:self.emit_rule_event('low','Скорость '+str(latest[1])+' Мбит/с',value=latest[1])
                if threshold>0 and latest[1] is not None and latest[1]<threshold:
                    self.log('Низкая скорость загрузки: '+str(latest[1])+' Мбит/с');self.telegram('Низкая скорость загрузки: '+str(latest[1])+' Мбит/с','speed')
                    if self.tray and self.cfg.get('watch_notify',True):self.tray.notify('Низкая скорость: '+str(latest[1])+' Мбит/с',NAME)
            except Exception:logging.exception('speed notification')
    def theme(self):
        dark=self.cfg['dark']; bg='#101C20' if dark else '#F3F6F5'; fg='#E8F3F1' if dark else '#172C31'; field='#18292D' if dark else '#FFFFFF'; muted='#A5B9BB' if dark else '#52696E'; border='#304247' if dark else '#DCE5E4'; dock='#1B3034' if dark else '#E4ECEA'
        self.root.configure(bg=bg);self.root.attributes('-topmost',self.cfg['top']);st=self.style;round_window(self.root,dark)
        st.configure('.',background=bg,foreground=fg,fieldbackground=field,bordercolor=border,lightcolor=border,darkcolor=border,font=('Segoe UI',9))
        st.configure('Card.TFrame',background=field);st.configure('Card.TLabel',background=field,foreground=fg);st.configure('MutedCard.TLabel',background=field,foreground=muted);st.configure('Muted.TLabel',foreground=muted,font=('Segoe UI',8));st.configure('Dock.TFrame',background=dock);st.configure('Dock.TLabel',background=dock,foreground=muted,font=('Segoe UI',8));st.configure('Status.TLabel',foreground=fg,font=('Segoe UI',9,'bold'))
        st.configure('Treeview',background=field,fieldbackground=field,foreground=fg,rowheight=max(26,int(self.root.tk.call('tk','scaling')*19)),borderwidth=0);st.configure('Treeview.Heading',background=bg,foreground=muted,font=('Segoe UI',8,'bold'),padding=(3,2));st.map('Treeview',background=[('selected','#016660')],foreground=[('selected','white')])
        st.configure('TButton',background=field,foreground=fg,borderwidth=0,padding=(5,3));st.map('TButton',background=[('active',border)],foreground=[('disabled',muted)])
        for name,color,hover in [('Accent','#016660','#087B70'),('Green','#168806','#117609'),('Danger','#A83935','#8F2825')]:
            st.configure(name+'.TButton',background=color,foreground='white',borderwidth=0,padding=(5,3),font=('Segoe UI',9,'bold'));st.map(name+'.TButton',background=[('disabled',border),('active',hover)],foreground=[('disabled',muted)])
        st.configure('TNotebook',background=bg,borderwidth=0);st.configure('TNotebook.Tab',background=field,foreground=fg,padding=(7,4));st.map('TNotebook.Tab',background=[('selected','#016660'),('active',border)],foreground=[('selected','white')]);st.configure('Horizontal.TProgressbar',troughcolor=border,background='#168F82',bordercolor=border,lightcolor='#168F82',darkcolor='#168F82');
        rounded_styles(self.root,st,dark)
        input_styles(self.root,st,dark)
        self.tab_canvas.configure(bg=bg);self.tab_canvas.configure(height=max(25,self.tab_inner.winfo_reqheight()+2));self.draw_signal()
        self.tree.tag_configure('blocked',foreground='#FFAAA3' if dark else '#A83935');self.tree.tag_configure('allowed',foreground='#8CDBB4' if dark else '#147546');self.tree.tag_configure('unknown',foreground=muted)
    def rebuild_tabs(self):
        for w in self.tab_inner.winfo_children():w.destroy()
        for key in list(self.tab_buttons):
            if key not in ('Все','Дети'):self.tab_buttons.pop(key)
        for t in dict.fromkeys(['Избранные']+[g for g in self.cfg['groups'] if g not in ('Все','Дети','Все группы','Избранные')]):
            btn=ttk.Button(self.tab_inner,text='★ Избранные' if t=='Избранные' else t,command=lambda t=t:self.select_tab(t));btn.pack(side='left',padx=(0,3));self.tab_buttons[t]=btn
        self.tab_inner.update_idletasks();self.tab_canvas.configure(height=max(25,self.tab_inner.winfo_reqheight()+2))
    def select_tab(self,t):
        self.tab.set(t);self.group.set('Все группы' if t in ('Все','Избранные') else t);self.render()
    def render(self):
        sel=self.tree.selection(); old=self.tree.get_children(); self.tree.delete(*old) if old else None; q=self.search.get().strip().casefold(); t=self.tab.get(); g='Все группы' if t in ('Все','Избранные') else t; self.group.set(g)
        for d in sorted(self.rows,key=lambda d:(not self.meta(d.mac).get('fav',False),d.online is not True,self.name(d).casefold())):
            m=self.meta(d.mac); name=self.name(d)
            if self.tab.get()=='Избранные' and not m.get('fav'):continue
            if g!='Все группы' and m.get('group','Без группы')!=g:continue
            if q and q not in ' '.join([name,d.mac,d.ip_text,d.name,d.model]).casefold():continue
            state='Закрыт' if d.wan is False else 'Открыт' if d.wan is True else '?'; state=('● ' if d.online is True else '○ ' if d.online is False else '? ')+state
            if d.mac in self.cfg['timers']: state+=' ⏱'
            self.tree.insert('','end',iid=d.mac,values=('★' if m.get('fav') else '☆',('▣ ' if self.protected(d) else '')+name,state),tags=('blocked' if d.wan is False else 'allowed' if d.wan is True else 'unknown',))
        if sel and self.tree.exists(sel[0]): self.tree.selection_set(sel[0])
        self.summary.set(f'Устройств: {len(self.rows)}  •  В сети: {sum(d.online is True for d in self.rows)}  •  Блок: {sum(d.wan is False for d in self.rows)}'+('  (старые данные)' if not self.connected and self.rows else ''))
        for var,value in zip(self.metrics,(len(self.rows),sum(d.online is True for d in self.rows),sum(d.wan is False for d in self.rows))):var.set(str(value) if self.connected else '—')
        for t,btn in self.tab_buttons.items():btn.configure(style='Accent.TButton' if self.tab.get()==t else 'TButton')
        self.short_summary.set(f'{len(self.rows)} всего  ·  {sum(d.online is True for d in self.rows)} онлайн  ·  {sum(d.wan is False for d in self.rows)} блок' if self.connected else 'Нет актуальных данных');self.draw_signal()
        self.buttons(); self.update_tray()
    def buttons(self):
        d=self.selected(); ready=bool(d and self.connected and not self.busy); self.block.config(state='normal' if ready and self.safe_block(d) else 'disabled'); self.allow.config(state='normal' if ready else 'disabled'); self.timer.config(state='normal' if ready and self.safe_block(d) else 'disabled'); self.edit.config(state='normal' if d and not self.busy else 'disabled'); self.fav.config(state='normal' if d else 'disabled'); self.connect_btn.config(state='disabled' if self.busy else 'normal'); self.qos.config(state='normal' if self.connected and not self.busy else 'disabled')
        self.details.set((self.name(d)[:26]+' · '+d.ip_text+' · '+self.meta(d.mac).get('group','Без группы')[:24]+(' · защита' if self.protected(d) else '')+(' · до '+datetime.fromtimestamp(self.cfg['timers'][d.mac]).strftime('%H:%M') if d.mac in self.cfg['timers'] else '')) if d else '● в сети  ○ не в сети  ▣ защита')
    def submit(self,kind,fn):
        if self.busy:return False
        self.busy=True; self.buttons(); self.update_tray()
        def work():
            try:self.results.put((kind,True,fn()))
            except RouterError as e:self.results.put((kind,False,str(e)))
            except Exception as e:logging.exception('worker'); self.results.put((kind,False,'Ошибка: '+type(e).__name__))
        threading.Thread(target=work,daemon=True).start(); return True
    def fetch(self,r,reauth=True):
        try: rows=r.devices()
        except RouterError:
            if not reauth: raise
            r.login(); rows=r.devices()
        try:
            status=r.api('misystem/status');speed=speed_text(status.get('wan',{}),self.cfg.get('rate_unit','bit/s'));
            try:self.live_history.add(r.host,status)
            except Exception:logging.exception('WAN history')
        except RouterError: speed='Скорость: н/д'
        return rows,speed
    def connect(self,host,pwd,auth_mode=None,allow_local_cert=None):
        if self.busy:return
        if host!=self.cfg['host'] and (self.cfg['owned'] or self.cfg['timers'] or self.monitor.running): self.warn(NAME,'Сначала завершите замер скорости, таймеры и автоматические блокировки старого роутера.'); return
        auth_mode=self.cfg['auth_mode'] if auth_mode is None else auth_mode
        allow_local_cert=self.cfg['allow_local_cert'] if allow_local_cert is None else allow_local_cert
        self.retry_login=(host,pwd,auth_mode,allow_local_cert); self.connected=False; self.router=None; self.rows=[]; self.seen_session=False; self.speed.set('Скорость: н/д'); self.status.set('Подключение…'); self.render()
        if self.panel and self.panel.exists():self.panel.reset_router()
        def work():
            r=Router(host,pwd,auth_mode,allow_local_cert); r.login(); rows,speed=self.fetch(r,False); return r,rows,speed
        self.submit('connect',work)
    def connect_dialog(self,initial=False):
        if self.connection_window is not None and self.connection_window.winfo_exists():
            self.connection_window.lift();return
        if self.busy:return
        self.retry_login=None
        self.show()
        w=self.dialog(); self.connection_window=w; w.title('Настройка роутера' if initial else 'Подключить устройство'); w.transient(self.root); w.grab_set(); w.resizable(False,False); f=ttk.Frame(w,padding=12); f.pack(fill='both',expand=True); ttk.Label(f,text='Настройка роутера' if initial else 'Подключить устройство',font=('Segoe UI',16,'bold')).pack(anchor='w',pady=(0,6));
        if initial:ttk.Label(f,text='IP определится автоматически. Введите пароль администратора роутера, чтобы начать управление сетью.',wraplength=350).pack(anchor='w',pady=(0,10))
        host=tk.StringVar(value=self.cfg['host']); pwd=tk.StringVar(); rem=tk.BooleanVar(value=self.cfg['remember']); ttk.Label(f,text='Локальный IPv4 роутера').pack(anchor='w'); host_box=ttk.Combobox(f,textvariable=host,width=32,values=valid_hosts([self.cfg['host']]+list(self.cfg.get('profiles',{}))));host_box.pack(fill='x');
        found=tk.StringVar(value='Поиск шлюза Windows…');ttk.Label(f,textvariable=found,wraplength=350).pack(anchor='w');
        edit_revision=[0]; request_revision=[0]
        host.trace_add('write',lambda *args:edit_revision.__setitem__(0,edit_revision[0]+1))
        def discover():
            revision=edit_revision[0];request_revision[0]+=1;request=request_revision[0];found.set('Поиск шлюза…')
            def worker():
                result=gateways()
                def accept():
                    if not w.winfo_exists() or request!=request_revision[0]:return
                    host_box.configure(values=valid_hosts(result+[self.cfg['host']]+list(self.cfg.get('profiles',{}))))
                    if result and edit_revision[0]==revision:host.set(result[0])
                    found.set('Шлюз найден: '+result[0] if result else 'Шлюз не найден. Укажите IP вручную.')
                self.events.put(accept)
            threading.Thread(target=worker,daemon=True).start()
        ttk.Button(f,text='Определить IP автоматически',command=discover).pack(fill='x',pady=3);discover();
        ttk.Label(f,text='Пароль администратора').pack(anchor='w',pady=(8,0)); e=ttk.Entry(f,textvariable=pwd,show='●'); e.pack(fill='x'); e.focus_set(); ttk.Checkbutton(f,text='Запомнить в хранилище Windows',variable=rem).pack(anchor='w',pady=6)
        mode=tk.StringVar(value=self.cfg['auth_mode']); cert=tk.BooleanVar(value=self.cfg['allow_local_cert']); ttk.Label(f,text='Алгоритм входа').pack(anchor='w'); ttk.Combobox(f,textvariable=mode,values=('auto','SHA1','SHA256'),state='readonly').pack(fill='x'); ttk.Checkbutton(f,text='Доверять локальному HTTPS без проверки сертификата',variable=cert).pack(anchor='w',pady=6)
        def go():
            try:h=local_address(host.get())
            except RouterError as ex:self.error(NAME,str(ex),parent=w);return
            p=pwd.get()
            if not p:self.warn(NAME,'Введите пароль.',parent=w);return
            if h!=self.cfg['host'] and (self.cfg['owned'] or self.cfg['timers'] or self.monitor.running):self.warn(NAME,'Сначала завершите замер скорости, таймеры и автоматические блокировки старого роутера.',parent=w);return
            if cert.get() and not self.confirm(NAME,'Сертификат HTTPS не будет проверяться. Используйте только в доверенной локальной сети. Продолжить?',parent=w):return
            self.pending_rem=rem.get(); selected=mode.get(); trusted=cert.get(); w.destroy(); self.connect(h,p,selected,trusted)
        ttk.Button(f,text='Подключиться',style='Accent.TButton',command=go).pack(fill='x');
        ttk.Button(f,text='Диагностика (без пароля)',command=lambda:self.diagnose(host.get(),cert.get(),w)).pack(fill='x',pady=(5,0)); ttk.Button(f,text='Позже' if initial else 'Отмена',command=w.destroy).pack(fill='x',pady=(5,0)); e.bind('<Return>',lambda ev:go()); w.after_idle(e.focus_set)
    def diagnose(self,host,cert=False,parent=None):
        try: host=local_address(host)
        except RouterError as e:self.error(NAME,str(e));return
        w=self.dialog(parent);w.transient(parent or self.root);w.grab_set();w.title('Диагностика '+host);w.geometry('520x365');f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);ttk.Label(f,text='Проверка локального API без пароля',font=('Segoe UI',12,'bold')).pack(anchor='w');out=tk.Text(f,wrap='word',height=12,font=('Consolas',10),bg='#18292D' if self.cfg['dark'] else '#FFFFFF',fg='#E8F3F1' if self.cfg['dark'] else '#172C31',relief='flat',padx=6,pady=5);out.pack(fill='both',expand=True,pady=8);out.insert('end','Проверяются HTTP и HTTPS…');out.config(state='disabled');q=queue.Queue()
        def close():
            w.destroy()
            if parent and parent.winfo_exists():parent.grab_set()
        w.protocol('WM_DELETE_WINDOW',close)
        def work():
            try:q.put(Router(host,'',allow_local_cert=cert).probe())
            except Exception as e:q.put('Ошибка диагностики: '+type(e).__name__)
        def read():
            if not w.winfo_exists():return
            try:result=q.get_nowait()
            except queue.Empty:w.after(150,read);return
            out.config(state='normal');out.delete('1.0','end');out.insert('end',result);out.config(state='disabled')
        def copy_report():w.clipboard_clear();w.clipboard_append(out.get('1.0','end-1c'))
        ttk.Button(f,text='Копировать отчёт',command=copy_report).pack(anchor='e');threading.Thread(target=work,daemon=True).start();w.after(150,read)
    def refresh(self):
        if self.router and not self.busy: self.submit('refresh',lambda:self.fetch(self.router))
    def apply(self,macs,enable,kind='manual'):
        if not self.connected or self.busy:return False
        rows={d.mac:d for d in self.rows}; macs=list(dict.fromkeys(m for m in macs if m in rows and (enable or self.safe_block(rows[m]))))
        if not macs:self.status.set('Нет подходящих устройств');return False
        r=self.router
        def work():
            done=[]; errors=[]; latest=r.devices()
            for mac in macs:
                try:
                    latest,msg=r.set_wan(mac,enable)
                    if kind=='auto' and not enable and msg=='Состояние уже установлено.':
                        errors.append((mac,'Уже заблокировано вне приложения; автоматическое снятие не назначено.'))
                    else: done.append(mac)
                except RouterError as e:errors.append((mac,str(e)))
            return latest,done,errors,enable,kind
        return self.submit('change',work)
    def manual_selected(self,enable):
        d=self.selected()
        if d:self.apply([d.mac],enable)
    def timer_start(self,macs,minutes=None,end=None):
        if self.busy or not self.connected:return
        deadline=end or time.time()+minutes*60; n=0
        for d in self.rows:
            if d.mac in macs and self.safe_block(d) and (d.wan is True or d.mac in self.cfg['owned']): self.cfg['timers'][d.mac]=deadline; n+=1
        if n:self.log(f'Таймер до {datetime.fromtimestamp(deadline):%d.%m %H:%M} — устройств: {n}'); self.next_auto=0; self.automate(); self.render()
        else:self.status.set('Нет разрешённых или автоматически заблокированных устройств')
    def automate(self):
        if self.busy or not self.connected or time.monotonic()<self.next_auto:return
        before=(dict(self.cfg['timers']),dict(self.cfg['owned']),dict(self.cfg['skip'])); action=plan(self.rows,self.cfg,datetime.now()); after=(self.cfg['timers'],self.cfg['owned'],self.cfg['skip'])
        if before!=after and not self.persist():return
        if action:
            mac,enable=action
            d=next((x for x in self.rows if x.mac==mac),None)
            if not enable and (not d or not self.safe_block(d)):
                self.next_auto=time.monotonic()+30; self.status.set('Автоматическая блокировка недоступна: защита ПК'); return
            if not self.persist():return
            self.next_auto=time.monotonic()+3
            mac,enable=action; self.apply([mac],enable,'auto')
    def poll(self):
        if self.closing:return
        try:
            for _ in range(20):
                callback=self.events.get_nowait(); callback()
        except queue.Empty:pass
        except Exception:logging.exception('event')
        try: kind,ok,result=self.results.get_nowait()
        except queue.Empty:pass
        else:
            self.busy=False
            if kind!='traffic_sample':self.last=time.monotonic()
            if kind=='traffic_sample':
                self.traffic_record_error='' if ok else str(result)
                if self.panel and self.panel.exists():self.panel.traffic_sample_finished(ok)
            elif kind=='panel':
                callback=self.panel_callback;self.panel_callback=None
                if callback:callback(ok,result)
            elif ok:
                if kind=='connect':
                    r,rows,speed=result; self.startup_pending=False; self.retry_login=None; oldhost=self.cfg['host']; switch_profile(self.cfg,r.host,DEFAULT); self.router=r; self.cfg['auth_mode']=r.auth_mode; self.cfg['allow_local_cert']=r.allow_local_cert; self.connected=True; self.speed.set(speed); self.status.set('Подключено • '+r.host); self.cfg['remember']=getattr(self,'pending_rem',self.cfg['remember']); self.pending_rem=self.cfg['remember']
                    try:
                        if self.cfg['remember']:credential(r.host,r.password)
                        else:credential(r.host,delete=True)
                    except Exception:
                        if self.cfg['remember']: self.cfg['remember']=False; self.status.set('Подключено; пароль не сохранён')
                    if oldhost!=r.host:self.seen_session=False;self.online_seen=set();self.traffic_due=0;self.traffic_record_error=''
                    self.rebuild_tabs();self.select_tab('Все');self.accept_rows(rows); self.log('Подключение к '+r.host);
                    if self.panel and self.panel.exists():self.panel.reset_router()
                elif kind=='refresh':
                    rows,speed=result; self.connected=True; self.status.set('Подключено • '+self.router.host); self.speed.set(speed); self.accept_rows(rows)
                elif kind=='qos':
                    self.status.set('QoS: проверка завершена'); self.qos_result(*result)
                else:
                    rows,done,errors,enable,origin=result; self.accept_rows(rows)
                    for mac in done:
                        if origin=='manual':manual_confirm(self.cfg,mac,datetime.now())
                        elif enable:self.cfg['owned'].pop(mac,None)
                        else:self.cfg['owned'][mac]=True
                        self.log(('Включён' if enable else 'Отключён')+' интернет: '+self.meta(mac).get('name',mac)+' ['+origin+']')
                    for mac,error in errors:self.log('Ошибка '+mac+': '+error)
                    self.status.set(f'Готово: {len(done)}; ошибок: {len(errors)}'+(' • '+errors[0][1][:85] if errors else ''))
                    if errors:self.next_auto=time.monotonic()+30; self.last=0
            elif kind=='qos':
                self.status.set('QoS: не удалось прочитать'); self.qos_result(None,result)
            else:
                self.connected=False; self.speed.set('Скорость: н/д'); self.status.set(result); self.log('Ошибка: '+result); self.retry_at=time.monotonic()+15
                if kind=='connect':
                    if not result.startswith('Нет ответа'): self.retry_login=None
                    if self.startup_pending:
                        # A failed first login must not leave the app hidden or
                        # endlessly retry wrong credentials. Offer setup again.
                        self.retry_login=None;self.show();self.error(NAME,result);self.connect_dialog(initial=True)
                    elif self.root.state()!='withdrawn' and self.retry_login is None:self.error(NAME,result)
            self.persist(); self.render()
        self.root.after(100,self.poll)
    def accept_rows(self,rows):
        previous=self.online_seen; online={d.mac for d in rows if d.online is True}
        self.rows=rows
        nodes=self.panel.nodes if self.panel and self.panel.exists() else ()
        if self.seen_session:
            for d in rows:
                if d.mac in online-previous:
                    new=not self.meta(d.mac).get('seen'); self.log(('Новое устройство: ' if new else 'Подключилось: ')+self.name(d))
                    pc.history_event(self.meta(d.mac),'Подключение',d.ip_text)
                    if new:
                        self.emit_rule_event('new','Новое устройство: '+self.name(d),d)
                        self.telegram('Новое устройство: '+self.name(d),'device')
                        category=dt.classify(d,self.meta(d.mac),self.name(d),nodes)[0]
                        if self.cfg.get('guard_quarantine',False) and category not in (dt.UNKNOWN,dt.INFRA) and self.safe_block(d) and d.wan is True:
                            self.meta(d.mac)['guard_block']='quarantine';self.log('Карантин назначен: '+self.name(d))
                    if new and self.cfg['notify'] and self.tray:
                        try:self.tray.notify(self.name(d)+' · '+d.ip_text,NAME)
                        except Exception:pass
                if d.mac in previous-online:
                    pc.history_event(self.meta(d.mac),'Отключение',d.ip_text);self.log('Отключилось: '+self.name(d));self.emit_rule_event('offline','Отключилось: '+self.name(d),d)
        for mac in previous-online:
            if self.seen_session and mac not in {d.mac for d in rows}:self.log('Устройство исчезло из списка: '+self.meta(mac).get('name',mac))
        for d in rows:
            if d.online is True:
                m=self.meta(d.mac);old=m.get('last_ip');m['seen']=True;m['last_seen']=datetime.now().strftime('%d.%m.%Y %H:%M');m['last_ip']=d.ip_text
                if old and old!=d.ip_text and d.ip_text not in ('','—','-'):
                    self.emit_rule_event('ip','IP изменился: '+self.name(d)+' • '+d.ip_text,d);pc.history_event(m,'Смена IP',old+' → '+d.ip_text);self.log('IP изменился: '+self.name(d)+' • '+old+' → '+d.ip_text);self.telegram('IP изменился: '+self.name(d)+' • '+d.ip_text,'device')
        self.online_seen=online; self.seen_session=True; self.rows=rows; self.discover_names()
    def network71_tick(self,now):
        if self.closing:return
        host=self.cfg['host'];days=self.cfg.get('traffic_days',30)
        targets=copy.deepcopy(self.cfg.get('availability_targets',[]))
        if targets and not self.n71_busy and now>=self.n71_due:
            self.n71_due=now+60;self.n71_busy=True
            def probe_worker():
                try:rows=self.availability.collect(host,targets,days)
                except Exception:rows=None;logging.exception('availability history')
                def done():
                    self.n71_busy=False
                    if rows is None or host!=self.cfg['host'] or self.closing:return
                    active={t['id']:t for t in self.cfg.get('availability_targets',[])}
                    for id,ok,ms in rows:
                        if id not in active or active[id]!=next((t for t in targets if t['id']==id),None):continue
                        key=(host,id);state,event=n71.transition(self.n71_state.get(key,(0,False)),ok);self.n71_state[key]=state
                        if event:
                            msg='Мониторинг: '+active[id]['name']+' ('+active[id]['ip']+') '+('восстановлен ответ' if event=='restore' else '3 проверки без ответа')
                            self.log(msg);self.telegram(msg,'availability-'+id+'-'+event)
                            if self.tray and self.cfg.get('notify',True):
                                try:self.tray.notify(msg,NAME)
                                except Exception:pass
                self.events.put(done)
            threading.Thread(target=probe_worker,daemon=True).start()
        limits=copy.deepcopy(self.cfg.get('traffic_limits',[]))
        if limits and self.cfg.get('traffic_recording',True) and not self.n71_quota_busy and now>=self.n71_quota_due:
            self.n71_quota_due=now+300;self.n71_quota_busy=True;devices=copy.deepcopy(self.cfg['devices'])
            def quota_worker():
                try:rows=[n71.quota(self.traffic_history,host,r,devices) for r in limits]
                except Exception:rows=[];logging.exception('traffic limits')
                def done():
                    self.n71_quota_busy=False
                    if host!=self.cfg['host'] or self.closing:return
                    active={r['id']:r for r in self.cfg.get('traffic_limits',[])}
                    for row in rows:
                        id=row['id'];rule=active.get(id)
                        if not rule or rule!=next((r for r in limits if r['id']==id),None):continue
                        key=(host,id,row['start']);level=n71.threshold(row['percent'])
                        if level>self.n71_quota_state.get(key,0):
                            self.n71_quota_state[key]=level;msg=f'Лимит трафика {rule["key"] or "WAN"}: {level}% (наблюдаемый объём)';self.log(msg);self.telegram(msg,'quota-'+id+'-'+str(level))
                            if self.tray and self.cfg.get('notify',True):
                                try:self.tray.notify(msg,NAME)
                                except Exception:pass
                self.events.put(done)
            threading.Thread(target=quota_worker,daemon=True).start()
        if self.cfg.get('auto_reports',False) and not self.n71_report_busy and now>=self.n71_report_due:
            self.n71_report_due=now+3600;self.n71_report_busy=True
            def report_worker():
                try:
                    today=datetime.now().replace(hour=0,minute=0,second=0,microsecond=0);month=today.replace(day=1);prev=(month-timedelta(days=1)).replace(day=1);folder=BASE/'reports'/host
                    for label,start,end in [('day-'+(today-timedelta(days=1)).strftime('%Y-%m-%d'),today-timedelta(days=1),today),('month-'+prev.strftime('%Y-%m'),prev,month)]:
                        if not all((folder/(label+ext)).exists() for ext in ('.xlsx','.pdf')):n71.report_files(self.traffic_history,host,int(start.timestamp()),int(end.timestamp()),folder,label)
                except Exception:logging.exception('scheduled report')
                self.events.put(lambda:setattr(self,'n71_report_busy',False))
            threading.Thread(target=report_worker,daemon=True).start()
    def tick(self):
        if self.closing:return
        now=time.monotonic();self.network71_tick(now)
        if self.cfg.get('daily_backup',False) and now-self.last_backup>=3600:
            self.last_backup=now
            try:
                import pro_tools
                folder=BASE/'backups';folder.mkdir(exist_ok=True);path=folder/('settings-'+datetime.now().strftime('%Y-%m-%d')+'.json')
                if not path.exists():pro_tools.backup_config(self.cfg,path)
                for old in folder.glob('settings-*.json'):
                    if time.time()-old.stat().st_mtime>30*86400:old.unlink()
            except Exception:logging.exception('daily backup')
        if self.router and self.cfg.get('watch_enabled',True):self.watchdog.tick(self.cfg['host'])
        try:
            if self.router and not self.busy and self.cfg.get('speed_auto',True) and self.monitor.due(self.cfg['host']):self.monitor.start(self.cfg['host'],self.cfg.get('speed_engine','auto'),self.cfg.get('speed_servers',{}).get(self.cfg.get('speed_engine','auto'),''))
        except Exception:logging.exception('speed scheduling')
        if now-self.speed_last_prune>=3600:
            self.speed_last_prune=now
            try:self.monitor.history.prune()
            except Exception:logging.exception('speed history')
        if self.retry_login and not self.router and not self.busy and now>=self.retry_at:
            self.connect(*self.retry_login)
        elif self.router and not self.busy:
            if not self.connected and now>=self.retry_at:self.refresh()
            elif self.connected and self.cfg.get('traffic_recording',True) and now>=self.traffic_due:
                self.traffic_due=now+60;r=self.router;self.submit('traffic_sample',lambda:self.traffic_history.collect(r))
            elif self.connected and (self.cfg['auto'] or self.cfg['timers'] or self.cfg['owned'] or self.cfg['rules'] or any(x.get('guard_block') for x in self.cfg['devices'].values())) and now-self.last>=10:self.refresh()
            elif self.connected:self.automate()
        self.root.after(1000,self.tick)
    def toggle_fav(self):
        d=self.selected()
        if d:self.star(d.mac)
    def star(self,mac):
        m=self.meta(mac); m['fav']=not m.get('fav',False); self.persist(); self.render()
    def star_click(self,e):
        if self.tree.identify_column(e.x)=='#1':
            mac=self.tree.identify_row(e.y)
            if mac:self.star(mac); return 'break'
    def context(self,e):
        mac=self.tree.identify_row(e.y)
        if not mac:return
        self.tree.selection_set(mac); menu=tk.Menu(self.root,tearoff=0,bg='#18292D' if self.cfg['dark'] else '#FFFFFF',fg='#E8F3F1' if self.cfg['dark'] else '#172C31',activebackground='#016660',activeforeground='white',font=('Segoe UI',9)); menu.add_command(label='Переименовать / группа / защита',command=self.edit_device); menu.add_command(label='Избранное ★',command=self.toggle_fav); menu.add_separator(); menu.add_command(label='Отключить интернет',command=lambda:self.manual_selected(False)); menu.add_command(label='Включить интернет',command=lambda:self.manual_selected(True)); menu.add_command(label='Таймер',command=self.timer_menu); menu.tk_popup(e.x_root,e.y_root)
    def edit_device(self,d=None,parent=None):
        d=d or self.selected()
        if not d:return
        nodes=self.panel.nodes if self.panel and self.panel.exists() else ()
        return open_card(self,d,parent=parent,nodes=nodes)
    def popup(self,items,widget=None):
        menu=tk.Menu(self.root,tearoff=0,bg='#18292D' if self.cfg['dark'] else '#FFFFFF',fg='#E8F3F1' if self.cfg['dark'] else '#172C31',activebackground='#016660',activeforeground='white',font=('Segoe UI',9))
        for label,callback in items:
            if label is None:menu.add_separator()
            else:menu.add_command(label=label,command=callback)
        menu.tk_popup(self.root.winfo_pointerx(),self.root.winfo_pointery())
    def timer_menu(self):
        d=self.selected()
        if not d:return
        mac=d.mac
        def custom():
            n=self.ask_integer('Таймер','Минуты (1–1440):',minvalue=1,maxvalue=1440,parent=self.root)
            if n:self.timer_start([mac],n)
        self.popup([(f'{n} мин',lambda n=n:self.timer_start([mac],n)) for n in (15,30,60,120)]+[('Другое время…',custom),(None,None),('Отменить таймер / включить',lambda:self.apply([mac],True))])
    def qos_check(self):
        if not self.router or not self.connected or self.busy:return
        r=self.router
        self.submit('qos',lambda:(r.api('misystem/qos_info'),None))
    def qos_result(self,data,error):
        if self.root.state()=='withdrawn':self.show()
        w=self.dialog();w.title('Скорость интернета • QoS');w.transient(self.root);w.grab_set();f=ttk.Frame(w,padding=14);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Проверка QoS',font=('Segoe UI',15,'bold')).pack(anchor='w')
        msg='API QoS ответил. Изменение лимитов для этой прошивки пока не проверено.' if data is not None else 'QoS не подтверждён: '+str(error)
        ttk.Label(f,text=msg,wraplength=370).pack(fill='x',pady=5)
        if data is not None:
            # Display only a structural summary: no tokens, passwords or raw identifiers.
            keys=', '.join(str(k)[:40] for k in list(data)[:20]);ttk.Label(f,text='Поля ответа: '+keys,wraplength=370,style='Muted.TLabel').pack(fill='x',pady=4)
            for k in ('on','enable','enabled','mode','qos'):
                v=data.get(k)
                if isinstance(v,(int,bool)) or isinstance(v,str) and v.isdecimal():ttk.Label(f,text=f'{k}: {v}').pack(anchor='w')
        ttk.Label(f,text='Проверьте раздел QoS / 限速 в веб-интерфейсе роутера. Программа пока не изменяет лимиты.',wraplength=370).pack(fill='x',pady=6)
        ttk.Button(f,text='Открыть роутер',style='Accent.TButton',command=lambda:webbrowser.open(getattr(self.router,'base','http://'+self.cfg['host']).split('/cgi-bin/luci')[0]+'/')).pack(fill='x',pady=3)
        ttk.Button(f,text='Закрыть',command=w.destroy).pack(fill='x')
    def group_macs(self,g):return [d.mac for d in self.rows if self.meta(d.mac).get('group','Без группы')==g]
    def group_action(self,g,enable,confirm=True):
        macs=self.group_macs(g)
        if not macs:self.status.set('В группе нет устройств');return
        if not enable and confirm and not self.confirm(NAME,f'Отключить интернет группе «{g}»? Защищённые устройства будут пропущены.',parent=self.root):return
        self.apply(macs,enable)
    def group_menu(self):
        g=self.group.get()
        if g=='Все группы':self.popup([(x,lambda x=x:self.select_tab(x)) for x in self.cfg['groups']]);return
        self.popup([('Отключить: '+g,lambda:self.group_action(g,False)),('Включить: '+g,lambda:self.group_action(g,True)),('Таймер 30 мин',lambda:self.timer_start(self.group_macs(g),30)),('Таймер 60 мин',lambda:self.timer_start(self.group_macs(g),60))])
    def modes(self):
        group=self.group.get(); group='Дети' if group=='Все группы' else group
        def run(mode):
            macs=self.group_macs(group)
            if not macs: self.status.set('В группе «'+group+'» нет устройств');return
            if mode=='free': self.group_action(group,True);return
            if not self.confirm(NAME,'Применить режим к группе «'+group+'»?',parent=self.root):return
            if mode=='sleep':
                now=datetime.now(); end=now.replace(hour=7,minute=0,second=0,microsecond=0); end=end+timedelta(days=1) if end<=now else end; self.timer_start(macs,end=end.timestamp())
            else:self.timer_start(macs,60 if mode=='study' else 30)
        self.popup([('Уроки · 60 мин',lambda:run('study')),('Сон · до 07:00',lambda:run('sleep')),('Семейный ужин · 30 мин',lambda:run('dinner')),('Свободное время · включить',lambda:run('free'))])
    def schedule_window(self):
        w=self.dialog(); w.title('Расписание'); w.geometry('400x390'); f=ttk.Frame(w,padding=10); f.pack(fill='both',expand=True); ttk.Label(f,text='Интернет отключается на период. ПК должен работать.',wraplength=360).pack(anchor='w'); tree=ttk.Treeview(f,columns=('group','time','days'),show='headings',height=6,selectmode='browse')
        for c,t,width in [('group','Группа',95),('time','Период',105),('days','Дни',145)]:tree.heading(c,text=t);tree.column(c,width=width)
        tree.pack(fill='both',expand=True,pady=5)
        days=['Пн','Вт','Ср','Чт','Пт','Сб','Вс']
        def refresh():
            for x in tree.get_children():tree.delete(x)
            for i,r in enumerate(self.cfg['rules']):tree.insert('','end',iid=str(i),values=(('✓ ' if r.get('enabled',True) else '– ')+r['group'],r['start']+'–'+r['end'],' '.join(days[d] for d in r['days'])))
        def edit(existing=None):
            if self.busy:return
            r=self.cfg['rules'][existing] if existing is not None else {}; g=tk.StringVar(value=r.get('group','Дети')); a=tk.StringVar(value=r.get('start','22:00')); b=tk.StringVar(value=r.get('end','07:00')); enabled=tk.BooleanVar(value=r.get('enabled',True)); selected=[tk.BooleanVar(value=i in r.get('days',list(range(7)))) for i in range(7)]; dialog=self.dialog(w);dialog.title('Правило');dialog.transient(w);dialog.grab_set(); z=ttk.Frame(dialog,padding=10);z.pack(fill='both',expand=True); ttk.Label(z,text='Группа').pack(anchor='w');ttk.Combobox(z,textvariable=g,values=self.cfg['groups'],state='readonly').pack(fill='x'); ttk.Label(z,text='Начало / конец (ЧЧ:ММ)').pack(anchor='w'); row=ttk.Frame(z);row.pack(fill='x');ttk.Entry(row,textvariable=a,width=10).pack(side='left');ttk.Entry(row,textvariable=b,width=10).pack(side='left',padx=4); row=ttk.Frame(z);row.pack(fill='x',pady=6)
            for i,x in enumerate(days):ttk.Checkbutton(row,text=x,variable=selected[i]).pack(side='left')
            ttk.Checkbutton(z,text='Правило включено',variable=enabled).pack(anchor='w')
            def commit():
                if self.busy:return
                try:
                    if minute(a.get())==minute(b.get()) or not any(v.get() for v in selected):raise ValueError('Выберите разные часы и хотя бы один день.')
                except ValueError as e:self.error(NAME,str(e),parent=dialog);return
                if g.get() not in self.cfg['groups']:return
                new={'group':g.get(),'start':a.get(),'end':b.get(),'days':[i for i,v in enumerate(selected) if v.get()],'enabled':enabled.get()}
                if existing is None:self.cfg['rules'].append(new)
                else:self.cfg['rules'][existing]=new
                self.persist();self.next_auto=0;dialog.destroy();refresh()
            ttk.Button(z,text='Сохранить',command=commit).pack(fill='x',pady=5)
        def index():return int(tree.selection()[0]) if tree.selection() else None
        def remove():
            i=index()
            if i is not None and not self.busy and self.confirm(NAME,'Удалить правило?',parent=w):self.cfg['rules'].pop(i);self.persist();refresh();self.next_auto=0
        def change():
            i=index()
            if i is not None:edit(i)
        row=ttk.Frame(f);row.pack(fill='x');ttk.Button(row,text='+ Правило',command=edit).pack(side='left');ttk.Button(row,text='Изменить',command=change).pack(side='left',padx=3);ttk.Button(row,text='Удалить',command=remove).pack(side='left');ttk.Label(f,text='Для ночного интервала день относится к его началу.',wraplength=365).pack(anchor='w',pady=6);refresh()
    def history(self):
        w=self.dialog();w.title('История');w.geometry('510x370');f=ttk.Frame(w,padding=8);f.pack(fill='both',expand=True);text=tk.Text(f,wrap='word',font=('Segoe UI',9),bg='#18292D' if self.cfg['dark'] else '#FFFFFF',fg='#E8F3F1' if self.cfg['dark'] else '#172C31',relief='flat',padx=6,pady=5);sb=ttk.Scrollbar(f,command=text.yview);text.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');text.pack(fill='both',expand=True);text.insert('end','\n'.join(reversed(self.cfg['history'])) or 'История пока пуста.');text.configure(state='disabled')
    def settings(self):
        w=self.dialog();w.title('Настройки');w.transient(self.root);w.grab_set(); f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True); ttk.Label(f,text='Настройки WiFi Mini',font=('Segoe UI',16,'bold')).pack(anchor='w',pady=(0,10)); vars={k:tk.BooleanVar(value=self.cfg[k]) for k in ('top','dark','notify','auto','autostart','remember','identify')}
        for k,t in [('top','Поверх остальных окон'),('dark','Тёмная тема'),('notify','Уведомления о новых устройствах'),('auto','Обновлять список каждые 10 сек.'),('autostart','Запуск с Windows (в трее)'),('remember','Хранить пароль в Windows'),('identify','Определять имена по локальной сети')]:ttk.Checkbutton(f,text=t,variable=vars[k]).pack(anchor='w',pady=2)
        def commit():
            if self.busy:return
            new={k:v.get() for k,v in vars.items()}
            try:
                if new['remember']!=self.cfg['remember']:
                    if new['remember']:
                        if not self.router or not self.router.password:raise RuntimeError('Сначала выполните вход в роутер.')
                        credential(self.cfg['host'],self.router.password)
                    else:credential(self.cfg['host'],delete=True)
                    self.cfg['remember']=new['remember'];self.pending_rem=new['remember'];self.persist()
                if new['autostart']!=self.cfg['autostart']:startup(new['autostart'])
            except Exception as e:self.error(NAME,str(e),parent=w);return
            self.cfg.update(new); self.persist(); self.theme(); w.destroy();
            if self.mode=='mini':self.fit_minimum()
            if self.panel and self.panel.exists():self.panel.apply_theme()
            self.render(); self.discover_names()
        ttk.Label(f,text='При выключенном ПК таймеры и расписание не работают.',wraplength=320).pack(anchor='w',pady=8);ttk.Button(f,text='Сохранить',command=commit).pack(fill='x');ttk.Button(f,text='Подключить устройство',command=lambda:(w.destroy(),self.connect_dialog())).pack(fill='x',pady=4);ttk.Button(f,text='Горячие клавиши',command=lambda:(w.destroy(),self.hotkey_help())).pack(fill='x',pady=(0,4));ttk.Button(f,text='Полностью выйти',command=lambda:(w.destroy(),self.quit())).pack(fill='x')
    def init_tray(self):
        try:
            import pystray
            self.pystray=pystray; self.tray=pystray.Icon('INTERHOSTWiFiMini',icon_image(),NAME); self.update_tray(); self.tray.run_detached()
        except Exception:
            logging.exception('tray'); self.tray=None; self.status.set('Трей недоступен; окно будет сворачиваться обычно')
    def update_tray(self):
        if not self.tray:return
        p=self.pystray; Item=p.MenuItem; Menu=p.Menu
        def cmd(callback):return lambda icon,item:self.events.put(callback)
        items=[Item('Открыть',cmd(self.show),default=True),Item('Подключено' if self.connected else 'Нет связи',lambda:None,enabled=False),Menu.SEPARATOR]
        favorites=[]
        for d in self.rows:
            if not self.meta(d.mac).get('fav'):continue
            mac=d.mac; state='Закрыт' if d.wan is False else 'Открыт' if d.wan is True else '?'; label=self.name(d).replace('&','&&')[:40]+' · '+state
            favorites.append(Item(label,Menu(Item('Включить',cmd(lambda m=mac:self.apply([m],True)),enabled=self.connected and not self.busy),Item('Отключить',cmd(lambda m=mac:self.apply([m],False)),enabled=self.connected and not self.busy and bool(self.safe_block(d))),Item('Таймер 30 мин',cmd(lambda m=mac:self.timer_start([m],30)),enabled=self.connected and not self.busy and bool(self.safe_block(d))))))
        items.append(Item('Избранные',Menu(*favorites) if favorites else Menu(Item('Нет устройств',lambda:None,enabled=False))))
        items.extend([Item('Дети: отключить',cmd(lambda:self.group_action('Дети',False,False)),enabled=self.connected and not self.busy),Item('Дети: включить',cmd(lambda:self.group_action('Дети',True,False)),enabled=self.connected and not self.busy),Menu.SEPARATOR,Item('Обновить',cmd(self.refresh)),Item('Панель роутера',cmd(lambda:(self.show(),self.open_panel()))),Item('Настройки',cmd(lambda:(self.show(),self.settings()))),Item('Выход',cmd(self.quit))])
        try:self.tray.menu=Menu(*items); self.tray.update_menu()
        except Exception:logging.exception('update tray')
    def active_dialog(self):
        try:
            grabbed=self.root.grab_current()
            if grabbed is not None and grabbed.winfo_exists() and grabbed.winfo_toplevel()!=self.root:
                return grabbed.winfo_toplevel()
        except tk.TclError:pass
        return None
    def hide(self):
        # Only explicit actions call hide. Focus changes, tab changes and
        # window-manager map/unmap events are never tray commands.
        if self.active_dialog() is not None:return
        if self.tray:self.root.withdraw()
        else:self.chrome.minimize()
    def show(self):
        self.root.deiconify();self.root.lift()
        dialog=self.active_dialog()
        if dialog is not None:
            dialog.lift()
            try:
                focus=dialog.focus_lastfor();(focus or dialog).focus_set()
            except tk.TclError:pass
        else:self.root.focus_force()
    def quit(self):
        if self.busy:self.show();self.status.set('Дождитесь завершения текущего запроса');return
        if self.cfg['timers'] or self.cfg['owned'] or any(r.get('enabled',True) for r in self.cfg['rules']):
            self.show()
            if not self.confirm(NAME,'После выхода расписание и таймеры не сработают, а заблокированные устройства останутся без интернета до следующего запуска или ручного включения. Выйти?'):return
        self.closing=True;self.persist();
        if self.panel and self.panel.exists() and not self.panel.embedded:self.panel.window.destroy()
        self.hotkey.stop();self.identity_pool.shutdown(wait=False,cancel_futures=True)
        if self.tray:self.tray.stop()
        self.root.destroy()


def main():
    BASE.mkdir(parents=True,exist_ok=True); logging.basicConfig(filename=BASE/'diagnostic.log',level=logging.WARNING,format='%(asctime)s %(levelname)s %(message)s')
    mutex=None
    if os.name=='nt':
        import ctypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True);kernel.CreateMutexW.restype=ctypes.c_void_p;kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p];mutex=kernel.CreateMutexW(None,False,'Local\\INTERHOSTWiFiMini_v2')
        if not mutex or ctypes.get_last_error()==183:
            ctypes.windll.user32.MessageBoxW(None,'Программа уже запущена или не удалось создать блокировку. Проверьте трей.',NAME,0);return
    root=tk.Tk()
    try:cfg=load()
    except Exception:messagebox.showerror(NAME,'Не удалось прочитать '+str(CONFIG)+'. Настройки не перезаписаны.');root.destroy();return
    if cfg.get('pin_lock'):
        root.withdraw()
        unlocked=False
        for _ in range(3):
            pin=simpledialog.askstring(NAME,'Введите PIN программы:',show='*',parent=root)
            if pin is None:break
            if pc.pin_valid(pin,cfg['pin_lock']):unlocked=True;break
            messagebox.showerror(NAME,'Неверный PIN.',parent=root)
        if not unlocked:
            root.destroy()
            if mutex:kernel.CloseHandle(ctypes.c_void_p(mutex))
            return
    try:App(root,cfg);root.mainloop()
    finally:
        if mutex:kernel.CloseHandle(ctypes.c_void_p(mutex))
if __name__=='__main__':main()
