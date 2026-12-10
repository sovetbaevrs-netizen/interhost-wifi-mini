"""Structured overview, security, diagnostics and journal widgets."""
import tkinter as tk
from tkinter import ttk, filedialog
from datetime import datetime
import csv
import network_v61 as n
import control_api as api
import pro_tools as pro
import smart_tools as smart
from router import RouterError

class Views61:
    def detail_table(self,p):
        self.over=self.table(p,[('group','Раздел',90),('key','Параметр',250),('value','Значение',290)])
        self.bar(p,[('Настройки LAN / DHCP / DNS',self.lan_window),('Веб-панель',self.open_web)])
    def show_details(self,data):
        self.fill(self.over,[(str(i),row) for i,row in enumerate(n.rows({k:v for k,v in data.items() if k in ('WAN','WLAN','LAN','DHCP')}))])
    def security_page(self,p):
        ttk.Label(p,text='Центр безопасности',font=('Segoe UI',16,'bold')).pack(anchor='w')
        self.security_summary=tk.StringVar(value='Ожидание данных');ttk.Label(p,textvariable=self.security_summary).pack(anchor='w',pady=4)
        book=ttk.Notebook(p);book.pack(fill='both',expand=True);main=ttk.Frame(book);details=ttk.Frame(book);book.add(main,text='Проверки');book.add(details,text='Параметры')
        self.security_text=self.table(main,[('test','Проверка',230),('state','Статус',115),('detail','Результат',300)]);self.sec_detail=self.table(details,[('group','Раздел',130),('key','Параметр',240),('value','Значение',260)])
        self.bar(p,[('Проверить',lambda:self.work(self.read_security,self.security_report)),('Устройства',lambda:self.select('Устройства')),('Настройки',self.app.settings),('Веб-панель',self.open_web)])
    def read_security(self,r):
        return pro.read_sections(r,[('Wi-Fi','xqnetwork/wifi_detail_all'),('Удалённый доступ','misystem/web_access_info'),('MAC-фильтр','xqnetwork/wifi_macfilter_info'),('Переадресация портов','xqnetwork/portforward')])
    def security_report(self,data):
        items=n.security(data,self.app.rows,self.app.meta);self.security_summary.set(f'Проверок: {len(items)}  •  Внимание: {sum(x[1]=="Внимание" for x in items)}  •  Неизвестно: {sum(x[1] in ("Нет данных","Требует проверки") for x in items)}')
        self.fill(self.security_text,[(str(i),row) for i,row in enumerate(items)]);self.fill(self.sec_detail,[(str(i),row) for i,row in enumerate(n.rows(data))])
        for tag,color in [('Норма','#168806'),('Внимание','#D89B40'),('Нет данных','#84979B')]:self.security_text.tag_configure(tag,foreground=color)
        for iid in self.security_text.get_children():self.security_text.item(iid,tags=(self.security_text.set(iid,'state'),))
    def diag_page(self,p):
        ttk.Label(p,text='Диагностика соединения',font=('Segoe UI',16,'bold')).pack(anchor='w');self.diag_summary=tk.StringVar(value='Ожидание проверки');ttk.Label(p,textvariable=self.diag_summary).pack(anchor='w',pady=4)
        self.diag=self.table(p,[('test','Проверка',200),('state','Статус',100),('value','Результат',290)])
        self.bar(p,[('Проверить сеть',self.network_diag),('API без пароля',lambda:self.app.diagnose(self.app.cfg['host'])),('QoS',self.app.qos_check),('Инструменты',self.tools_window),('Мониторинг',self.watch_window),('Wi-Fi анализ',self.analyzer_window),('Скорость',lambda:self.select('Скорость')),('DNS / LAN',self.lan_window)])
    def show_diag(self,result):
        if not isinstance(result,dict):self.diag_summary.set(str(result));return
        rows=[]
        for key,val in result.items():
            text=str(val);bad=any(x in text.casefold() for x in ('нет ответа','нет подтверждённых','ошибка','не удалось','недоступ'))
            rows.append((key,'Внимание' if bad else 'Ответ получен',text))
        self.diag_summary.set('Последняя проверка: '+datetime.now().strftime('%H:%M:%S'));self.fill(self.diag,[(str(i),x) for i,x in enumerate(rows)])
    def journal_page(self,p):
        ttk.Label(p,text='Журнал событий',font=('Segoe UI',16,'bold')).pack(anchor='w');f=ttk.Frame(p);f.pack(fill='x',pady=4);self.log_search=tk.StringVar();self.log_kind=tk.StringVar(value='Все');self.log_sort=('date',True);self.log_summary=tk.StringVar();ttk.Label(f,text='Поиск:').pack(side='left');self.log_search_entry=ttk.Entry(f,textvariable=self.log_search,width=18);self.log_search_entry.pack(side='left',padx=4);cb=ttk.Combobox(f,textvariable=self.log_kind,values=['Все','Ошибка','Доступ','Сеть','Событие'],state='readonly',width=12);cb.pack(side='left');ttk.Label(p,textvariable=self.log_summary).pack(anchor='w');self.logs=self.table(p,[('date','Дата и время',145),('kind','Категория',100),('msg','Событие',420)]);self.log_search.trace_add('write',lambda *_:self.refresh_logs());cb.bind('<<ComboboxSelected>>',lambda e:self.refresh_logs())
        for key in ('date','kind','msg'):self.logs.heading(key,command=lambda k=key:self.sort_logs(k))
        self.bar(p,[('Экспорт журнала',self.export_logs),('Экспорт устройств',self.export_devices),('История скорости',lambda:self.select('Скорость')),('Журнал связи',self.watch_window),('Отчёт',self.report_window)])
    def sort_logs(self,key):
        old,rev=self.log_sort;self.log_sort=(key,not rev if old==key else key=='date');self.refresh_logs()
    def refresh_logs(self):
        q=self.log_search.get().strip().casefold();kind=self.log_kind.get();key,reverse=self.log_sort;data=n.log_rows(self.app.cfg['history']);filtered=[r for r in data if (kind=='Все' or r[2]==kind) and (not q or q in r[3].casefold() or q in r[2].casefold())];idx={'date':1,'kind':2,'msg':3}[key];filtered.sort(key=lambda r:r[idx],reverse=reverse);self.log_visible=[(datetime.fromtimestamp(ts).strftime('%d.%m.%Y %H:%M:%S') if ts else '—',k,msg) for _,ts,k,msg in filtered];self.log_summary.set(f'Показано {len(filtered)} из {len(data)}');self.fill(self.logs,[(str(r[0]),v) for r,v in zip(filtered,self.log_visible)])
    def export_logs(self):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.csv',initialfile='events.csv')
        if not path:return
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Дата','Категория','Событие']);w.writerows(tuple("'"+v if v.lstrip().startswith(('=','+','-','@')) else v for v in row) for row in self.log_visible)
    def lan_window(self):
        self.work(lambda r:pro.read_sections(r,n.ENDPOINTS),self.lan_form)
    def lan_form(self,data):
        a=self.app;w=a.dialog(self.window);w.title('Настройки LAN, DHCP и DNS');w.geometry('560x490');p=ttk.Frame(w,padding=12);p.pack(fill='both',expand=True);book=ttk.Notebook(p);book.pack(fill='both',expand=True);lan=ttk.Frame(book,padding=10);dhcp=ttk.Frame(book,padding=10);dns=ttk.Frame(book,padding=10);book.add(lan,text='LAN');book.add(dhcp,text='DHCP');book.add(dns,text='DNS')
        current,mask=n.lan_address(data.get('LAN'));d=n.info(data.get('DHCP'));wan=n.info(data.get('WAN'))
        def field(parent,label,value):
            ttk.Label(parent,text=label).pack(anchor='w',pady=(6,0));v=tk.StringVar(value=str(value or ''));ttk.Entry(parent,textvariable=v).pack(fill='x');return v
        def submit(title,fn):
            if a.cfg.get('timers') or a.cfg.get('owned') or a.cfg.get('rules'):a.warn(title,'Сначала остановите расписания и активные временные блокировки.',parent=w);return
            if a.confirm(title,'Изменение сети может отключить интернет и управление. Убедитесь, что есть доступ по кабелю. Продолжить?',parent=w):
                self.work(fn,lambda result:(a.log(title+': команда принята; проверьте результат повторным чтением'),w.destroy(),a.warn(title,'Команда принята. Проверьте параметры после восстановления связи; при смене IP подключитесь к новому адресу.',parent=self.window)))
        ip=field(lan,'IP роутера',current);ttk.Label(lan,text='Маска: '+str(mask or 'нет данных')+' (запись поддерживается только для /24)',wraplength=430).pack(anchor='w',pady=8);ttk.Button(lan,text='Изменить LAN IP',style='Accent.TButton',state='normal' if current and mask=='255.255.255.0' else 'disabled',command=lambda:submit('LAN',lambda r,v=ip.get():n.set_lan(r,v,current))).pack(fill='x')
        start=field(dhcp,'Начало пула (последний октет)',d.get('start'));end=field(dhcp,'Конец пула (последний октет)',d.get('end'));lease=field(dhcp,'Срок аренды (например 12h)',d.get('leasetime'));enabled=tk.BooleanVar(value=str(d.get('ignore'))=='0');ttk.Checkbutton(dhcp,text='DHCP включён',variable=enabled).pack(anchor='w',pady=6);ttk.Button(dhcp,text='Применить DHCP',style='Accent.TButton',state='normal' if {'start','end','leasetime','ignore'}<=d.keys() else 'disabled',command=lambda:submit('DHCP',lambda r,values=(start.get(),end.get(),lease.get(),enabled.get()):n.set_dhcp(r,*values,d))).pack(fill='x')
        dn=wan.get('dns',[]);dn=dn if isinstance(dn,list) else str(dn).split();first=field(dns,'Первичный DNS',dn[0] if dn else wan.get('dns1'));second=field(dns,'Вторичный DNS',dn[1] if len(dn)>1 else wan.get('dns2'));auto=tk.BooleanVar(value=str(wan.get('peerdns'))=='1');ttk.Checkbutton(dns,text='DNS автоматически от провайдера',variable=auto).pack(anchor='w',pady=6);presets=ttk.Frame(dns);presets.pack(fill='x');
        for title,x,y in [('Cloudflare','1.1.1.1','1.0.0.1'),('Google','8.8.8.8','8.8.4.4'),('Quad9','9.9.9.9','149.112.112.112')]:ttk.Button(presets,text=title,command=lambda x=x,y=y:(first.set(x),second.set(y),auto.set(False))).pack(side='left',padx=2)
        ttk.Label(dns,text='WAN: '+str(wan.get('proto','—'))+' • запись DNS только для DHCP WAN с подтверждённым MTU; PPPoE/static — веб-панель.',wraplength=440).pack(anchor='w',pady=6);ttk.Button(dns,text='Применить DNS',style='Accent.TButton',state='normal' if wan.get('proto')=='dhcp' and str(wan.get('mtu','')).isdigit() else 'disabled',command=lambda:submit('DNS',lambda r,values=(first.get(),second.get(),auto.get()):n.set_dns(r,*values,wan))).pack(fill='x');ttk.Button(p,text='Расширенные настройки в веб-панели',command=self.open_web).pack(fill='x',pady=4)
