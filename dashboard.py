"""Extended router console. Runs router operations on the existing serialized worker."""
import tkinter as tk
from tkinter import ttk, filedialog
import json, webbrowser, time, threading
import pro_tools as pro
from auto_refresh import RefreshPlan
import smart_tools as smart
import telemetry as tm
import graphs
import device_types as dt
import csv
from datetime import datetime
import control_api as api
from router import RouterError,local_address

from v6_views import ViewsV6
from views_v61 import Views61
from professional_views import ProfessionalViews
from traffic_views import TrafficViews
from network71_views import Network71Views

class Dashboard(Network71Views,TrafficViews,ProfessionalViews,Views61,ViewsV6):
    def __init__(self,app,embedded=False):
        self.app=app;self.embedded=embedded;self.window=w=app.root if embedded else app.dialog();self.nodes=[];self.candidates=[];self.radios={};self.mesh_mac=None;self.wifi_data=None;self.client_map={};self.refresh_plan=RefreshPlan();self.diag_busy=False;self.diag_serial=0;self.cache={};self.last_draw={};self.over_data={};self.traffic_rows=[];self.live_rows=[];self.over_test_rows=[];self.over_draw_pending=None;self.connection_rows=[]
        if not embedded:w.title('INTERHOST NETWORK PRO');w.geometry('900x620');w.minsize(780,510)
        base=self.base=ttk.Frame(w,padding=10);base.pack(fill='both',expand=True)
        header=ttk.Frame(base);header.pack(fill='x',pady=(0,8));ttk.Label(header,text='NETWORK PRO',font=('Segoe UI',17,'bold')).pack(side='left');ttk.Button(header,text='Мини-пульт',command=app.open_mini).pack(side='right',padx=3);ttk.Button(header,text='Подключить устройство',style='Accent.TButton',command=app.connect_dialog).pack(side='right',padx=3)
        connection=ttk.Frame(base);connection.pack(fill='x',pady=(0,6));ttk.Label(connection,textvariable=app.status,width=1).pack(side='left',fill='x',expand=True);ttk.Button(connection,text='Веб-панель',command=self.open_web).pack(side='right');ttk.Label(connection,textvariable=app.speed,style='Muted.TLabel').pack(side='right',padx=8)
        self.status=tk.StringVar(value='Выберите раздел.');ttk.Label(base,textvariable=self.status,width=1).pack(side='bottom',fill='x',pady=(6,0))
        shell=ttk.Frame(base);shell.pack(fill='both',expand=True);nav=ttk.Frame(shell,padding=(0,0,8,0));nav.pack(side='left',fill='y');content=ttk.Frame(shell);content.pack(side='left',fill='both',expand=True)
        self.book=ttk.Notebook(content);self.book.pack(fill='both',expand=True);app.style.layout('Pro.TNotebook.Tab',[]);self.book.configure(style='Pro.TNotebook')
        self.pages={};self.nav={}
        for name in ('Обзор','Устройства','Топология','Wi-Fi','Mesh','Дети','Скорость','Трафик','Безопасность','Диагностика','Журналы','Система'):
            p=ttk.Frame(self.book,padding=8);self.book.add(p,text=name);self.pages[name]=p
            btn=ttk.Button(nav,text=name,command=lambda n=name:self.select(n));btn.pack(fill='x',pady=2);self.nav[name]=btn
        self.overview();self.clients();self.wifi();self.mesh();self.speed();self.system();self.extra_pages();self.book.bind('<<NotebookTabChanged>>',self.tab_changed);self.update_clients();self.update_speed();self.select('Обзор');self.window.after(1000,self.tick)
    def apply_theme(self):
        dark=self.app.cfg['dark'];bg='#18292D' if dark else '#FFFFFF';fg='#E8F3F1' if dark else '#172C31'
        def walk(w):
            if isinstance(w,tk.Text):w.configure(bg=bg,fg=fg)
            for child in w.winfo_children():walk(child)
        walk(self.base);self.draw_over();self.draw_graph();self.draw_traffic()
    def select(self,name):
        self.book.select(self.pages[name]);self.tab_changed()
    def current_page(self):
        return self.book.tab(self.book.select(),'text') if self.book.select() else None
    def reset_router(self):
        self.clear_wifi();self.show_system({});self.nodes=[];self.candidates=[];self.mesh_mac=None;self.cache.clear();self.last_draw.clear();self.diag_serial+=1;self.diag_busy=False
        self.wifi_status.set('Автоматическое чтение при открытии.');self.mesh_note.set('Автоматическое чтение при открытии.')
        for name in ('wt','mt','ct'):
            t=getattr(self,name,None)
            if t:self.fill(t,[])
        self.client_filter.set('Все');self.client_type.set(dt.FILTER_ALL);self.client_query.set('');self.update_clients();self.update_speed();self.topology_data=None;self.topo_canvas.delete('all')
        self.over_data={};self.traffic_rows=[];self.rate_unit.set(self.app.cfg.get('rate_unit','bit/s'));self.fill(self.traffic,[]);self.traffic_summary.set('Ожидание данных');self.traffic_reset_analytics();self.render_over();self.draw_traffic()
        for t in (self.over,self.security_text,self.sec_detail,self.diag):self.fill(t,[])
        self.security_summary.set('Ожидание данных');self.diag_summary.set('Ожидание проверки')
        self.refresh_logs();self.refresh_children();self.refresh_plan.select(self.current_page(),time.monotonic(),True);self.auto_refresh()
    def exists(self):return bool(self.base.winfo_exists())
    def tick(self):
        if not self.exists() or self.app.closing:return
        self.auto_refresh();self.traffic_analytics_refresh_if_visible()
        if self.current_page()=='Обзор' and self.base.winfo_ismapped():self.draw_live()
        self.window.after(1000,self.tick)
    def tab_changed(self,e=None):
        current=self.current_page()
        if not current:return
        for name,b in self.nav.items():b.configure(style='Accent.TButton' if name==current else 'TButton')
        if self.refresh_plan.select(current,time.monotonic()):self.auto_refresh()
    def auto_refresh(self):
        a=self.app;p=self.refresh_plan;now=time.monotonic()
        if a.closing or not self.base.winfo_ismapped() or a.root.state()=='withdrawn' or not p.ready(now):return
        page=p.page
        local={'Скорость':self.update_speed,'Журналы':self.refresh_logs,'Устройства':self.update_clients,'Дети':self.refresh_children}
        if page in local:local[page]()
        if page=='Скорость' or page=='Журналы':self.status.set('Локальные данные обновлены • '+datetime.now().strftime('%H:%M:%S'));p.accepted(now);return
        if page=='Диагностика' and a.router and a.connected:
            if self.network_diag(automatic=True):p.accepted(now)
            else:p.retry(now)
            return
        if not a.router or not a.connected:
            self.status.set('Подключите устройство для автоматического чтения.');p.retry(now);return
        if a.busy:p.retry(now);return
        # Keep access schedules ahead of background reads. Never queue writes.
        if getattr(a,'next_auto',0)<=now and (a.cfg.get('rules') or a.cfg.get('timers') or a.cfg.get('owned')):
            a.automate()
            if a.busy:p.retry(now);return
        jobs={
            'Обзор':(self.read_over,self.show_over),
            'Устройства':(lambda r:a.fetch(r),self.accept_clients),
            'Дети':(lambda r:a.fetch(r),self.accept_clients),
            'Wi-Fi':(api.wifi_info,self.load_wifi),
            'Mesh':(api.topology,self.load_mesh),
            'Топология':(api.topology,self.draw_topology),
            'Трафик':(self.read_traffic,self.show_traffic),
            'Безопасность':(self.read_security,self.security_report),
            'Система':(lambda r:pro.read_sections(r,[('Система','misystem/status'),('LAN','xqnetwork/lan_info'),('DHCP','xqnetwork/lan_dhcp'),('WAN','xqnetwork/wan_info')]),self.show_system)}
        if page not in jobs:p.accepted(now);return
        fn,cb=jobs[page];generation=p.generation;router=a.router
        def done(data):
            if a.router is not router:return
            if page in ('Устройства','Дети'):cb(data)
            elif p.generation==generation and p.page==page:cb(data)
        if self.work(fn,done,automatic=True,page=page,generation=generation):p.accepted(now)
        else:p.retry(now)
    def accept_clients(self,result):
        rows,speed=result;self.app.accept_rows(rows);self.app.speed.set(speed);self.update_clients();self.refresh_children()
    def show_over(self,data):
        self.over_data=data;self.render_over()
    def render_over(self):
        a=self.app;rows=a.rows;health=a.watchdog.latest.get(a.cfg['host']);status=self.over_data.get('Система',{});status=status if isinstance(status,dict) else {};wan=status.get('wan',{});wan=wan if isinstance(wan,dict) else {};cpu=status.get('cpu',{});cpu=cpu if isinstance(cpu,dict) else {};mem=status.get('mem',{});mem=mem if isinstance(mem,dict) else {};unit=a.cfg.get('rate_unit','bit/s');hw=status.get('hardware',{});hw=hw if isinstance(hw,dict) else {}
        tests=a.monitor.history.rows(a.cfg['host']);latest=next((x for x in tests if x[1] is not None and not x[4]),None)
        values=[str(len(rows)) if a.connected else '—',str(sum(d.online is True for d in rows)) if a.connected else '—',str(sum(d.wan is False for d in rows)) if a.connected else '—',tm.fmt(tm.rate(wan.get('downspeed'),unit),'Мбит/с'),tm.fmt(tm.rate(wan.get('upspeed'),unit),'Мбит/с'),tm.fmt(latest[1],'Мбит/с') if latest else '—',tm.fmt(tm.num(cpu.get('load'))*100,'%',0) if tm.num(cpu.get('load')) is not None and tm.num(cpu.get('load'))<=1 else '—',tm.fmt(tm.num(mem.get('usage'))*100,'%',0) if tm.num(mem.get('usage')) is not None and tm.num(mem.get('usage'))<=1 else '—']
        for var,v in zip(self.over_metrics,values):var.set(v)
        checks=a.watchdog.history.rows(a.cfg['host']);self.connection_rows=checks;recent=[x for x in checks if x[0]>=time.time()-86400];summary=f' • TCP доступен: {100*sum(x[2]==1 for x in recent)/len(recent):.1f}% проверок за 24 ч' if recent else '';self.over_health.set((smart.health_text(health) if health else 'Проверка связи: ожидается первый замер')+summary)
        self.over_identity.set(f"{a.cfg['host']}  •  {hw.get('platform','Модель не передана')}  •  прошивка {hw.get('version','—')}  •  работает {tm.duration(status.get('upTime'))}")
        clean_status={k:v for k,v in status.items() if k not in ('dev','list')};details=dict(self.over_data);details['Система']=clean_status
        self.show_details(details);self.live_rows=a.live_history.rows(a.cfg['host'],2592000,unit);self.over_test_rows=tests;self.draw_over()
    def schedule_over_draw(self):
        if self.over_draw_pending is not None:self.window.after_cancel(self.over_draw_pending)
        self.over_draw_pending=self.window.after(80,self.draw_over)
    def draw_over(self):
        self.over_draw_pending=None
        a=self.app;span={'1 час':3600,'24 часа':86400,'7 дней':604800,'30 дней':2592000}[self.over_period.get()];unit=a.cfg.get('rate_unit','bit/s');rows=self.live_rows;tests=self.over_test_rows;dark=a.cfg['dark'];graphs.chart(self.over_live,rows,[(1,'Загрузка','#28B8A6'),(2,'Отдача','#E5A447')],span,'Мбит/с',dark);graphs.chart(self.over_test,tests,[(1,'Загрузка','#28B8A6'),(2,'Отдача','#E5A447')],span,'Мбит/с',dark,max_gap=3600)
        if hasattr(self,'over_delay'):
            graphs.chart(self.over_delay,tests,[(3,'HTTPS','#9B8BEA')],span,'мс',dark,max_gap=3600);graphs.chart(self.over_connection,self.connection_rows,[(1,'Шлюз','#28B8A6'),(2,'TCP','#E5A447'),(3,'DNS','#9B8BEA')],span,'0 / 1',dark)
        if hasattr(self,'over_resource'):
            resource=[(t,None if c is None or c>1 else c*100,None if m is None or m>1 else m*100) for t,d,u,c,m in rows];graphs.chart(self.over_resource,resource,[(1,'CPU','#28B8A6'),(2,'RAM','#E5A447')],span,'%',dark)
    def work(self,fn,callback,automatic=False,page=None,generation=None):
        a=self.app
        if not a.router or not a.connected:
            if not automatic:self.status.set('Сначала нажмите «Подключить устройство».')
            return False
        if a.busy:
            if not automatic:self.status.set('Выполняется другой запрос. Повторите через несколько секунд.')
            return False
        r=a.router;self.status.set(('Автообновление: '+page if automatic else 'Запрос к роутеру')+'…')
        a.panel_callback=lambda ok,data:self.finish(ok,data,callback,automatic,page,generation,r)
        if not a.submit('panel',lambda:fn(r)):
            a.panel_callback=None;return False
        return True
    def finish(self,ok,data,callback,automatic=False,page=None,generation=None,router=None):
        if not self.exists() or (router is not None and self.app.router is not router):return
        visible=not automatic or (self.refresh_plan.generation==generation and self.current_page()==page)
        if ok:
            try:
                callback(data)
                if visible:self.status.set(('Автообновление' if automatic else 'Ответ получен')+' • '+datetime.now().strftime('%H:%M:%S'))
            except Exception:
                import logging;logging.exception('dashboard callback')
                if visible:self.status.set('Неизвестный формат ответа роутера.')
        elif page=='recovery':self.app.log('Автовосстановление: команда не подтверждена.')
        elif visible:
            self.status.set(('Автообновление: ' if automatic else '')+str(data)+' • данные могут быть устаревшими')
            if not automatic:self.app.warn('Роутер',str(data),parent=self.window)
    def open_web(self,host=None):
        try:host=local_address(host or self.app.cfg['host'])
        except RouterError:return
        r=self.app.router;scheme='https' if r and r.host==host and r.base.startswith('https:') else 'http'
        webbrowser.open(scheme+'://'+host+'/')
    def text(self,p):
        f=ttk.Frame(p);f.pack(fill='both',expand=True);t=tk.Text(f,wrap='word',relief='flat',font=('Segoe UI',10),bg='#18292D' if self.app.cfg['dark'] else '#FFFFFF',fg='#E8F3F1' if self.app.cfg['dark'] else '#172C31');sb=ttk.Scrollbar(f,command=t.yview);t.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');t.pack(fill='both',expand=True);t.configure(state='disabled');return t
    def showtext(self,t,data):
        value=data if isinstance(data,str) else tm.readable(data,self.app.cfg.get('rate_unit','bit/s'));
        if t.get('1.0','end-1c')==value:return
        pos=t.yview()[0];t.configure(state='normal');t.delete('1.0','end');t.insert('end',value);t.configure(state='disabled');t.yview_moveto(pos)
    def table(self,p,columns):
        f=ttk.Frame(p);f.pack(fill='both',expand=True,pady=4);t=ttk.Treeview(f,columns=[x[0] for x in columns],show='headings',selectmode='browse',height=6);sb=ttk.Scrollbar(f,command=t.yview);hs=ttk.Scrollbar(f,orient='horizontal',command=t.xview);t.configure(yscrollcommand=sb.set,xscrollcommand=hs.set);sb.pack(side='right',fill='y');hs.pack(side='bottom',fill='x');t.pack(fill='both',expand=True)
        for k,name,w in columns:t.heading(k,text=name);t.column(k,width=w,minwidth=50)
        return t
    def fill(self,t,rows):
        selected=t.selection();pos=t.yview()[0];t.delete(*t.get_children())
        for k,v in rows:t.insert('','end',iid=k,values=v)
        remaining=[i for i in selected if t.exists(i)]
        if remaining:t.selection_set(*remaining)
        t.yview_moveto(pos)
    def bar(self,p,items):
        f=ttk.Frame(p);siblings=p.pack_slaves();f.pack(side='bottom',fill='x',pady=(4,0),**({'before':siblings[0]} if siblings else {}))
        for i,(label,fn) in enumerate(items):ttk.Button(f,text=label,command=fn).grid(row=i//4,column=i%4,sticky='ew',padx=2,pady=2);f.columnconfigure(i%4,weight=1)
        return f
    def overview(self):
        p=self.pages['Обзор'];a=self.app;top=ttk.Frame(p);top.pack(fill='x');ttk.Label(top,text='Обзор сети',font=('Segoe UI',16,'bold')).pack(side='left');self.over_period=tk.StringVar(value='24 часа');period=ttk.Combobox(top,state='readonly',textvariable=self.over_period,values=['1 час','24 часа','7 дней','30 дней'],width=11);period.pack(side='right');period.bind('<<ComboboxSelected>>',lambda e:self.draw_over());self.over_identity=tk.StringVar(value=a.cfg['host']);self.over_health=tk.StringVar(value='Ожидание данных');ttk.Label(p,textvariable=self.over_identity,style='Muted.TLabel').pack(anchor='w');ttk.Label(p,textvariable=self.over_health).pack(anchor='w',pady=(2,6));metrics=ttk.Frame(p);metrics.pack(fill='x');self.over_metrics=[]
        for i,title in enumerate(('Устройств','В сети','Блокировка','WAN ↓ сейчас','WAN ↑ сейчас','Тест ↓ последний','CPU','RAM')):
            v=tk.StringVar(value='—');self.over_metrics.append(v);f=ttk.Frame(metrics,style='Card.TFrame',padding=5);f.grid(row=i//4,column=i%4,sticky='nsew',padx=2,pady=2);metrics.columnconfigure(i%4,weight=1,uniform='metrics');ttk.Label(f,text=title,style='MutedCard.TLabel').pack(anchor='w');ttk.Label(f,textvariable=v,style='Card.TLabel',font=('Segoe UI',12,'bold')).pack(anchor='w')
        self.bar(p,[('Мини-пульт',a.open_mini),('Замер скорости',self.measure),('Мониторинг',self.watch_window),('Отчёты',self.report_window),('На весь экран',self.fullscreen)])
        tabs=ttk.Notebook(p);tabs.pack(fill='both',expand=True,pady=5);chartpage=ttk.Frame(tabs,padding=4);detailpage=ttk.Frame(tabs,padding=4);qualitypage=ttk.Frame(tabs,padding=4);livepage=ttk.Frame(tabs,padding=4);tabs.add(livepage,text='LIVE • 60 сек.');tabs.add(chartpage,text='Графики');tabs.add(qualitypage,text='Качество связи');tabs.add(detailpage,text='WAN / WLAN / LAN / DHCP');self.detail_table(detailpage)
        ttk.Label(livepage,text='Текущая скорость WAN (точки по фактическим ответам API)',style='Muted.TLabel').pack(anchor='w');self.live_canvas=tk.Canvas(livepage,height=130,highlightthickness=0);self.live_canvas.pack(fill='both',expand=True);self.live_canvas.bind('<Configure>',lambda e:self.draw_live());ttk.Label(livepage,text='Нагрузка CPU / RAM',style='Muted.TLabel').pack(anchor='w');self.live_resource=tk.Canvas(livepage,height=110,highlightthickness=0);self.live_resource.pack(fill='both',expand=True);self.live_resource.bind('<Configure>',lambda e:self.draw_live());self.live_canvas.bind('<Double-1>',lambda e:self.big_graph('live'));self.live_resource.bind('<Double-1>',lambda e:self.big_graph('resources'))
        for attr,title in [('over_live','Текущий WAN-трафик (API, 1 точка/мин)'),('over_test','Замеры интернет-соединения (30 мин)'),('over_resource','Нагрузка роутера')]:
            f=ttk.Frame(chartpage);f.pack(fill='both',expand=True);ttk.Label(f,text=title,style='Muted.TLabel').pack(anchor='w');c=tk.Canvas(f,height=92,highlightthickness=0);c.pack(fill='both',expand=True);setattr(self,attr,c);c.bind('<Configure>',lambda e:self.schedule_over_draw())
        for attr,title in [('over_delay','Задержка при тесте скорости (метод зависит от сервиса)'),('over_connection','Доступность (1 = ответ, 0 = нет ответа)')]:
            f=ttk.Frame(qualitypage);f.pack(fill='both',expand=True);ttk.Label(f,text=title,style='Muted.TLabel').pack(anchor='w');c=tk.Canvas(f,height=110,highlightthickness=0);c.pack(fill='both',expand=True);setattr(self,attr,c);c.bind('<Configure>',lambda e:self.schedule_over_draw())
        self.show_details({})
    def read_over(self,r):
        out={}
        for label,ep in [('Система','misystem/status'),('WAN','xqnetwork/wan_info'),('WLAN','xqnetwork/wifi_detail_all'),('LAN','xqnetwork/lan_info'),('DHCP','xqnetwork/lan_dhcp')]:
            try:out[label]=api.clean(r.api(ep))
            except RouterError as e:out[label]=str(e)
        if isinstance(out.get('Система'),dict):
            try:self.app.live_history.add(r.host,out['Система'])
            except Exception:pass
        return out
    def clients(self):
        p=self.pages['Устройства'];self.client_filter=tk.StringVar(value='Все');self.client_type=tk.StringVar(value=dt.FILTER_ALL)
        top=ttk.Frame(p);top.pack(fill='x');ttk.Label(top,text='Группа').pack(side='left')
        self.group=ttk.Combobox(top,textvariable=self.client_filter,state='readonly',values=['Все','Избранные']+self.app.cfg['groups'],width=16);self.group.pack(side='left',padx=4);self.group.bind('<<ComboboxSelected>>',lambda e:self.update_clients())
        ttk.Label(top,text='Тип').pack(side='left');self.type_combo=ttk.Combobox(top,textvariable=self.client_type,state='readonly',values=(dt.FILTER_ALL,)+dt.TYPES,width=17);self.type_combo.pack(side='left',padx=4);self.type_combo.bind('<<ComboboxSelected>>',lambda e:self.update_clients())
        ttk.Button(top,text='Обновить',command=self.app.refresh).pack(side='right')
        search=ttk.Frame(p);search.pack(fill='x',pady=(4,0));ttk.Label(search,text='Поиск').pack(side='left');self.client_query=tk.StringVar();self.client_search_entry=ttk.Entry(search,textvariable=self.client_query);self.client_search_entry.pack(side='left',fill='x',expand=True,padx=5);ttk.Button(search,text='×',width=2,command=lambda:self.client_query.set('')).pack(side='right');
        self.type_summary=tk.StringVar(value='');ttk.Label(p,textvariable=self.type_summary,style='Muted.TLabel',wraplength=680).pack(anchor='w',pady=(3,0))
        self.ct=self.table(p,[('name','Устройство',155),('type','Тип / источник',145),('ip','IP',115),('mac','MAC',140),('group','Группа',95),('online','Сеть',80),('wan','Интернет',100)])
        self.client_query.trace_add('write',lambda *_:self.update_clients());self.ct.configure(selectmode='extended');self.restore_client_columns();self.ct.bind('<Double-1>',lambda e:self.device_card());self.ct.bind('<Button-3>',self.client_context)
        self.bar(p,[('Отключить',lambda:self.client_action(False)),('Включить',lambda:self.client_action(True)),('Редактировать карточку',self.device_card),('Отключить тип',lambda:self.type_action(False)),('Включить тип',lambda:self.type_action(True)),('QoS',self.app.qos_check),('Менеджер групп',self.groups_window),('Network Pro',self.professional_window)])
    def focus_search(self):
        page=self.current_page()
        if page=='Журналы':entry=self.log_search_entry
        elif page=='Трафик':
            self.traffic_book.select(0);entry=self.traffic_search_entry
        else:
            if page!='Устройства':self.select('Устройства')
            entry=self.client_search_entry
        entry.focus_set();entry.selection_range(0,'end')
    def client_matches(self,d):
        a=self.app;m=a.meta(d.mac);q=self.client_query.get().strip().casefold()
        category=dt.classify(d,m,a.name(d),self.nodes)[0]
        return not q or q in ' '.join(str(v) for v in (a.name(d),d.name,d.model,d.ip_text,d.mac,category,m.get('group',''),m.get('owner',''),m.get('location',''))).casefold()
    def update_clients(self):
        a=self.app;g=self.client_filter.get();t=self.client_type.get();self.group.configure(values=['Все','Избранные']+a.cfg['groups']);rows=[];on=off=0
        for d in a.rows:
            m=a.meta(d.mac);group=m.get('group','Без группы')
            if not dt.in_group(m,g) or not self.client_matches(d):continue
            category,source=dt.classify(d,m,a.name(d),self.nodes)
            if t!=dt.FILTER_ALL and category!=t:continue
            on+=d.wan is True;off+=d.wan is False
            rows.append((d.mac,(a.name(d),self.type_icon(category)+' '+category+' · '+source,d.ip_text,d.mac,group,d.online_text,d.wan_text)))
        self.fill(self.ct,rows)
        self.type_summary.set(f'Устройств: {len(rows)}   •   Интернет: {on} разрешено / {off} заблокировано   •   Неизвестно: {len(rows)-on-off}')
    def type_action(self,on):
        a=self.app;t=self.client_type.get();g=self.client_filter.get()
        if not a.connected or a.busy:
            self.status.set('Дождитесь подключения или окончания текущей операции.');return
        if t in (dt.FILTER_ALL,dt.INFRA,dt.UNKNOWN):
            self.status.set('Выберите конкретный тип клиентских устройств. Роутеры, Mesh и неизвестные типы исключены.');return
        def current():
            return dt.targets([d for d in a.rows if self.client_matches(d)],t,g,on,a.meta,a.name,a.safe_block,a.protected,self.nodes)
        rows=current()
        if not rows:
            self.status.set('Нет подходящих устройств с подтверждённым состоянием доступа.');return
        host=a.cfg['host'];macs=[d.mac for d in rows]
        w=a.dialog(self.window);w.title('Управление интернетом по типу');w.geometry('590x390');w.transient(self.window);w.grab_set()
        f=ttk.Frame(w,padding=10);f.pack(fill='both',expand=True)
        verb='Включить' if on else 'Отключить'
        ttk.Label(f,text=f'{verb} интернет: {t} • {len(rows)}',font=('Segoe UI',14,'bold')).pack(anchor='w')
        ttk.Label(f,text=f'Группа: {g}. Учитывается текущий поиск. Проверьте список: автоматический тип может быть неточным. Защищённые устройства исключены.',wraplength=550).pack(anchor='w',pady=5)
        tree=self.table(f,[('name','Устройство',190),('ip','IP',125),('mac','MAC',140),('source','Тип определён',110)])
        self.fill(tree,[(d.mac,(a.name(d),d.ip_text,d.mac,dt.classify(d,a.meta(d.mac),a.name(d),self.nodes)[1])) for d in rows])
        def apply():
            if a.cfg['host']!=host or not a.connected or a.busy or set(macs)!={d.mac for d in current()}:
                self.status.set('Список или состояние сети изменились. Повторите выбор.');w.destroy();return
            w.destroy()
            if a.apply(macs,on):a.log(f'{verb} интернет по типу «{t}», группа «{g}»: запрос для {len(macs)} устройств')
        self.bar(f,[(verb+' интернет',apply),('Отмена',w.destroy)])
    def client_action(self,on):
        s=set(self.ct.selection());a=self.app
        rows=[d for d in a.rows if d.mac in s and (on or a.safe_block(d))]
        if not rows:self.status.set('Нет подходящих устройств.');return
        verb='Включить' if on else 'Отключить'
        if a.confirm('Управление доступом',verb+' интернет для '+str(len(rows))+' устройств?\n'+', '.join(a.name(d) for d in rows[:12]),parent=self.window):
            a.apply([d.mac for d in rows],on)
    def client_edit(self):
        return self.device_card()
    def mesh(self):
        p=self.pages['Mesh'];ttk.Label(p,text='Топология Mesh',font=('Segoe UI',14,'bold')).pack(anchor='w');self.mesh_note=tk.StringVar(value='Топология загружается автоматически.');ttk.Label(p,textvariable=self.mesh_note,wraplength=570).pack(anchor='w');self.mt=self.table(p,[('name','Узел',180),('ip','IP',115),('model','Модель',85),('clients','Клиенты',70),('link','Связь (API)',110)]);self.bar(p,[('Топология',lambda:self.work(api.topology,self.load_mesh)),('Найти / добавить',lambda:self.work(api.scan_nodes,self.scan_result)),('Открыть узел',self.open_node),('Статус добавления',self.check_add),('Клиенты узла',self.node_clients)])
    def load_mesh(self,data):
        self.nodes=api.mesh_nodes(data);self.fill(self.mt,[(n['ip'],(n['name'],n['ip'],n['model'],n['clients'],n['link'])) for n in self.nodes]);self.mesh_note.set(f'Роутеров в ответе: {len(self.nodes)}. Если узлы не перечислены, используйте веб-панель главного роутера.')
    def open_node(self):
        s=self.mt.selection()
        if s:self.open_web(s[0])
    def scan_result(self,rows):
        a=self.app;w=a.dialog(self.window);w.title('Добавление Mesh-узла');w.geometry('450x340');f=ttk.Frame(w,padding=10);f.pack(fill='both',expand=True);ttk.Label(f,text='Подключите совместимый новый узел рядом с главным роутером.',wraplength=390).pack(anchor='w');t=self.table(f,[('name','Узел',180),('mac','MAC',140)]);self.fill(t,[(n['mac'],(n['name'],n['mac'])) for n in rows]);location=tk.StringVar(value='Комната');ttk.Label(f,text='Расположение').pack(anchor='w');ttk.Entry(f,textvariable=location).pack(fill='x')
        def add():
            s=t.selection()
            if not s:return
            mac=s[0];loc=location.get()
            if a.confirm('Mesh','Добавить обнаруженный узел '+mac+'?',parent=w):w.destroy();self.mesh_mac=mac;self.work(lambda r:api.add_node(r,mac,loc),self.add_result)
        ttk.Button(f,text='Добавить выбранный узел',command=add,style='Accent.TButton').pack(fill='x',pady=4)
        if not rows:ttk.Label(f,text='Новых узлов не найдено.').pack(anchor='w')
    def add_result(self,d):
        st={'0':'добавлен по ответу API','1':'подключение','2':'синхронизация','3':'расширение','4':'ошибка'}.get(str(d.get('status')),'неизвестно');self.mesh_note.set('Mesh: '+st+'. Обновите топологию / статус.');self.app.log('Mesh: '+st)
    def check_add(self):
        if self.mesh_mac:self.work(lambda r:api.node_status(r,self.mesh_mac),self.add_result)
        else:self.status.set('Сначала запустите добавление узла.')
    def node_clients(self):
        s=self.mt.selection()
        if not s:return
        ip=s[0];node=next((n for n in self.nodes if n['ip']==ip),None)
        def read(r):
            data=r.api('misystem/devicelist');out=[]
            for x in data.get('list',[]):
                if not isinstance(x,dict):continue
                ip_match=any(str(x.get(k,''))==ip for k in ('apip','apIp','meshIp','nodeIp'))
                mac_match=bool(node and node['mac']) and any(str(x.get(k,'')).upper().replace('-',':')==node['mac'] for k in ('apmac','apMac','meshMac','nodeMac'))
                if ip_match or mac_match:out.append(x)
            return out
        def show(rows):
            w=self.app.dialog(self.window);w.title('Клиенты узла');w.geometry('520x360');f=ttk.Frame(w,padding=8);f.pack(fill='both',expand=True);t=self.text(f);self.showtext(t,rows or 'Привязка клиентов к узлу не передана API. Это не означает, что клиентов нет. Используйте веб-панель узла.')
        self.work(read,show)
    def speed(self):
        p=self.pages['Скорость'];a=self.app;self.auto=tk.BooleanVar(value=a.cfg.get('speed_auto',True));self.speed_summary=tk.StringVar(value='—');ttk.Label(p,textvariable=self.speed_summary,font=('Segoe UI',12,'bold')).pack(anchor='w');ttk.Checkbutton(p,text='Автоматический замер каждые 30 минут',variable=self.auto,command=self.auto_changed).pack(anchor='w');ttk.Label(p,text='LibreSpeed / Speedtest.net • автоматический или ручной выбор сервера. Задержка HTTP(S), не ICMP.',wraplength=550).pack(anchor='w');self.graph=tk.Canvas(p,height=135,highlightthickness=0,bg='#18292D' if a.cfg['dark'] else '#FFFFFF');self.graph.pack(fill='x',pady=4);self.graph.bind('<Configure>',lambda e:self.draw_graph());self.st=self.table(p,[('date','Дата / время',145),('d','↓ Мбит/с',90),('u','↑ Мбит/с',90),('l','HTTP(S), мс',100),('server','Сервер',180),('e','Результат',180)]);self.bar(p,[('Замер сейчас',self.measure),('Экспорт CSV',self.export_speed),('Обновить',self.update_speed),('Выбрать сервер',self.speed_server_window)]);self.speed_rows=[];self.speed_engine=tk.StringVar(value={'auto':'Авто','libre':'LibreSpeed','ookla':'Speedtest.net'}.get(a.cfg.get('speed_engine'),'Авто'));line=ttk.Frame(p);line.pack(fill='x',before=self.graph);ttk.Label(line,text='Сервис:').pack(side='left');engine=ttk.Combobox(line,textvariable=self.speed_engine,values=['Авто','LibreSpeed','Speedtest.net'],state='readonly',width=24);engine.pack(side='left',padx=4);engine.bind('<<ComboboxSelected>>',self.speed_engine_changed);self.speed_period=tk.StringVar(value='30 дней');period=ttk.Combobox(p,textvariable=self.speed_period,values=['24 часа','7 дней','30 дней'],state='readonly',width=12);period.pack(side='top',anchor='w',before=self.graph);period.bind('<<ComboboxSelected>>',lambda e:self.draw_graph())
    def speed_engine_changed(self,*args):
        modes={'Авто':'auto','LibreSpeed':'libre','Speedtest.net':'ookla'}
        self.app.cfg['speed_engine']=modes.get(self.speed_engine.get(),'auto')
        self.app.persist()
    def auto_changed(self):self.app.cfg['speed_auto']=self.auto.get();self.app.persist()
    def measure(self):
        a=self.app
        if not a.router or not a.connected:self.status.set('Сначала подключитесь к роутеру.');return
        if a.monitor.start(a.cfg['host'],a.cfg.get('speed_engine','auto'),a.cfg.get('speed_servers',{}).get(a.cfg.get('speed_engine','auto'),'')):self.status.set('Замер запущен.')
        else:self.status.set('Замер уже выполняется.')
    def update_speed(self):
        a=self.app
        try:details=a.monitor.history.detailed_rows(a.cfg['host']);rows=[r[:5] for r in details]
        except Exception:self.speed_summary.set('Ошибка чтения журнала');return
        self.speed_rows=rows;valid=[x for x in rows if x[1] is not None and not x[4]];self.speed_summary.set(('Замер выполняется · ' if a.monitor.running else '')+(f'↓ {valid[0][1]:.2f}   ↑ {valid[0][2]:.2f} Мбит/с' if valid else 'Нет успешных замеров')+f'   |   {len(rows)} за 30 дней');self.fill(self.st,[(str(i),(datetime.fromtimestamp(ts).strftime('%d.%m %H:%M:%S'),d if d is not None else '—',u if u is not None else '—',l if l is not None else '—',s or '—',e or 'OK')) for i,(ts,d,u,l,e,s) in enumerate(details)]);self.draw_graph()
        if self.current_page()=='Обзор' and hasattr(self,'over_resource'):self.render_over()
    def draw_graph(self):
        span={'24 часа':86400,'7 дней':604800,'30 дней':2592000}.get(self.speed_period.get() if hasattr(self,'speed_period') else '30 дней',2592000);graphs.chart(self.graph,getattr(self,'speed_rows',[]),[(1,'Загрузка','#28B8A6'),(2,'Отдача','#E5A447')],span,'Мбит/с',self.app.cfg['dark'],max_gap=3600)
    def export_speed(self):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.csv',filetypes=[('CSV','*.csv')],initialfile='speed-30days.csv')
        if path:
            try:self.app.monitor.history.export(self.app.cfg['host'],path);self.status.set('CSV сохранён.')
            except OSError:self.status.set('Не удалось сохранить CSV.')
    def reboot(self):
        a=self.app
        if a.confirm('Перезагрузка','Перезагрузить главный роутер? Интернет временно пропадёт у всех устройств.',parent=self.window):self.work(lambda r:r.api('xqsystem/reboot'),lambda d:self.app.log('Роутер: команда перезагрузки принята'))

    def extra_pages(self):
        a=self.app
        p=self.pages['Топология'];ttk.Label(p,text='Карта сети • подтверждённые данные Mesh',font=('Segoe UI',14,'bold')).pack(anchor='w');self.topo_canvas=tk.Canvas(p,bg='#18292D',highlightthickness=0);self.topo_canvas.pack(fill='both',expand=True);self.topo_canvas.bind('<Configure>',lambda e:self.draw_topology(self.topology_data) if hasattr(self,'topology_data') and self.topology_data else None);self.bar(p,[('Получить карту',lambda:self.work(api.topology,self.draw_topology)),('Интерактивная карта',self.network_map_window),('Mesh',lambda:self.select('Mesh'))])
        p=self.pages['Дети'];ttk.Label(p,text='Родительский контроль',font=('Segoe UI',14,'bold')).pack(anchor='w');self.child_text=self.text(p);self.bar(p,[('Отключить детей',lambda:a.group_action('Дети',False)),('Включить детей',lambda:a.group_action('Дети',True)),('Расписание',a.schedule_window),('Режимы',a.modes),('Изменить группы',lambda:self.select('Устройства')),('Обновить',self.refresh_children),('Правила уведомлений',self.watch_window)])
        traffic_page=self.pages['Трафик'];self.traffic_book=ttk.Notebook(traffic_page);self.traffic_book.pack(fill='both',expand=True);p=ttk.Frame(self.traffic_book,padding=4);analytics=ttk.Frame(self.traffic_book,padding=5);self.traffic_book.add(p,text='Текущий трафик');self.traffic_book.add(analytics,text='Аналитика за период');ttk.Label(p,text='Трафик устройств',font=('Segoe UI',14,'bold')).pack(anchor='w');self.traffic_summary=tk.StringVar(value='Ожидание данных');ttk.Label(p,textvariable=self.traffic_summary,wraplength=650).pack(anchor='w');line=ttk.Frame(p);line.pack(fill='x');ttk.Label(line,text='Единицы скорости API:').pack(side='left');self.rate_unit=tk.StringVar(value=a.cfg.get('rate_unit','bit/s'));cb=ttk.Combobox(line,textvariable=self.rate_unit,values=['bit/s','B/s'],width=8,state='readonly');cb.pack(side='left',padx=5);cb.bind('<<ComboboxSelected>>',lambda e:self.change_unit());ttk.Label(p,text='Счётчики объёма: накопительные, период неизвестен. Единицы скорости уточните по веб-панели.',style='Muted.TLabel',wraplength=600).pack(anchor='w');self.bar(p,[('Экспорт CSV',self.export_traffic),('Полный анализ',lambda:self.traffic_book.select(analytics)),('История скорости',lambda:self.select('Скорость')),('Обновить',lambda:self.work(self.read_traffic,self.show_traffic))]);self.traffic_graph=tk.Canvas(p,height=125,highlightthickness=0);self.traffic_graph.pack(fill='x',pady=4);self.traffic_graph.bind('<Configure>',lambda e:self.draw_traffic());self.traffic_search=tk.StringVar();self.traffic_search_entry=ttk.Entry(line,textvariable=self.traffic_search,width=13);self.traffic_search_entry.pack(side='right');ttk.Label(line,text='Поиск:').pack(side='right',padx=3);self.traffic=self.table(p,[('name','Устройство',155),('ip','IP',115),('mac','MAC',135),('d','↓ Мбит/с',80),('u','↑ Мбит/с',80),('totald','Получено',100),('totalu','Отправлено',100),('online','Время в сети',100),('signal','Сигнал (API)',95),('status','Статус',85)]);self.traffic_search.trace_add('write',lambda *args:self.render_traffic_table());self.traffic_sort=('down',True)
        for k in ('name','ip','mac','d','u','totald','totalu','online','signal','status'):self.traffic.heading(k,command=lambda k=k:self.sort_traffic(k))
        self.build_traffic_analytics(analytics);self.traffic_book.bind('<<NotebookTabChanged>>',lambda e:self.traffic_analytics_refresh_if_visible(),add='+')
        self.security_page(self.pages['Безопасность'])
        self.diag_page(self.pages['Диагностика'])
        self.journal_page(self.pages['Журналы'])
        p=self.pages['Система'];self.bar(p,[('Копия настроек',self.backup),('LAN / DHCP / DNS',self.lan_window),('Центр контроля',self.control_window),('Network Pro 7.1',self.professional_window)])
    def draw_topology(self,data):
        self.topology_data=data;c=self.topo_canvas;c.delete('all');nodes=api.mesh_nodes(data);w=max(400,c.winfo_width());h=max(220,c.winfo_height());c.create_rectangle(w/2-90,12,w/2+90,60,fill='#016660',outline='');c.create_text(w/2,36,text='Сеть '+self.app.cfg['host'],fill='white');y=88
        for n in nodes:
            if y+27>h:break
            c.create_line(24,y+12,45,y+12,fill='#28B8A6');c.create_text(55,y+12,anchor='w',text=str(n.get('name') or n.get('ip'))+'  •  '+str(n.get('ip','')),fill='#E8F3F1');y+=30
        c.create_line(24,60,24,max(60,y-18),fill='#28B8A6');c.create_text(8,h-8,anchor='sw',text='Список узлов; родительские связи не предполагаются. Полные данные — Mesh.',fill='#A5B9BB')
    def refresh_children(self):
        a=self.app;rows=[f'{a.name(d)} | {d.wan_text} | {d.online_text}' for d in a.rows if a.meta(d.mac).get('group')=='Дети'];self.showtext(self.child_text,'\n'.join(rows) or 'Группа «Дети» пуста. Назначьте устройства через раздел «Устройства».')
    def read_traffic(self,r):
        data=r.api('misystem/devicelist');status={}
        try:status=r.api('misystem/status')
        except RouterError:pass
        return tm.normalize(data,status,self.app.cfg.get('rate_unit','bit/s'))
    def change_unit(self):
        self.app.cfg['rate_unit']=self.rate_unit.get();self.app.persist();self.render_over();self.traffic_rows=[];self.fill(self.traffic,[]);self.draw_traffic();self.refresh_plan.select('Трафик',time.monotonic(),True);self.auto_refresh()
    def traffic_name(self,x):
        d=next((d for d in self.app.rows if d.mac==x['mac']),None);return self.app.name(d) if d else x['name']
    def show_traffic(self,data):
        self.traffic_rows=data;self.render_traffic_table();n=len(data);known=sum(x['download'] is not None for x in data);self.traffic_summary.set(f'Устройств: {n} · счётчики получены: {known} · сумма известных объёмов: {tm.volume(sum(x["download"] for x in data if x["download"] is not None)) if known else "—"} (загрузка)');self.draw_traffic()
    def sort_traffic(self,key):
        key={'d':'down','u':'up','totald':'download','totalu':'upload'}.get(key,key);old,rev=self.traffic_sort;self.traffic_sort=(key,not rev if old==key else key not in ('name','mac','status'));self.render_traffic_table()
    def render_traffic_table(self):
        key,reverse=self.traffic_sort;query=self.traffic_search.get().casefold().strip();rows=[x for x in self.traffic_rows if not query or query in (self.traffic_name(x)+' '+x['mac']+' '+x['ip']).casefold()];valid=[x for x in rows if x.get(key) is not None];missing=[x for x in rows if x.get(key) is None];valid.sort(key=lambda x:self.traffic_name(x).casefold() if key=='name' else str(x[key]).casefold() if key in ('ip','signal','status','mac') else x[key],reverse=reverse);self.fill(self.traffic,[(x['mac'],(self.traffic_name(x),x['ip'],x['mac'],tm.fmt(x['down']),tm.fmt(x['up']),tm.volume(x['download']),tm.volume(x['upload']),tm.duration(x['online']),x['signal'] or '—',x['status'])) for x in valid+missing])
    def draw_traffic(self):
        c=self.traffic_graph;c.delete('all');dark=self.app.cfg['dark'];c.configure(bg='#18292D' if dark else '#FFFFFF');fg='#A5B9BB' if dark else '#52696E';w=c.winfo_width();h=c.winfo_height();data=sorted([x for x in self.traffic_rows if x['down'] is not None],key=lambda x:x['down'],reverse=True)[:4];c.create_text(8,8,anchor='nw',text='Топ устройств · текущая загрузка',fill=fg)
        if not data:c.create_text(w/2,h/2,text='Нет подтверждённых данных',fill=fg);return
        peak=max([x['down'] for x in data]+[.001]);left=min(165,w*.37);right=max(left,w-82)
        for i,x in enumerate(data):
            y=30+i*22;c.create_text(8,y,anchor='w',text=self.traffic_name(x)[:22],fill=fg);c.create_rectangle(left,y-5,left+(right-left)*x['down']/peak,y+5,fill='#28B8A6',outline='');c.create_text(w-8,y,anchor='e',text=tm.fmt(x['down'],'Мбит/с'),fill=fg,font=('Segoe UI',8))
    def export_traffic(self):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.csv',initialfile='traffic.csv')
        if not path:return
        def safe(v):return "'"+v if v.lstrip().startswith(('=','+','-','@')) else v
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Имя','IP','MAC','Загрузка Мбит/с','Отдача Мбит/с','Получено байт','Отправлено байт','Время в сети сек','Статус']);w.writerows((safe(self.traffic_name(x)),safe(x['ip']),x['mac'],x['down'],x['up'],x['download'],x['upload'],x['online'],x['status']) for x in self.traffic_rows)
    def network_diag(self,automatic=False):
        a=self.app;host=a.cfg['host']
        if self.diag_busy:return False
        self.diag_busy=True;self.diag_serial+=1;serial=self.diag_serial
        if not automatic or not self.last_draw.get('Диагностика'):self.diag_summary.set('Проверка…')
        def worker():
            try:result=pro.diagnostics(host)
            except Exception:result='Не удалось завершить диагностику.'
            def finish():
                if not self.exists() or self.diag_serial!=serial:return
                self.diag_busy=False
                if a.cfg['host']==host:
                    self.show_diag(result);self.last_draw['Диагностика']=time.time()
            a.events.put(finish)
        threading.Thread(target=worker,daemon=True).start();return True
    def export_devices(self):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.csv',initialfile='devices.csv',filetypes=[('CSV','*.csv')]);
        if path:
            try:pro.export_devices(self.app,path);self.status.set('CSV сохранён.')
            except OSError:self.status.set('Не удалось записать CSV.')
    def backup(self):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.json',initialfile='network-pro-settings.json',filetypes=[('JSON','*.json')]);
        if path:
            try:pro.backup_config(self.app.cfg,path);self.status.set('Настройки программы сохранены. Это не резервная копия прошивки.')
            except OSError:self.status.set('Не удалось сохранить настройки.')

    def device_card(self):
        selected=self.ct.selection();a=self.app
        if not selected:return
        d=next((x for x in a.rows if x.mac==selected[0]),None)
        if d:return a.edit_device(d,parent=self.window)
    def tools_window(self):
        a=self.app;w=a.dialog(self.window);w.title('Сетевые инструменты');w.geometry('610x460');f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True)
        host=tk.StringVar(value=a.cfg['host']);ttk.Label(f,text='Локальный IPv4 (для DNS можно имя)').pack(anchor='w');ttk.Entry(f,textvariable=host).pack(fill='x');out=self.text(f);busy=[False]
        def run(kind):
            if busy[0]:return
            target=host.get().strip();busy[0]=True;self.showtext(out,'Выполняется…')
            def worker():
                try:result=smart.tool(kind,target)
                except Exception as e:result=str(e)
                def done():
                    busy[0]=False
                    if w.winfo_exists():self.showtext(out,result)
                a.events.put(done)
            threading.Thread(target=worker,daemon=True).start()
        self.bar(f,[(label,lambda k=k:run(k)) for label,k in [('Ping','ping'),('Traceroute','trace'),('DNS','dns'),('Порты','ports'),('ARP / соседи','arp'),('Wi-Fi сети','wifi')]])
        self.showtext(out,'Проверки предназначены для собственной локальной сети. ARP показывает только известные компьютеру соседние устройства, не полный скан сети.')
    def watch_window(self):
        a=self.app;w=a.dialog(self.window);w.title('Мониторинг и уведомления');w.geometry('640x480');f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);enabled=tk.BooleanVar(value=a.cfg.get('watch_enabled',True));notify=tk.BooleanVar(value=a.cfg.get('watch_notify',True));threshold=tk.StringVar(value=str(a.cfg.get('watch_minutes',5)));speed=tk.StringVar(value=str(a.cfg.get('watch_low_speed',10)))
        ttk.Checkbutton(f,text='Проверка связи каждые 60 секунд',variable=enabled).pack(anchor='w');ttk.Checkbutton(f,text='Уведомления в трее при сбоях и восстановлении',variable=notify).pack(anchor='w')
        for label,var in [('Сообщать о сбое через (минуты)',threshold),('Предупреждать о загрузке ниже (Мбит/с; 0 = выкл.)',speed)]:
            line=ttk.Frame(f);line.pack(fill='x',pady=2);ttk.Label(line,text=label).pack(side='left');ttk.Entry(line,textvariable=var,width=8).pack(side='right')
        t=self.text(f)
        def refresh():
            rows=a.watchdog.history.rows(a.cfg['host']);latest=a.watchdog.latest.get(a.cfg['host']);self.showtext(t,(smart.health_text(latest)+'\n\n' if latest else '')+'\n'.join(f'{datetime.fromtimestamp(ts):%d.%m %H:%M} | шлюз: {smart.state(g)} | интернет: {smart.state(i)} | DNS: {smart.state(d)}' for ts,g,i,d in rows) if rows else 'Нет проверок связи.')
        def save():
            try:
                n=int(threshold.get());v=float(speed.get());assert 1<=n<=60 and 0<=v<=10000
            except (ValueError,AssertionError):a.warn('Мониторинг','Введите 1–60 минут и 0–10000 Мбит/с.',parent=w);return
            a.cfg.update(watch_enabled=enabled.get(),watch_notify=notify.get(),watch_minutes=n,watch_low_speed=v);a.persist();refresh()
        def export():
            path=filedialog.asksaveasfilename(parent=w,defaultextension='.csv',initialfile='connection-history.csv');
            if path:a.watchdog.history.export(a.cfg['host'],path)
        self.bar(f,[('Сохранить правила',save),('Обновить журнал',refresh),('Экспорт CSV',export)]);refresh()
