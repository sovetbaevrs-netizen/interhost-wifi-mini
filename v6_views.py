"""Readable System and inline Wi-Fi management for the existing dashboard."""
import tkinter as tk
from tkinter import ttk, filedialog
from PIL import ImageTk
import control_api as api
import telemetry as tm
import network_v6 as v6
from router import RouterError
from datetime import datetime
import threading

class ViewsV6:
    def wifi(self):
        p=self.pages['Wi-Fi'];a=self.app;self.wifi_status=tk.StringVar(value='Настройки загружаются автоматически.');self.wifi_dirty=False;self.wifi_loading=False;self.wifi_key=None;self.wifi_image=None;self.wifi_secret={};self.wifi_stale=False
        title=ttk.Frame(p);title.pack(fill='x');ttk.Label(title,text='Беспроводная сеть',font=('Segoe UI',16,'bold')).pack(side='left');ttk.Button(title,text='Веб-настройки',command=self.open_web).pack(side='right');ttk.Label(p,textvariable=self.wifi_status,style='Muted.TLabel',wraplength=540).pack(anchor='w',pady=(0,5))
        self.wt=self.table(p,[('band','Диапазон',90),('ssid','Имя сети',150),('status','Состояние',80),('enc','Защита',85),('channel','Канал',55),('width','МГц',55)]);self.app.style.configure('Wifi.Treeview',rowheight=24);self.wt.configure(height=2,style='Wifi.Treeview');self.wt.master.pack_configure(expand=False);self.wt.bind('<<TreeviewSelect>>',self.wifi_select)
        footer=ttk.Frame(p);footer.pack(side='bottom',fill='x',pady=3);ttk.Button(footer,text='Применить Wi-Fi',style='Accent.TButton',command=self.wifi_apply).pack(side='left',padx=(0,4));ttk.Button(footer,text='Отменить правки',command=self.wifi_restore).pack(side='left');ttk.Button(footer,text='Обновить',command=lambda:self.work(api.wifi_info,self.load_wifi)).pack(side='right')
        body=ttk.Frame(p);body.pack(fill='both',expand=True);body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=0);body.rowconfigure(0,weight=1)
        form=ttk.Frame(body,style='Card.TFrame',padding=8);form.grid(row=0,column=0,sticky='nsew',padx=(0,5));qr=ttk.Frame(body,style='Card.TFrame',padding=6);qr.grid(row=0,column=1,sticky='nsew');self.wifi_name=tk.StringVar();self.wifi_pwd=tk.StringVar();self.wifi_on=tk.BooleanVar();self.wifi_hidden=tk.BooleanVar();self.wifi_show=tk.BooleanVar();self.wifi_info=tk.StringVar(value='Выберите диапазон');self.wifi_notice=tk.StringVar(value='Пароль не записывается на диск.')
        ttk.Label(form,text='Настройки',style='Card.TLabel',font=('Segoe UI',12,'bold')).pack(anchor='w');ttk.Label(form,text='Имя сети (SSID)',style='MutedCard.TLabel').pack(anchor='w');ttk.Entry(form,textvariable=self.wifi_name,width=12).pack(fill='x');ttk.Label(form,text='Пароль Wi-Fi',style='MutedCard.TLabel').pack(anchor='w',pady=(4,0));self.wifi_entry=ttk.Entry(form,textvariable=self.wifi_pwd,show='•',width=12);self.wifi_entry.pack(fill='x');ttk.Checkbutton(form,text='Показать пароль',variable=self.wifi_show,command=lambda:self.wifi_entry.configure(show='' if self.wifi_show.get() else '•')).pack(anchor='w');ttk.Checkbutton(form,text='Wi-Fi включён',variable=self.wifi_on).pack(anchor='w');ttk.Checkbutton(form,text='Скрыть SSID',variable=self.wifi_hidden).pack(anchor='w');ttk.Label(form,textvariable=self.wifi_info,style='MutedCard.TLabel',wraplength=235).pack(anchor='w',pady=3);ttk.Label(form,textvariable=self.wifi_notice,style='MutedCard.TLabel',wraplength=235).pack(anchor='w')
        ttk.Label(qr,text='Подключение по QR',style='Card.TLabel',font=('Segoe UI',11,'bold')).pack();self.qr_label=ttk.Label(qr,text='Введите пароль',style='Card.TLabel',anchor='center',justify='center',wraplength=155);self.qr_label.pack(expand=True);self.qr_note=tk.StringVar(value='');ttk.Label(qr,textvariable=self.qr_note,style='MutedCard.TLabel',wraplength=166,justify='center').pack();self.qr_save=ttk.Button(qr,text='Сохранить PNG',command=self.save_wifi_qr,state='disabled');self.qr_save.pack(side='bottom',fill='x',pady=(3,0),before=self.qr_label);self.wifi_qr_pending=None
        for var in (self.wifi_name,self.wifi_pwd,self.wifi_on,self.wifi_hidden):var.trace_add('write',self.wifi_change)
    def wifi_change(self,*args):
        if self.wifi_loading:return
        self.wifi_dirty=True
        if self.wifi_qr_pending is not None:self.window.after_cancel(self.wifi_qr_pending)
        self.wifi_qr_pending=self.window.after(120,self.update_wifi_qr)
    def wifi_select(self,event=None):
        sel=self.wt.selection()
        if not sel or self.wifi_loading:return
        key=sel[0]
        if key==self.wifi_key:return
        if self.wifi_dirty and not self.app.confirm('Wi-Fi','Отменить несохранённые изменения и выбрать другой диапазон?',parent=self.window):
            if self.wifi_key and self.wt.exists(self.wifi_key):self.wt.selection_set(self.wifi_key)
            return
        self.wifi_key=key;self.wifi_restore()
    def load_wifi(self,data):
        old_bsd=(self.wifi_data or {}).get('bsd');self.wifi_data=api.clean(data);radios={};secrets={};rows=[]
        for i,row in enumerate(data['info']):
            if not isinstance(row,dict):continue
            idx=api.radio_index(row);key=str(idx) if idx else 'unknown'+str(i)
            if key in radios:continue
            radios[key]=api.clean(row);secrets[key]=v6.wifi_password(row)
            rows.append((key,({1:'2,4 ГГц',2:'5 ГГц'}.get(idx,row.get('ifname','?')),row.get('ssid','—'),{'1':'Вкл','0':'Выкл'}.get(str(row.get('status')),'?'),self.enc_name(row.get('encryption')),self.radio_value(row.get('channel')),self.radio_value(row.get('bandwidth')))))
        if self.wifi_dirty and self.wifi_key in self.radios and (radios.get(self.wifi_key)!=self.radios.get(self.wifi_key) or secrets.get(self.wifi_key)!=self.wifi_secret.get(self.wifi_key) or str(old_bsd)!=str(data.get('bsd'))):self.wifi_stale=True
        self.radios=radios;self.wifi_secret=secrets;self.wifi_loading=True
        try:
            self.fill(self.wt,rows)
            if self.wifi_key not in radios and not self.wifi_dirty:self.wifi_key=next(iter(radios),None)
            if self.wifi_key in radios:self.wt.selection_set(self.wifi_key)
        finally:self.wifi_loading=False
        self.wifi_status.set('Объединение диапазонов: '+{'1':'включено','0':'выключено'}.get(str(data.get('bsd')),'неизвестно'))
        if not self.wifi_dirty:self.wifi_restore()
        elif self.wifi_stale:self.wifi_notice.set('Параметры изменились на роутере. Отмените правки перед записью.')
    @staticmethod
    def enc_name(value):return {'psk2':'WPA2','psk-mixed':'WPA/WPA2','psk':'WPA','sae':'WPA3','sae-mixed':'WPA2/WPA3','none':'Без защиты'}.get(value,value or '—')
    @staticmethod
    def radio_value(value):return 'Авто' if str(value)=='0' else str(value) if value is not None else '—'
    def wifi_restore(self):
        row=self.radios.get(self.wifi_key,{});self.wifi_loading=True
        try:
            self.wifi_name.set(row.get('ssid',''));self.wifi_pwd.set(self.wifi_secret.get(self.wifi_key,''));self.wifi_on.set(str(row.get('status'))=='1');self.wifi_hidden.set(str(row.get('hidden'))=='1');self.wifi_show.set(False);self.wifi_entry.configure(show='•')
        finally:self.wifi_loading=False
        self.wifi_dirty=False;self.wifi_stale=False;self.wifi_info.set('Защита: '+self.enc_name(row.get('encryption'))+' • Канал: '+self.radio_value(row.get('channel'))+' • Ширина: '+self.radio_value(row.get('bandwidth'))+(' МГц' if self.radio_value(row.get('bandwidth')).isdigit() else ''));self.wifi_notice.set('Пароль только в памяти.' if self.wifi_pwd.get() else 'Если пароль скрыт роутером, введите его вручную.');self.update_wifi_qr()
    def update_wifi_qr(self):
        self.wifi_qr_pending=None;self.wifi_image=None;self.qr_photo=None;self.qr_label.configure(image='',text='Введите пароль Wi-Fi');self.qr_save.configure(state='disabled');self.qr_note.set('')
        row=self.radios.get(self.wifi_key)
        if not row:return
        try:
            payload=v6.qr_payload(self.wifi_name.get(),self.wifi_pwd.get(),row.get('encryption'),self.wifi_hidden.get());self.wifi_image=v6.qr_image(payload,limit=145);self.qr_photo=ImageTk.PhotoImage(self.wifi_image,master=self.window);self.qr_label.configure(image=self.qr_photo,text='');self.qr_save.configure(state='normal');self.qr_note.set(('Предпросмотр новых настроек' if self.wifi_dirty else 'Сканируйте камерой телефона')+(' • WPA3: зависит от телефона' if row.get('encryption')=='sae' else '')+(' • Wi-Fi выключен' if not self.wifi_on.get() else ''))
        except ValueError as e:self.qr_note.set(str(e))
    def save_wifi_qr(self):
        if self.wifi_qr_pending is not None:self.window.after_cancel(self.wifi_qr_pending);self.wifi_qr_pending=None;self.update_wifi_qr()
        if self.wifi_image is None:return
        if not self.app.confirm('QR Wi-Fi','PNG содержит пароль сети в закодированном виде. Сохранить?',parent=self.window):return
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.png',initialfile='wifi-qr.png',filetypes=[('PNG','*.png')]);
        if path:v6.qr_image(v6.qr_payload(self.wifi_name.get(),self.wifi_pwd.get(),self.radios[self.wifi_key].get('encryption'),self.wifi_hidden.get()),limit=700).save(path)
    def wifi_apply(self):
        a=self.app;row=self.radios.get(self.wifi_key);idx=api.radio_index(row or {})
        if not idx or self.wifi_stale:self.status.set('Выберите поддерживаемый диапазон или отмените устаревшие правки.');return
        vals=(idx,self.wifi_name.get(),self.wifi_pwd.get(),self.wifi_on.get(),self.wifi_hidden.get(),row.get('ssid'))
        try:api.radio_params(row,*vals[1:5])
        except RouterError as e:a.warn('Wi-Fi',str(e),parent=self.window);return
        if a.confirm('Wi-Fi','Применить? Возможно отключение Wi-Fi и Mesh. Желательно подключение по кабелю.',parent=self.window):self.work(lambda r:api.configure_wifi(r,*vals),lambda d:self.after_wifi())
    def after_wifi(self):
        self.app.log('Wi-Fi: команда принята; требуется повторное чтение');self.clear_wifi();self.wifi_status.set('Команда принята. После восстановления связи данные обновятся.');self.refresh_plan.due=0
    def clear_wifi(self):
        if self.wifi_qr_pending is not None:self.window.after_cancel(self.wifi_qr_pending);self.wifi_qr_pending=None
        self.wifi_key=None;self.wifi_secret={};self.radios={};self.wifi_data=None;self.wifi_dirty=False;self.fill(self.wt,[]);self.wifi_restore()
    def system(self):
        p=self.pages['Система'];self.system_data={};self.system_vars={};self.sys_note=tk.StringVar(value='Ожидание данных роутера');ttk.Label(p,text='Система роутера',font=('Segoe UI',16,'bold')).pack(anchor='w');ttk.Label(p,textvariable=self.sys_note,style='Muted.TLabel').pack(anchor='w');metrics=ttk.Frame(p);metrics.pack(fill='x',pady=4)
        for i,(k,label) in enumerate([('model','Модель'),('version','Прошивка'),('host','IP роутера'),('uptime','Время работы')]):
            card=ttk.Frame(metrics,style='Card.TFrame',padding=6);card.grid(row=i//2,column=i%2,sticky='ew',padx=2,pady=2);metrics.columnconfigure(i%2,weight=1,uniform='sys');ttk.Label(card,text=label,style='MutedCard.TLabel').pack(anchor='w');v=self.system_vars[k]=tk.StringVar(value='—');ttk.Label(card,textvariable=v,style='Card.TLabel',font=('Segoe UI',12,'bold')).pack(anchor='w')
        self.sys_bars={};line=ttk.Frame(p);line.pack(fill='x');
        for i,(k,label) in enumerate([('cpu','Процессор'),('ram','Оперативная память')]):
            f=ttk.Frame(line,padding=4);f.grid(row=0,column=i,sticky='ew');line.columnconfigure(i,weight=1,uniform='sysbars');v=self.system_vars[k]=tk.StringVar(value='—');ttk.Label(f,text=label).pack(side='top',anchor='w');ttk.Label(f,textvariable=v).pack(anchor='w');self.sys_bars[k]=ttk.Progressbar(f,maximum=100);self.sys_bars[k].pack(fill='x')
        self.bar(p,[('Настройки',self.app.settings),('Перезагрузить',self.reboot),('Отчёт',self.report_window),('Веб-панель',self.open_web)])
        tabs=ttk.Notebook(p);tabs.pack(fill='both',expand=True,pady=4);network=ttk.Frame(tabs);detail=ttk.Frame(tabs);tabs.add(network,text='Сеть и оборудование');tabs.add(detail,text='Подробности API');self.sys_table=self.table(network,[('k','Параметр',200),('v','Значение',300)]);self.sys=self.text(detail);self.show_system({})
    def show_system(self,data):
        self.system_data=api.clean(data);s=v6.system_summary(self.system_data,self.app.cfg['host']);self.sys_note.set('Обновлено '+datetime.now().strftime('%H:%M:%S') if data else 'Ожидание данных роутера')
        for k,v in self.system_vars.items():v.set(tm.fmt(s[k],'%',0) if k in ('cpu','ram') else s[k])
        for k,b in self.sys_bars.items():b.configure(value=s[k] or 0)
        self.fill(self.sys_table,[(k,(label,s[k])) for k,label in [('wan','WAN IP'),('lan','LAN IP'),('mask','Маска'),('gateway','Шлюз провайдера'),('dns','DNS'),('dhcp','Диапазон DHCP'),('cores','Ядра CPU'),('frequency','Частота CPU (API)'),('temperature','Температура (API)'),('memory','Объём RAM (API)')]])
        d=dict(self.system_data)
        if isinstance(d.get('Система'),dict):d['Система']={k:v for k,v in d['Система'].items() if k not in ('dev','list')}
        self.showtext(self.sys,d or 'Нет данных')
    def report_window(self):
        a=self.app;w=a.dialog(self.window);w.title('Отчёт качества интернета');w.geometry('630x465');f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);period=tk.StringVar(value='30');top=ttk.Frame(f);top.pack(fill='x');ttk.Label(top,text='Период (дней)').pack(side='left');cb=ttk.Combobox(top,values=['1','7','30'],textvariable=period,state='readonly',width=6);cb.pack(side='left',padx=5);ttk.Label(f,text='TCP-доступность по выборочным проверкам. Пропуски мониторинга не считаются простоями.',wraplength=530,style='Muted.TLabel').pack(anchor='w');table=self.table(f,[('label','Показатель',300),('value','Значение',135)]);cache=[]
        def refresh(*_):
            cache[:]=v6.report_rows(a.monitor.history.rows(a.cfg['host']),a.watchdog.history.rows(a.cfg['host']),int(period.get()));self.fill(table,[(str(i),(k,v if v is not None else '—')) for i,(k,v) in enumerate(cache[0])])
        def export(kind):
            path=filedialog.asksaveasfilename(parent=w,defaultextension='.'+kind,initialfile='INTERHOST-network-report.'+kind,filetypes=[(kind.upper(),'*.'+kind)])
            if not path:return
            try:
                import report_v6
                (report_v6.xlsx if kind=='xlsx' else report_v6.pdf)(path,a.cfg['host'],*cache);self.status.set('Отчёт сохранён')
            except Exception as e:a.warn('Отчёт','Не удалось создать файл: '+str(e),parent=w)
        self.bar(f,[('Excel',lambda:export('xlsx')),('PDF',lambda:export('pdf')),('Обновить',refresh),('Закрыть',w.destroy)]);cb.bind('<<ComboboxSelected>>',refresh);refresh()
    def analyzer_window(self):
        import smart_tools
        a=self.app;w=a.dialog(self.window);w.title('Анализатор Wi-Fi');w.geometry('690x490');f=ttk.Frame(w,padding=10);f.pack(fill='both',expand=True);note=tk.StringVar(value='Сканирование через Wi-Fi адаптер Windows');ttk.Label(f,textvariable=note,wraplength=570).pack(anchor='w');canvas=tk.Canvas(f,height=115,highlightthickness=0,bg='#18292D' if a.cfg['dark'] else '#FFFFFF');canvas.pack(fill='x');table=self.table(f,[('ssid','SSID',190),('bssid','BSSID',155),('signal','Сигнал %',85),('channel','Канал',70),('band','Диапазон',95)]);busy=[False];cache=[]
        band=tk.StringVar(value='Все')
        ttk.Combobox(f,textvariable=band,values=('Все','2,4 ГГц','5 ГГц','6 ГГц'),state='readonly',width=12).pack(anchor='w',before=canvas)
        def draw(e=None):
            canvas.delete('all');width=canvas.winfo_width();height=canvas.winfo_height();counts={};signals={}
            for r in cache:
                channel=r['channel'];b=str(r['band'] or '')
                if channel is None:continue
                label=('6 ГГц' if '6' in b else '5 ГГц' if '5' in b else '2,4 ГГц' if '2' in b else 'Неизвестно')
                if band.get()!='Все' and band.get()!=label:continue
                key=(label,channel);counts[key]=counts.get(key,0)+1
                if r['signal'] is not None:signals[key]=max(signals.get(key,0),r['signal'])
            keys=sorted(counts,key=lambda k:(k[0],k[1]));fg='#A5B9BB' if a.cfg['dark'] else '#52696E'
            canvas.configure(bg='#18292D' if a.cfg['dark'] else '#FFFFFF')
            if not keys:canvas.create_text(width/2,height/2,text='Нет данных по каналам',fill=fg);return
            peak=max(counts.values());step=max(1,(width-20)/len(keys))
            for i,key in enumerate(keys):
                x=10+i*step;y=height-28;n=counts[key];canvas.create_rectangle(x+2,y-n/peak*(height-45),x+step-2,y,fill='#168F82',outline='')
                if key in signals:yy=y-signals[key]/100*(height-45);canvas.create_line(x+2,yy,x+step-2,yy,fill='#E5A447',width=2)
                if step>=20:canvas.create_text(x+step/2,y+9,text=str(key[1]),fill=fg,font=('Segoe UI',8))
                if step>=38:canvas.create_text(x+step/2,y+20,text=key[0].split()[0],fill=fg,font=('Segoe UI',7))
            canvas.create_text(5,4,anchor='nw',text='Столбцы — число BSSID; жёлтая отметка — максимум сигнала (%)',fill=fg,font=('Segoe UI',8))
        band.trace_add('write',lambda *_:draw())
        canvas.bind('<Configure>',draw)
        def read():
            if busy[0]:return
            busy[0]=True;note.set('Чтение соседних сетей…')
            def work():
                try:rows=v6.wifi_scan_parse(smart_tools.tool('wifi',a.cfg['host']));err=''
                except Exception:rows=[];err='Сканирование недоступно.'
                def done():
                    busy[0]=False
                    if not w.winfo_exists():return
                    cache[:]=rows;self.fill(table,[(str(i),(r['ssid'],r['bssid'],r['signal'] if r['signal'] is not None else '—',r['channel'] or '—',r['band'] or '—')) for i,r in enumerate(rows)]);note.set(err or (f'Найдено BSSID: {len(rows)}. График: видимые BSSID и максимум сигнала по диапазонам и каналам, не измерение загрузки эфира.' if rows else 'Нет данных. Проверьте Wi-Fi адаптер и разрешение Windows на определение местоположения.'));draw()
                a.events.put(done)
            threading.Thread(target=work,daemon=True).start()
        self.bar(f,[('Сканировать',read),('Закрыть',w.destroy)]);read()
    def device_notes(self,d):
        a=self.app;w=a.dialog(self.window);w.title('Инвентаризация устройства');f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);m=a.meta(d.mac);fields={}
        for k,label in [('owner','Владелец'),('location','Местоположение / кабинет'),('notes','Заметки')]:
            ttk.Label(f,text=label).pack(anchor='w');fields[k]=tk.StringVar(value=m.get(k,''));ttk.Entry(f,textvariable=fields[k],width=40).pack(fill='x',pady=(0,6))
        def save():
            m.update({k:v.get().strip()[:250] for k,v in fields.items()});a.persist();w.destroy()
        ttk.Button(f,text='Сохранить',style='Accent.TButton',command=save).pack(fill='x')
    def wake_device(self,d):
        if not self.app.confirm('Wake-on-LAN','Отправить локальный пакет пробуждения этому устройству?',parent=self.window):return
        try:v6.wake(d.mac);self.status.set('Пакет WOL отправлен. Устройство должно поддерживать Wake-on-LAN.')
        except Exception as e:self.status.set(str(e))
    def control_window(self):
        a=self.app;w=a.dialog(self.window);w.title('Центр контроля');w.geometry('520x400');f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);ttk.Label(f,text='Контроль сети и уведомления',font=('Segoe UI',14,'bold')).pack(anchor='w');ttk.Label(f,text='Уведомления, диагностика, расписание и отчёты. Действия над роутером требуют подтверждения.',wraplength=440).pack(anchor='w',pady=8)
        for text,cmd in [('Мониторинг связи и пороги',self.watch_window),('Расписание доступа',a.schedule_window),('Анализатор Wi-Fi',self.analyzer_window),('Отчёт качества интернета',self.report_window),('Резервная копия настроек',self.backup),('Автовосстановление и копии',self.guard_settings),('Telegram',self.telegram_settings)]:ttk.Button(f,text=text,command=lambda c=cmd:(w.destroy(),c())).pack(fill='x',pady=3)
    def draw_live(self):
        import graphs
        if not hasattr(self,'live_canvas'):return
        a=self.app;rows=a.live_history.live_rows(a.cfg['host'],a.cfg.get('rate_unit','bit/s'));dark=a.cfg['dark']
        if self.live_canvas.winfo_ismapped():graphs.chart(self.live_canvas,rows,[(1,'Загрузка','#28B8A6'),(2,'Отдача','#E5A447')],60,'Мбит/с',dark,max_gap=30)
        if self.live_resource.winfo_ismapped():graphs.chart(self.live_resource,[(t,None if c is None or c>1 else c*100,None if m is None or m>1 else m*100) for t,d,u,c,m in rows],[(1,'CPU','#28B8A6'),(2,'RAM','#E5A447')],60,'%',dark,max_gap=30)
    def fullscreen(self):
        root=self.app.root;root.attributes('-fullscreen',not bool(root.attributes('-fullscreen')));root.bind('<Escape>',lambda e:root.attributes('-fullscreen',False),add='+')
    def big_graph(self,mode):
        import graphs
        a=self.app;w=a.dialog(self.window);w.title('График реального времени');w.geometry('830x475');f=ttk.Frame(w,padding=8);f.pack(fill='both',expand=True);c=tk.Canvas(f,highlightthickness=0);c.pack(fill='both',expand=True)
        def draw():
            if not w.winfo_exists():return
            rows=a.live_history.live_rows(a.cfg['host'],a.cfg.get('rate_unit','bit/s'))
            if mode=='resources':graphs.chart(c,[(t,None if x is None or x>1 else x*100,None if y is None or y>1 else y*100) for t,d,u,x,y in rows],[(1,'CPU','#28B8A6'),(2,'RAM','#E5A447')],60,'%',a.cfg['dark'],max_gap=30)
            else:graphs.chart(c,rows,[(1,'Загрузка','#28B8A6'),(2,'Отдача','#E5A447')],60,'Мбит/с',a.cfg['dark'],max_gap=30)
            w.after(1000,draw)
        draw()
    def guard_settings(self):
        a=self.app;w=a.dialog(self.window);w.title('Автоматическое восстановление');w.grab_set();f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);host=a.cfg['host'];v=tk.BooleanVar(value=a.cfg.get('recovery_hosts',{}).get(host,False));b=tk.BooleanVar(value=a.cfg.get('daily_backup',False));ttk.Label(f,text='Защита и резервное копирование',font=('Segoe UI',13,'bold')).pack(anchor='w');ttk.Checkbutton(f,text='Ежедневная копия настроек программы (30 дней)',variable=b).pack(anchor='w',pady=6);ttk.Checkbutton(f,text='Разрешить автоматическую перезагрузку роутера',variable=v).pack(anchor='w');ttk.Label(f,text='Только если шлюз отвечает, а TCP и DNS недоступны не менее 5 минут. Не чаще раза в сутки, без активных таймеров. Может отключить сеть. API перезагрузки должен поддерживаться прошивкой. По умолчанию выключено.',wraplength=390).pack(anchor='w',pady=6)
        def save():
            if v.get() and not a.cfg.get('recovery_hosts',{}).get(host,False) and not a.confirm('Автовосстановление','Разрешить автоматическую перезагрузку этого роутера при длительном сбое? Это может прервать работу устройств.',parent=w):return
            a.cfg.setdefault('recovery_hosts',{})[host]=v.get();a.cfg['daily_backup']=b.get();a.persist();w.destroy()
        ttk.Button(f,text='Сохранить',style='Accent.TButton',command=save).pack(fill='x')
    def telegram_settings(self):
        import notify_v6
        import os
        from mini import credential
        a=self.app;w=a.dialog(self.window);w.title('Telegram • уведомления');w.grab_set();f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True);token=tk.StringVar(value=a.telegram_token);chat=tk.StringVar(value=a.telegram_chat);enabled=tk.BooleanVar(value=a.cfg.get('telegram_enabled',False));ttk.Label(f,text='Только исходящие уведомления',font=('Segoe UI',13,'bold')).pack(anchor='w');ttk.Label(f,text='Токен бота из BotFather').pack(anchor='w');ttk.Entry(f,textvariable=token,show='•',width=44).pack(fill='x');ttk.Label(f,text='Chat ID (боту необходимо отправить /start)').pack(anchor='w');ttk.Entry(f,textvariable=chat).pack(fill='x');ttk.Checkbutton(f,text='Отправлять события сети в Telegram',variable=enabled).pack(anchor='w',pady=4);ttk.Label(f,text='При включении имя роутера и текст события (включая имя нового устройства) передаются Telegram. Токен хранится в Windows Credential Manager.',wraplength=365).pack(anchor='w',pady=6);state=tk.StringVar(value='');ttk.Label(f,textvariable=state).pack(anchor='w')
        def test():
            t,c=token.get().strip(),chat.get().strip()
            if not notify_v6.valid(t,c):state.set('Проверьте токен и Chat ID');return
            state.set('Отправка…')
            def worker():
                ok=notify_v6.send(t,c,'INTERHOST Network Pro • проверка уведомлений');a.events.put(lambda:state.set('Сообщение отправлено' if ok else 'Не удалось отправить') if w.winfo_exists() else None)
            threading.Thread(target=worker,daemon=True).start()
        def save():
            t,c=token.get().strip(),chat.get().strip()
            if enabled.get() and not notify_v6.valid(t,c):state.set('Проверьте токен и Chat ID');return
            try:
                if os.name=='nt':credential('telegram-bot',t) if enabled.get() else credential('telegram-bot',delete=True)
                elif enabled.get():state.set('Хранение токена доступно только в Windows');return
            except Exception:state.set('Не удалось сохранить токен в Windows');return
            a.telegram_token=t if enabled.get() else '';a.telegram_chat=c if enabled.get() else '';a.cfg['telegram_enabled']=enabled.get();a.cfg['telegram_chat']=a.telegram_chat;a.persist();w.destroy()
        self.bar(f,[('Тест',test),('Сохранить',save),('Закрыть',w.destroy)])
