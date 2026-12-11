"""Professional edition UI: explicit local actions and background read-only probes."""
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog
import threading
import time
import webbrowser
from datetime import datetime
import ipaddress
import professional_core as pc
import device_types as dt
from keyboard_tools import copy_text
from router import local_address
import control_api as api
import network_v61 as nv
import lan_speed
from speed_servers import candidates
from ookla_engine import discover

class ProfessionalViews:
    def pro_dialog(self,title,size='650x480',parent=None):
        a=self.app;w=a.dialog(parent or self.window);w.title(title);w.geometry(size)
        f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True)
        return w,f

    def pro_task(self,w,fn,done,error):
        def worker():
            try:result=fn()
            except Exception as exc:
                msg=str(exc) or type(exc).__name__
                self.app.events.put(lambda: error(msg) if w.winfo_exists() else None)
            else:self.app.events.put(lambda:done(result) if w.winfo_exists() else None)
        threading.Thread(target=worker,daemon=True).start()

    def pro_refresh(self):
        a=self.app
        if a.tab.get() not in a.cfg['groups']+['Все','Избранные']:a.tab.set('Все')
        if self.client_filter.get() not in a.cfg['groups']+['Все','Избранные']:self.client_filter.set('Все')
        a.rebuild_tabs();a.render();self.update_clients();self.refresh_children()

    def professional_window(self):
        w,f=self.pro_dialog('INTERHOST NETWORK PRO 7.1','730x700')
        ttk.Label(f,text='Professional Edition',font=('Segoe UI',18,'bold')).pack(anchor='w')
        ttk.Label(f,text='Инструменты администратора • работают локально',style='Muted.TLabel').pack(anchor='w',pady=(0,10))
        modules=[
            ('Группы устройств',self.groups_window),('Чёрный список / карантин',self.guard_window),
            ('IP Scanner / Port Scanner',self.scanner_window),('Live Ping',self.live_ping_window),
            ('DNS Benchmark',self.dns_window),('IP-калькулятор',self.ipcalc_window),
            ('База производителей MAC',self.oui_window),('Импорт / экспорт устройств',self.inventory_window),
            ('Автоматизация',self.automation_window),('Центр уведомлений',self.notifications_window),
            ('Виджет сети',self.network_widget),('PIN при запуске',self.pin_window),
            ('Проверка обновлений',self.update_window),('Расширенные настройки роутера',self.router_options),
            ('Настройки программы',self.app.settings),('Диагностика и Wi-Fi',self.tools_window),('LAN Speed (два ПК)',self.lan_speed_window),('Колонки устройств',self.columns_window),('Network Monitor 24/7',self.availability_window),('Лимиты трафика',self.quota_window),('Тепловая карта',self.heatmap_window),('Архив / резервная копия',self.archive_window),('Центр отчётов',self.report_center),('Карта сети / здоровье',self.network_map_window)]
        grid=ttk.Frame(f);grid.pack(fill='both',expand=True)
        for i,(label,fn) in enumerate(modules):
            ttk.Button(grid,text=label,command=lambda fn=fn:(w.destroy(),fn())).grid(row=i//2,column=i%2,sticky='nsew',padx=4,pady=4)
            grid.columnconfigure(i%2,weight=1);grid.rowconfigure(i//2,weight=1)

    def groups_window(self):
        a=self.app;w,f=self.pro_dialog('Менеджер групп','630x420')
        host=a.cfg['host'];ttk.Label(f,text='Группы и расписания',font=('Segoe UI',14,'bold')).pack(anchor='w')
        t=self.table(f,[('name','Группа',220),('count','Устройств',95),('rules','Расписаний',100)])
        name=tk.StringVar();ttk.Entry(f,textvariable=name).pack(fill='x',pady=5)
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=580).pack(anchor='w')
        def refresh():
            self.fill(t,[(str(i),(g,sum(m.get('group','Без группы')==g for m in a.cfg['devices'].values()),sum(r.get('group')==g for r in a.cfg['rules']))) for i,g in enumerate(a.cfg['groups'])])
        def chosen():
            sel=t.selection()
            return str(t.item(sel[0],'values')[0]) if sel else ''
        t.bind('<<TreeviewSelect>>',lambda e:name.set(chosen()))
        def change(op):
            if a.cfg['host']!=host or a.busy:status.set('Профиль изменился или выполняется операция.');return
            old=chosen()
            if op!='add' and not old:return
            if op=='delete' and not a.confirm('Группы','Удалить группу? Устройства перейдут в «Без группы».',parent=w):return
            try:pc.group_change(a.cfg,op,old if op!='add' else '',name.get(),a.persist)
            except (ValueError,OSError) as exc:status.set(str(exc));return
            if op=='rename':
                if a.tab.get()==old:a.tab.set(name.get().strip())
                if self.client_filter.get()==old:self.client_filter.set(name.get().strip())
            self.pro_refresh();refresh();status.set('Сохранено.')
        self.bar(f,[('Создать',lambda:change('add')),('Переименовать',lambda:change('rename')),('Удалить',lambda:change('delete')),('Закрыть',w.destroy)])
        refresh()

    def client_context(self,e):
        row=self.ct.identify_row(e.y)
        if not row:return
        if row not in self.ct.selection():self.ct.selection_set(row)
        menu=tk.Menu(self.window,tearoff=False)
        for label,fn in [('Карточка',self.device_card),('Отключить выбранные',lambda:self.client_action(False)),('Включить выбранные',lambda:self.client_action(True)),('Чёрный список',self.guard_window),('Live Ping',self.live_ping_window),('История / производитель',self.device_history)]:
            menu.add_command(label=label,command=fn)
        d=next((d for d in self.app.rows if d.mac==row),None)
        if d:
            menu.add_separator()
            menu.add_command(label='Копировать IP',command=lambda:copy_text(self.window,d.ip_text))
            menu.add_command(label='Копировать MAC',command=lambda:copy_text(self.window,d.mac))
        menu.tk_popup(e.x_root,e.y_root)

    def selected_device(self):
        s=self.ct.selection()
        return next((d for d in self.app.rows if s and d.mac==s[0]),None)

    def device_history(self):
        a=self.app;d=self.selected_device()
        if not d:return
        w,f=self.pro_dialog('История устройства','650x440')
        ttk.Label(f,text=a.name(d)+' • '+d.mac,font=('Segoe UI',13,'bold')).pack(anchor='w')
        ttk.Label(f,text='Производитель: '+pc.vendor(d.mac,a.cfg.get('oui',{})),wraplength=600).pack(anchor='w',pady=5)
        t=self.table(f,[('date','Дата',150),('kind','Событие',140),('value','Данные',270)])
        events=a.meta(d.mac).get('events',[])
        self.fill(t,[(str(i),(datetime.fromtimestamp(e['ts']).strftime('%d.%m.%Y %H:%M:%S'),e['kind'],e.get('value',''))) for i,e in enumerate(reversed(events))])
        if not events:ttk.Label(f,text='История появится после новых событий.').pack(anchor='w')

    def guard_window(self):
        a=self.app;w,f=self.pro_dialog('Network Guard','700x500')
        host=a.cfg['host']
        ttk.Label(f,text='Чёрный список и карантин',font=('Segoe UI',14,'bold')).pack(anchor='w')
        enabled=tk.BooleanVar(value=a.cfg.get('guard_quarantine',False))
        ttk.Checkbutton(f,text='Карантин новых распознанных клиентов (не применяется к уже известным)',variable=enabled).pack(anchor='w')
        ttk.Label(f,text='Правила действуют при запущенной программе. Роутер, Mesh и защищённые устройства не блокируются; снять карантин можно здесь. Неопределённые типы не блокируются автоматически.',wraplength=650).pack(anchor='w',pady=6)
        t=self.table(f,[('name','Устройство',190),('mac','MAC',140),('rule','Правило',125),('wan','Интернет',100)])
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=650).pack(anchor='w')
        def valid():
            return a.cfg['host']==host and not a.busy
        def refresh():
            self.fill(t,[(d.mac,(a.name(d),d.mac,('Защищено' if a.protected(d) or dt.infrastructure(d,self.nodes) else {'blacklist':'Чёрный список','quarantine':'Карантин'}.get(a.meta(d.mac).get('guard_block'),'—')),d.wan_text)) for d in a.rows])
        def settings():
            if not valid():return
            if enabled.get() and not a.cfg.get('guard_quarantine') and not a.confirm('Карантин','Автоматически ограничивать интернет новым распознанным клиентам?',parent=w):enabled.set(False);return
            old=a.cfg.get('guard_quarantine',False);a.cfg['guard_quarantine']=enabled.get()
            if not a.persist():a.cfg['guard_quarantine']=old;enabled.set(old);return
            status.set('Настройка сохранена. Уже назначенный карантин снимается отдельно.')
        def change(mode):
            sel=t.selection()
            if not valid() or not sel:return
            d=next((d for d in a.rows if d.mac==sel[0]),None)
            if not d:return
            if mode!='remove' and not a.safe_block(d):status.set('Устройство защищено или недоступна безопасная блокировка.');return
            if not a.confirm('Network Guard',('Снять постоянное правило: ' if mode=='remove' else 'Назначить постоянное правило: ')+a.name(d)+'?',parent=w):return
            def work():
                m=a.meta(d.mac)
                if mode=='remove':m.pop('guard_block',None)
                else:m['guard_block']=mode
                a.cfg['skip'].pop(d.mac,None)
            try:pc.transaction(a.cfg,('devices','skip'),work,a.persist)
            except OSError as exc:status.set(str(exc));return
            a.next_auto=0;a.log('Network Guard: '+mode+' • '+a.name(d));refresh()
            status.set('Правило сохранено. Применение через существующий планировщик; внешняя блокировка автоматически не снимается.')
        self.bar(f,[('Сохранить карантин',settings),('В чёрный список',lambda:change('blacklist')),('В карантин',lambda:change('quarantine')),('Снять правило',lambda:change('remove')),('Обновить список',refresh),('Закрыть',w.destroy)])
        refresh()

    def scanner_window(self):
        a=self.app;w,f=self.pro_dialog('Network Scanner','670x480')
        host=a.cfg['host'];status=tk.StringVar(value='Сканирование только локального сегмента '+str(pc.local_net(host))+'; ICMP может быть заблокирован.')
        ttk.Label(f,textvariable=status,wraplength=620).pack(anchor='w')
        t=self.table(f,[('ip','IP / порт',150),('result','Результат',240),('ms','Задержка, мс',115)])
        line=ttk.Frame(f);line.pack(fill='x')
        ip=tk.StringVar(value=host);ports=tk.StringVar(value='22,53,80,443,445,8080,8443')
        ttk.Entry(line,textvariable=ip,width=17).pack(side='left');ttk.Entry(line,textvariable=ports).pack(side='left',fill='x',expand=True,padx=5)
        busy=[False]
        def finish(rows):
            busy[0]=False
            if a.cfg['host']!=host:status.set('Профиль изменился.');return
            self.fill(t,[(str(i),r) for i,r in enumerate(rows)]);status.set(f'Результатов: {len(rows)}. Отсутствие ICMP-ответа не доказывает отсутствие устройства.')
        def error(msg):busy[0]=False;status.set(msg)
        def run(mode):
            if busy[0] or a.cfg['host']!=host:return
            try:
                if mode=='ports':
                    addr=pc.target_ip(host,ip.get());values=[int(p.strip()) for p in ports.get().split(',')]
                else:addr=host;values=[]
            except Exception as exc:status.set(str(exc));return
            busy[0]=True;status.set('Выполняется проверка…')
            self.pro_task(w,lambda:[(p,s,'—') for p,s in pc.scan_ports(host,addr,values)] if mode=='ports' else [(ip,'ICMP-ответ',ms if ms is not None else '—') for ip,ms in pc.scan(host)],finish,error)
        self.bar(f,[('Сканировать /24',lambda:run('hosts')),('TCP-порты',lambda:run('ports')),('Закрыть',w.destroy)])

    def live_ping_window(self):
        a=self.app;w,f=self.pro_dialog('Live Ping','660x500')
        host=a.cfg['host'];d=self.selected_device()
        ip=tk.StringVar(value=d.ips[0] if d and d.ips else host)
        top=ttk.Frame(f);top.pack(fill='x');ttk.Label(top,text='Локальный IPv4').pack(side='left');ttk.Entry(top,textvariable=ip,width=18).pack(side='left',padx=5)
        alerts=tk.BooleanVar(value=False);ttk.Checkbutton(top,text='Оповещать о 3 потерях',variable=alerts).pack(side='left')
        status=tk.StringVar(value='Мониторинг остановлен.');ttk.Label(f,textvariable=status,wraplength=620).pack(anchor='w',pady=6)
        c=tk.Canvas(f,height=140,bg='#18292D',highlightthickness=0);c.pack(fill='x')
        t=self.table(f,[('time','Время',105),('status','Результат',200),('ms','мс',100)])
        samples=[];records=[];token=[0];running=[False];pending=[False];bad=[0]
        def draw():
            c.delete('all');width=max(c.winfo_width(),20);height=max(c.winfo_height(),20)
            vals=[ms for ok,ms in samples if ok and ms is not None]
            peak=max(vals+[1]);points=[]
            for i,(ok,ms) in enumerate(samples):
                x=8+i*(width-16)/max(1,len(samples)-1)
                if ok and ms is not None:
                    y=height-12-ms*(height-24)/peak
                    if points:c.create_line(points[-1][0],points[-1][1],x,y,fill='#28B8A6',width=2)
                    points.append((x,y));c.create_oval(x-2,y-2,x+2,y+2,fill='#28B8A6',outline='')
                else:points=[];c.create_line(x,height-6,x,height-16,fill='#F16B65',width=2)
        def stop():
            token[0]+=1;running[0]=False;status.set('Мониторинг остановлен.')
        def tick(gen,target):
            if not running[0] or gen!=token[0] or a.cfg['host']!=host:return
            pending[0]=True
            def done(result):
                pending[0]=False
                if gen!=token[0] or not running[0]:return
                ok,ms=result;samples.append(result);del samples[:-120];records.append((datetime.now().strftime('%H:%M:%S'),'Ответ' if ok else 'Нет ответа',ms if ms is not None else '—'));del records[:-120]
                s=pc.ping_stats(samples)
                status.set(f'Отправлено {s["sent"]} / ответов {s["received"]} • потери {s["loss"]}% • min/avg/max {s["min"]}/{s["avg"]}/{s["max"]} мс • jitter {s["jitter"]} мс')
                self.fill(t,[(str(i),r) for i,r in enumerate(reversed(records))]);draw()
                bad[0]=0 if ok else bad[0]+1
                if bad[0]==3 and alerts.get():
                    msg='Live Ping: 3 запроса без ответа от '+target;a.log(msg);a.telegram(msg,'device')
                    if a.tray and a.cfg.get('notify',True):
                        try:a.tray.notify(msg,'INTERHOST')
                        except Exception:pass
                w.after(1000,lambda:tick(gen,target))
            def error(msg):
                pending[0]=False
                if gen==token[0]:stop();status.set(msg)
            self.pro_task(w,lambda:pc.ping_once(target),done,error)
        def start():
            if running[0] or pending[0]:return
            try:target=pc.target_ip(host,ip.get())
            except Exception as exc:status.set(str(exc));return
            samples.clear();records.clear();bad[0]=0;running[0]=True;token[0]+=1;tick(token[0],target)
        c.bind('<Configure>',lambda e:draw())
        self.bar(f,[('Старт',start),('Стоп',stop),('Закрыть',w.destroy)])

    def dns_window(self):
        a=self.app;w,f=self.pro_dialog('DNS Benchmark','730x430')
        ttk.Label(f,text='Сравнение DNS по трём реальным запросам',font=('Segoe UI',14,'bold')).pack(anchor='w')
        t=self.table(f,[('name','Сервис',210),('first','DNS 1',110),('second','DNS 2',110),('ms','Медиана, мс',100),('ok','Ответов / 3',100)])
        status=tk.StringVar(value='Выберите тест; применение только после подтверждения.');ttk.Label(f,textvariable=status,wraplength=680).pack(anchor='w')
        busy=[False];host=a.cfg['host']
        def done(rows):
            busy[0]=False;self.fill(t,[(str(i),(n,first,second,ms if ms is not None else '—',count)) for i,(n,first,second,ms,count) in enumerate(rows)])
            status.set('Сравнение завершено. Первые строки — успешные и быстрые; фильтрация зависит от выбранного сервиса.')
        def error(msg):busy[0]=False;status.set(msg)
        def run():
            if not busy[0]:busy[0]=True;status.set('Проверяем DNS…');self.pro_task(w,pc.dns_benchmark,done,error)
        def select():
            sel=t.selection()
            if not sel:return
            vals=t.item(sel[0],'values');copy_text(w,str(vals[1])+' / '+str(vals[2]));status.set('DNS скопированы. Вставьте их в LAN / DHCP / DNS; запись только для подтверждённой конфигурации WAN.')
        self.bar(f,[('Сравнить',run),('Копировать пару',select),('Настройки DNS',lambda:(w.destroy(),self.lan_window())),('Закрыть',w.destroy)])

    def ipcalc_window(self):
        w,f=self.pro_dialog('IP-калькулятор','500x340')
        val=tk.StringVar(value=self.app.cfg['host']+'/24');ttk.Entry(f,textvariable=val).pack(fill='x')
        out=tk.StringVar();ttk.Label(f,textvariable=out,justify='left',wraplength=460).pack(anchor='w',pady=10)
        def calculate():
            try:
                n=ipaddress.IPv4Network(val.get(),strict=False)
                first=n.network_address+1 if n.prefixlen<31 else n.network_address
                last=n.broadcast_address-1 if n.prefixlen<31 else n.broadcast_address
                out.set(f'Сеть: {n}\nМаска: {n.netmask}\nBroadcast: {n.broadcast_address}\nДиапазон: {first} – {last}\nАдресов: {n.num_addresses}')
            except ValueError as exc:out.set(str(exc))
        self.bar(f,[('Рассчитать',calculate),('Копировать',lambda:copy_text(w,out.get()))]);calculate()

    def oui_window(self):
        a=self.app;w,f=self.pro_dialog('Производители MAC / OUI','600x340')
        d=self.selected_device();mac=tk.StringVar(value=d.mac if d else '')
        ttk.Label(f,text='Локальная база IEEE MA-L. Скачайте CSV один раз и импортируйте. MAC не передаются внешним сервисам.',wraplength=550).pack(anchor='w')
        ttk.Entry(f,textvariable=mac).pack(fill='x',pady=6);status=tk.StringVar(value=f'Записей: {len(a.cfg.get("oui",{}))}');ttk.Label(f,textvariable=status,wraplength=550).pack(anchor='w')
        def load():
            path=filedialog.askopenfilename(parent=w,filetypes=[('IEEE CSV','*.csv')])
            if not path:return
            def done(data):
                old=a.cfg.get('oui',{});a.cfg['oui']=data
                if not a.persist():a.cfg['oui']=old;status.set('Ошибка сохранения');return
                status.set(f'Импортировано {len(data)} записей.')
            self.pro_task(w,lambda:pc.read_oui(path),done,status.set)
        self.bar(f,[('Найти',lambda:status.set(pc.vendor(mac.get().strip(),a.cfg.get('oui',{})))),('Импорт CSV',load),('IEEE CSV',lambda:webbrowser.open('https://standards-oui.ieee.org/oui/oui.csv')),('Закрыть',w.destroy)])

    def inventory_window(self):
        a=self.app;w,f=self.pro_dialog('Инвентаризация устройств','560x270')
        ttk.Label(f,text='Перенос названий, групп, типов, владельцев и заметок между компьютерами. Не переносит пароли, таймеры или правила блокировки.',wraplength=520).pack(anchor='w')
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=520).pack(anchor='w',pady=12)
        host=a.cfg['host']
        def run(load):
            if a.busy or a.cfg['host']!=host:return
            path=filedialog.askopenfilename(parent=w,filetypes=[('JSON','*.json')]) if load else filedialog.asksaveasfilename(parent=w,defaultextension='.json',initialfile='inventory.json')
            if not path:return
            try:
                if load:
                    if not a.confirm('Инвентаризация','Объединить данные по MAC с текущим профилем?',parent=w):return
                    n=pc.import_inventory(a.cfg,path,a.persist);self.pro_refresh();status.set(f'Импортировано: {n}')
                else:pc.export_inventory(a.cfg,path);status.set('Экспорт завершён.')
            except Exception as exc:status.set(str(exc))
        self.bar(f,[('Импорт',lambda:run(True)),('Экспорт',lambda:run(False)),('Закрыть',w.destroy)])

    def automation_window(self):
        w,f=self.pro_dialog('Network Automation','590x440')
        ttk.Label(f,text='Правила автоматизации',font=('Segoe UI',14,'bold')).pack(anchor='w')
        ttk.Label(f,text='Время → ограничение группы; новое устройство → уведомление или карантин; сбой связи → мониторинг / восстановление. Настройки используют существующий планировщик и защиту устройств.',wraplength=540).pack(anchor='w',pady=8)
        for label,fn in [('Конструктор событийных правил',self.event_rules_window),('Расписание групп',self.app.schedule_window),('Карантин / постоянные правила',self.guard_window),('Оповещения и пороги',self.watch_window),('Автовосстановление',self.guard_settings),('Telegram',self.telegram_settings)]:
            ttk.Button(f,text=label,command=lambda fn=fn:(w.destroy(),fn())).pack(fill='x',pady=3)

    def notifications_window(self):
        self.select('Журналы')
        self.log_search.set('')
        self.log_kind.set('Все')
        self.refresh_logs()

    def network_widget(self):
        a=self.app;w,f=self.pro_dialog('INTERHOST • сеть','350x200')
        w.attributes('-topmost',True)
        label=tk.StringVar();ttk.Label(f,textvariable=label,font=('Segoe UI',13,'bold'),wraplength=310).pack(anchor='w')
        def tick():
            if not w.winfo_exists():return
            label.set(a.status.get()+'\n'+a.speed.get()+'\n'+a.summary.get())
            w.after(1500,tick)
        ttk.Button(f,text='Закрыть',command=w.destroy).pack(side='bottom',fill='x');tick()

    def pin_window(self):
        a=self.app;w,f=self.pro_dialog('PIN при запуске','520x270')
        ttk.Label(f,text='Локальная защита при запуске. Не заменяет пароль Windows и не защищает от пользователя с доступом к файлам приложения. Автозапуск с PIN требует ручного ввода.',wraplength=470).pack(anchor='w')
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=470).pack(anchor='w',pady=8)
        def change(remove=False):
            old=a.cfg.get('pin_lock',{})
            if old:
                current=simpledialog.askstring('PIN','Текущий PIN:',show='*',parent=w)
                if current is None:return
                if not pc.pin_valid(current,old):status.set('Неверный PIN.');return
            if remove:new={}
            else:
                pin=simpledialog.askstring('PIN','Новый PIN (4–12 цифр):',show='*',parent=w)
                if pin is None:return
                confirm=simpledialog.askstring('PIN','Повторите PIN:',show='*',parent=w)
                if pin!=confirm:status.set('PIN не совпадают.');return
                try:new=pc.pin_hash(pin)
                except ValueError as exc:status.set(str(exc));return
            a.cfg['pin_lock']=new
            if not a.persist():a.cfg['pin_lock']=old;status.set('Ошибка сохранения.');return
            status.set('PIN установлен.' if new else 'PIN отключён.')
        self.bar(f,[('Установить / изменить',change),('Отключить',lambda:change(True)),('Закрыть',w.destroy)])

    def update_window(self):
        w,f=self.pro_dialog('Обновление GitHub','530x260')
        status=tk.StringVar(value='Проверяем официальный репозиторий…');ttk.Label(f,textvariable=status,wraplength=480).pack(anchor='w',pady=12)
        link=[''];a=self.app;enabled=tk.BooleanVar(value=a.cfg.get('check_updates',False))
        def toggle():
            old=a.cfg.get('check_updates',False);a.cfg['check_updates']=enabled.get()
            if not a.persist():a.cfg['check_updates']=old;enabled.set(old)
        ttk.Checkbutton(f,text='Проверять новые релизы при запуске',variable=enabled,command=toggle).pack(anchor='w')
        def done(result):
            tag,url=result;link[0]=url
            status.set('Доступна версия '+tag if pc.version_tuple(tag)>pc.version_tuple('7.1') else 'Установлена актуальная или более новая версия: 7.1.')
        self.bar(f,[('Открыть релиз',lambda:webbrowser.open(link[0]) if link[0] else None),('Скачать с SHA-256',lambda:(w.destroy(),self.verified_update_window())),('Все релизы',lambda:webbrowser.open('https://github.com/sovetbaevrs-netizen/interhost-wifi-mini/releases')),('Закрыть',w.destroy)])
        self.pro_task(w,pc.latest_release,done,lambda msg:status.set('Не удалось проверить опубликованный релиз: '+msg))

    def router_options(self):
        w,f=self.pro_dialog('Расширенные настройки роутера','690x430')
        ttk.Label(f,text='Возможности прошивки MiWiFi',font=('Segoe UI',14,'bold')).pack(anchor='w')
        t=self.table(f,[('name','Функция',260),('status','Поддержка в приложении',320)])
        rows=[('LAN / DHCP / DNS','Подтверждённые форматы • редактор'),('Wi-Fi / Mesh','Поддерживаемые операции • редактор'),('QoS / ограничения скорости','Диагностика • запись через веб-панель'),('Резервирование IP / UPnP','Штатная веб-панель'),('Port forwarding / IPv6','Штатная веб-панель'),('Гостевая сеть / мощность / каналы','Штатная веб-панель'),('Журналы и конфигурация роутера','Штатная веб-панель, если доступны')]
        self.fill(t,[(str(i),r) for i,r in enumerate(rows)])
        self.bar(f,[('LAN / DNS',lambda:(w.destroy(),self.lan_window())),('Wi-Fi',lambda:(w.destroy(),self.select('Wi-Fi'))),('Веб-панель',self.open_web),('Закрыть',w.destroy)])

    def type_icon(self,category):
        return {'Телефон':'☎','Планшет':'▤','Компьютер':'▣','Телевизор':'▷','Камера':'◉','Принтер':'▧','Игровая приставка':'✚','Умный дом':'⌂','Роутер / Mesh':'⇄'}.get(category,'·')

    def restore_client_columns(self):
        configured=self.app.cfg.get('client_columns',[])
        all_columns=list(self.ct['columns'])
        valid=[c for c in all_columns if c in configured]
        if valid:self.ct.configure(displaycolumns=valid)

    def columns_window(self):
        a=self.app;w,f=self.pro_dialog('Колонки устройств','460x420')
        cols=list(self.ct['columns']);shown=list(self.ct['displaycolumns'])
        if shown==['#all']:shown=cols
        flags={c:tk.BooleanVar(value=c in shown) for c in cols}
        for c in cols:ttk.Checkbutton(f,text=self.ct.heading(c,'text'),variable=flags[c]).pack(anchor='w',pady=2)
        status=tk.StringVar();ttk.Label(f,textvariable=status).pack(anchor='w')
        def save():
            selected=[c for c in cols if flags[c].get()]
            if not selected:status.set('Оставьте хотя бы одну колонку.');return
            old=a.cfg.get('client_columns',[]);a.cfg['client_columns']=selected
            if not a.persist():a.cfg['client_columns']=old;status.set('Ошибка сохранения');return
            self.restore_client_columns();w.destroy()
        self.bar(f,[('Сохранить',save),('Все',lambda:[v.set(True) for v in flags.values()]),('Отмена',w.destroy)])

    def speed_server_window(self):
        a=self.app;w,f=self.pro_dialog('Сервер измерения скорости','690x460')
        mode=a.cfg.get('speed_engine','auto')
        provider=tk.StringVar(value='LibreSpeed' if mode=='libre' else 'Speedtest.net')
        ttk.Label(f,text='Выберите сервис и сервер из его актуального каталога. Автоматический режим игнорирует ручной выбор.',wraplength=640).pack(anchor='w')
        ttk.Combobox(f,textvariable=provider,state='readonly',values=['Speedtest.net','LibreSpeed']).pack(anchor='w',pady=5)
        t=self.table(f,[('name','Сервер',270),('endpoint','Адрес',330)])
        status=tk.StringVar(value='Нажмите «Получить список».');ttk.Label(f,textvariable=status,wraplength=640).pack(anchor='w')
        items=[];busy=[False];loaded=['']
        def mode_now():return 'libre' if provider.get()=='LibreSpeed' else 'ookla'
        def get():
            if busy[0]:return
            busy[0]=True;status.set('Получение каталога…');kind=mode_now()
            def fetch():
                if kind=='libre':return [(s.name,s.download) for s in candidates() if not s.cloudflare]
                return [(s.name,s.upload) for s in discover()]
            def done(rows):
                busy[0]=False;items[:]=rows;loaded[0]=kind
                self.fill(t,[(str(i),r) for i,r in enumerate(rows)])
                status.set(f'Найдено: {len(rows)}. Доступность проверяется во время замера.')
            def error(msg):busy[0]=False;status.set(msg)
            self.pro_task(w,fetch,done,error)
        def save(reset=False):
            kind=mode_now();sel=t.selection()
            if not reset and (not sel or loaded[0]!=kind or busy[0]):status.set('Получите список и выберите сервер.');return
            old=dict(a.cfg.get('speed_servers',{}));new=dict(old)
            if reset:new.pop(kind,None)
            else:new[kind]=items[int(sel[0])][1]
            a.cfg['speed_servers']=new
            if not a.persist():a.cfg['speed_servers']=old;status.set('Ошибка сохранения');return
            status.set('Автовыбор для сервиса восстановлен.' if reset else 'Сервер сохранён. Выберите этот сервис в основном окне.')
        self.bar(f,[('Получить список',get),('Выбрать сервер',save),('Автовыбор',lambda:save(True)),('Закрыть',w.destroy)])

    def lan_speed_window(self):
        a=self.app;w,f=self.pro_dialog('LAN Speed • тест между ПК','610x400')
        host=a.cfg['host'];peer=[None];busy=[False]
        ttk.Label(f,text='Запустите приёмник на другом ПК с INTERHOST Network Pro, затем введите его IP и одноразовый код. Передаётся 16 МиБ в каждом направлении, без выхода в интернет.',wraplength=560).pack(anchor='w')
        server_info=tk.StringVar(value='Приёмник не запущен.');ttk.Label(f,textvariable=server_info,wraplength=560).pack(anchor='w',pady=8)
        def stop():
            if peer[0]:peer[0].stop();peer[0]=None
            server_info.set('Приёмник остановлен.')
        def start():
            if peer[0] and not peer[0].stop_event.is_set():return
            if not a.confirm('LAN Speed','Открыть временный приёмник на локальном TCP-порту 48721 на две минуты?',parent=w):return
            try:peer[0]=lan_speed.Peer(host)
            except Exception as exc:server_info.set(str(exc));return
            p=peer[0];server_info.set(f'IP: {p.ip} • код: {p.token} • порт {lan_speed.PORT}')
            def expire():
                if peer[0] is p:stop()
            w.after(120000,expire)
        line=ttk.Frame(f);line.pack(fill='x')
        ttk.Button(line,text='Запустить приёмник',command=start).pack(side='left')
        ttk.Button(line,text='Остановить',command=stop).pack(side='left',padx=4)
        ttk.Button(line,text='Копировать код',command=lambda:copy_text(w,peer[0].token) if peer[0] else None).pack(side='left')
        ip=tk.StringVar();token=tk.StringVar()
        ttk.Label(f,text='IP второго ПК').pack(anchor='w',pady=(10,0));ttk.Entry(f,textvariable=ip).pack(fill='x')
        ttk.Label(f,text='Код приёмника').pack(anchor='w');ttk.Entry(f,textvariable=token).pack(fill='x')
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=560).pack(anchor='w',pady=8)
        def run():
            if busy[0] or host!=a.cfg['host']:return
            addr=ip.get().strip();code=token.get().strip();busy[0]=True;status.set('Замер…')
            def done(r):busy[0]=False;status.set(f'Загрузка: {r[0]} Мбит/с • отдача: {r[1]} Мбит/с (TCP, один поток)')
            def error(msg):busy[0]=False;status.set(msg)
            self.pro_task(w,lambda:lan_speed.measure(host,addr,code),done,error)
        w.bind('<Destroy>',lambda e:stop() if e.widget is w else None,add='+')
        self.bar(f,[('Измерить LAN',run),('Закрыть',w.destroy)])

    def event_rules_window(self):
        a=self.app;w,f=self.pro_dialog('Если → то • правила','690x500')
        host=a.cfg['host']
        ttk.Label(f,text='Выберите событие, тип устройства и действие.',font=('Segoe UI',14,'bold')).pack(anchor='w')
        events={v:k for k,v in pc.EVENTS.items()};actions={v:k for k,v in pc.ACTIONS.items()}
        event=tk.StringVar(value=next(iter(events)));action=tk.StringVar(value=next(iter(actions)))
        category=tk.StringVar(value=dt.FILTER_ALL);threshold=tk.StringVar(value='10')
        line=ttk.Frame(f);line.pack(fill='x',pady=5)
        ttk.Combobox(line,textvariable=event,values=list(events),state='readonly',width=24).pack(side='left',padx=3)
        ttk.Combobox(line,textvariable=category,values=(dt.FILTER_ALL,)+dt.TYPES,state='readonly',width=18).pack(side='left',padx=3)
        ttk.Combobox(f,textvariable=action,values=list(actions),state='readonly',width=35).pack(anchor='w',pady=3)
        row=ttk.Frame(f);row.pack(fill='x',pady=3);ttk.Label(row,text='Порог скорости (Мбит/с, только для события скорости)').pack(side='left');ttk.Entry(row,textvariable=threshold,width=8).pack(side='left',padx=5)
        t=self.table(f,[('event','Если',165),('category','Тип',125),('action','То',180),('enabled','Статус',90)])
        status=tk.StringVar(value='Повторный замер — через 60 секунд, не чаще раза в 15 минут на правило.');ttk.Label(f,textvariable=status,wraplength=650).pack(anchor='w')
        def refresh():
            self.fill(t,[(r['id'],(pc.EVENTS.get(r['event'],r['event']),r.get('category','—'),pc.ACTIONS.get(r['action'],r['action']),'Включено' if r.get('enabled',True) else 'Выключено')) for r in a.cfg.get('event_rules',[])])
        def mutate(fn):
            if a.cfg['host']!=host:status.set('Профиль изменился.');return
            try:pc.transaction(a.cfg,('event_rules',),fn,a.persist)
            except Exception as exc:status.set(str(exc));return
            refresh();status.set('Правила сохранены.')
        def add():
            try:r=pc.event_rule(events[event.get()],actions[action.get()],category.get(),threshold.get())
            except ValueError as exc:status.set(str(exc));return
            if len(a.cfg['event_rules'])>=30:status.set('Не более 30 правил на профиль.');return
            mutate(lambda:a.cfg['event_rules'].append(r))
        def selected():
            s=t.selection();return next((r for r in a.cfg['event_rules'] if s and r['id']==s[0]),None)
        def toggle():
            r=selected()
            if r:mutate(lambda:r.update(enabled=not r.get('enabled',True)))
        def remove():
            r=selected()
            if r:mutate(lambda:a.cfg['event_rules'].remove(r))
        self.bar(f,[('Добавить',add),('Включить / отключить',toggle),('Удалить',remove),('Закрыть',w.destroy)])
        refresh()
