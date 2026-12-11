"""User-facing 7.1 modules, all local; no speculative router writes."""
import copy
import math
import time
import tkinter as tk
from tkinter import ttk,filedialog
from datetime import datetime,timedelta
from pathlib import Path
import network71 as n
import telemetry as tm
from traffic_history import WAN
from professional_core import transaction
from keyboard_tools import copy_text

class Network71Views:
    def availability_window(self):
        a=self.app;host=a.cfg['host'];w,f=self.pro_dialog('Network Monitor 24/7','780x530')
        ttk.Label(f,text='Постоянные проверки ICMP / TCP раз в минуту, пока программа работает. Три неудачи → уведомление; восстановление → уведомление.',wraplength=740).pack(anchor='w')
        line=ttk.Frame(f);line.pack(fill='x',pady=4)
        d=self.selected_device();name=tk.StringVar(value=a.name(d) if d else 'Роутер');ip=tk.StringVar(value=d.ips[0] if d and d.ips else host);method=tk.StringVar(value='ICMP');port=tk.StringVar(value='443')
        for label,var,width in [('Имя',name,16),('IP',ip,15),('Порт TCP',port,6)]:
            ttk.Label(line,text=label).pack(side='left',padx=2);ttk.Entry(line,textvariable=var,width=width).pack(side='left',padx=2)
        ttk.Combobox(line,textvariable=method,values=('ICMP','TCP'),state='readonly',width=6).pack(side='left')
        t=self.table(f,[('name','Устройство',155),('ip','IP / проверка',140),('state','Последний ответ',145),('ms','мс',60),('avail','Доступность 24ч',125),('count','Проб',65)])
        status=tk.StringVar(value='Нет ответа ICMP не доказывает отключение устройства.');ttk.Label(f,textvariable=status,wraplength=730).pack(anchor='w')
        health=tk.StringVar(value='Оценка доступности: недостаточно проверок.');ttk.Label(f,textvariable=health,wraplength=740).pack(anchor='w')
        busy=[False]
        def refresh():
            if a.cfg['host']!=host or not w.winfo_exists():return
            if busy[0]:return
            busy[0]=True
            def done(result):
                busy[0]=False;latest,stats=result
                rows=[]
                for r in a.cfg.get('availability_targets',[]):
                    id=r['id'];last=latest.get(id);s=stats.get(id,(0,None,None,None));state='Нет данных'
                    if last:state=('Устарело' if time.time()-last[0]>180 else 'Ответ' if last[1]==1 else 'Нет ответа' if last[1]==0 else 'Ошибка проверки')
                    rows.append((id,(r['name'],r['ip']+' / '+r['method']+((':'+str(r['port'])) if r['method']=='TCP' else ''),state,tm.fmt(last[2]) if last else '—',f'{100*s[1]/s[0]:.1f}%' if s[0] and s[1] is not None else '—',s[0])))
                self.fill(t,rows)
                score,covered,total=n.health_score(stats,[r['id'] for r in a.cfg.get('availability_targets',[])])
                health.set(('Оценка доступности за 24ч: '+str(score)+' / 100' if score is not None else 'Оценка доступности: недостаточно проверок')+f' • цели с ≥3 пробами: {covered}/{total}. Не SLA.')
                w.after(10000,refresh)
            def error(msg):busy[0]=False;status.set(msg);w.after(10000,refresh)
            self.pro_task(w,lambda:(a.availability.latest(host),a.availability.stats(host)),done,error)
        def add():
            if a.cfg['host']!=host:return
            try:
                r=n.new_target(host,name.get(),ip.get(),method.get(),port.get())
                if len(a.cfg['availability_targets'])>=n.MAX_TARGETS:raise ValueError('Максимум 32 цели.')
                transaction(a.cfg,('availability_targets',),lambda:a.cfg['availability_targets'].append(r),a.persist)
                a.n71_due=0;status.set('Цель добавлена.')
            except Exception as exc:status.set(str(exc))
        def remove():
            s=t.selection()
            if not s or host!=a.cfg['host']:return
            try:transaction(a.cfg,('availability_targets',),lambda:a.cfg['availability_targets'].__setitem__(slice(None),[r for r in a.cfg['availability_targets'] if r['id']!=s[0]]),a.persist);status.set('Цель удалена.')
            except Exception as exc:status.set(str(exc))
        def details():
            s=t.selection()
            if not s:return
            id=s[0];ww,ff=self.pro_dialog('История проверок','650x460',w)
            table=self.table(ff,[('time','Дата / время',175),('status','Результат',130),('ms','Задержка, мс',120)])
            def done(rows):self.fill(table,[(str(i),(datetime.fromtimestamp(ts).strftime('%d.%m %H:%M:%S'),'Ответ' if ok==1 else 'Нет ответа' if ok==0 else 'Ошибка проверки',tm.fmt(ms))) for i,(ts,ok,ms) in enumerate(rows[-1000:])])
            self.pro_task(ww,lambda:a.availability.history(host,id,7),done,lambda msg:status.set(msg))
        t.bind('<Double-1>',lambda e:details())
        self.bar(f,[('Добавить',add),('Удалить',remove),('История 7 дней',details),('Закрыть',w.destroy)]);refresh()

    def quota_window(self):
        a=self.app;host=a.cfg['host'];w,f=self.pro_dialog('Traffic Control • лимиты','790x520')
        ttk.Label(f,text='Суточные, недельные и месячные лимиты наблюдаемого объёма. Уведомления 80/90/100%. Группа рассчитывается по текущей принадлежности устройств. Автоматическое отключение не выполняется.',wraplength=750).pack(anchor='w')
        scope=tk.StringVar(value='WAN');key=tk.StringVar();period=tk.StringVar(value='Сутки');gb=tk.StringVar(value='100')
        line=ttk.Frame(f);line.pack(fill='x',pady=4)
        ttk.Combobox(line,textvariable=scope,values=n.SCOPES,state='readonly',width=11).pack(side='left')
        options={};box=ttk.Combobox(line,textvariable=key,state='readonly',width=29);box.pack(side='left',padx=3,fill='x',expand=True)
        ttk.Combobox(line,textvariable=period,values=n.PERIODS,state='readonly',width=9).pack(side='left')
        ttk.Entry(line,textvariable=gb,width=8).pack(side='left',padx=3);ttk.Label(line,text='ГБ').pack(side='left')
        def choices(*_):
            options.clear()
            if scope.get()=='Устройство':options.update({a.name(d)+' · '+d.mac:d.mac for d in a.rows});options.update({m:m for m in a.cfg['devices'] if m not in options.values()})
            elif scope.get()=='Группа':options.update({g:g for g in a.cfg['groups']})
            else:options['WAN роутера']=''
            box.configure(values=list(options));key.set(next(iter(options),''))
        scope.trace_add('write',choices);choices()
        t=self.table(f,[('scope','Объект',180),('period','Период',85),('limit','Лимит ГБ',85),('used','Наблюдалось',115),('pct','% лимита',80),('coverage','Интервалы',85)])
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=740).pack(anchor='w')
        busy=[False]
        def refresh():
            if busy[0] or host!=a.cfg['host']:return
            rules=copy.deepcopy(a.cfg['traffic_limits']);devices=copy.deepcopy(a.cfg['devices']);busy[0]=True
            def done(rows):
                busy[0]=False;results={r['id']:r for r in rows}
                self.fill(t,[(r['id'],(r['key'] or 'WAN',r['period'],r['gb'],tm.volume(results.get(r['id'],{}).get('used')),tm.fmt(results.get(r['id'],{}).get('percent'),'%'),results.get(r['id'],{}).get('intervals',0))) for r in rules])
                status.set('Данные не являются биллингом. Пропуски могут занижать потребление.')
            def error(msg):busy[0]=False;status.set(msg)
            self.pro_task(w,lambda:[n.quota(a.traffic_history,host,r,devices) for r in rules],done,error)
        def add():
            if host!=a.cfg['host']:return
            try:
                if len(a.cfg['traffic_limits'])>=n.MAX_LIMITS:raise ValueError('Максимум 30 лимитов.')
                r=n.new_limit(scope.get(),options.get(key.get(),''),period.get(),gb.get())
                transaction(a.cfg,('traffic_limits',),lambda:a.cfg['traffic_limits'].append(r),a.persist);a.n71_quota_due=0;refresh()
            except Exception as exc:status.set(str(exc))
        def remove():
            s=t.selection()
            if not s or host!=a.cfg['host']:return
            try:transaction(a.cfg,('traffic_limits',),lambda:a.cfg['traffic_limits'].__setitem__(slice(None),[r for r in a.cfg['traffic_limits'] if r['id']!=s[0]]),a.persist);refresh()
            except Exception as exc:status.set(str(exc))
        self.bar(f,[('Добавить лимит',add),('Удалить',remove),('Обновить',refresh),('Устройства',lambda:(w.destroy(),self.select('Устройства')))]);refresh()

    def heatmap_window(self):
        a=self.app;host=a.cfg['host'];w,f=self.pro_dialog('Traffic Heatmap • сравнение','860x490')
        line=ttk.Frame(f);line.pack(fill='x')
        period=tk.StringVar(value='7');ttk.Label(line,text='Дней').pack(side='left');ttk.Combobox(line,textvariable=period,state='readonly',values=('1','7','30','90'),width=6).pack(side='left',padx=5)
        names={'Все устройства':'' ,'WAN (роутер)':WAN};names.update({a.name(d)+' · '+d.mac:d.mac for d in a.rows})
        scope=tk.StringVar(value='Все устройства');ttk.Combobox(line,textvariable=scope,state='readonly',values=list(names)).pack(side='left',fill='x',expand=True)
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=810).pack(anchor='w',pady=5)
        c=tk.Canvas(f,height=300,highlightthickness=0);c.pack(fill='both',expand=True)
        cache={};busy=[False]
        def draw(*_):
            c.delete('all');dark=a.cfg['dark'];bg='#18292D' if dark else '#FFFFFF';fg='#E8F3F1' if dark else '#172C31';c.configure(bg=bg)
            width=c.winfo_width();height=c.winfo_height();dx=max(9,(width-58)/24);dy=max(18,(height-55)/7);peak=max([v[0] for v in cache.values()]+[1])
            for i,day in enumerate(('Пн','Вт','Ср','Чт','Пт','Сб','Вс')):
                c.create_text(22,26+i*dy+dy/2,text=day,fill=fg)
                for hour in range(24):
                    x=45+hour*dx;y=26+i*dy;value=cache.get((i,hour));color=('#304247' if dark else '#DCE5E4') if value is None else ('#BDE3DA','#83CEBB','#42A994','#168F82','#016660')[min(4,int(value[0]/peak*5))]
                    tag=f'cell-{i}-{hour}';c.create_rectangle(x+1,y+1,x+dx-1,y+dy-1,fill=color,outline='',tags=tag)
                    def hover(e,i=i,hour=hour,value=value):status.set(f'{("Пн","Вт","Ср","Чт","Пт","Сб","Вс")[i]} {hour:02d}:00 — '+(tm.volume(value[0])+f' в среднем, часов с данными: {value[1]}' if value else 'Нет данных'))
                    c.tag_bind(tag,'<Enter>',hover)
            for hour in range(0,24,3):c.create_text(45+(hour+.5)*dx,12,text=f'{hour:02d}',fill=fg)
            c.create_text(45,height-12,anchor='w',text='Серый = нет данных · бирюзовый = наблюдаемый объём, интенсивность относительно максимума',fill=fg,font=('Segoe UI',8))
        summary=tk.StringVar();ttk.Label(f,textvariable=summary,wraplength=810).pack(anchor='w')
        def refresh():
            if busy[0] or host!=a.cfg['host']:return
            busy[0]=True;end=int(time.time())+1;start=end-int(period.get())*86400;mac=names[scope.get()];status.set('Чтение истории…')
            def done(result):
                busy[0]=False;heat,comp=result;cache.clear();cache.update(heat);draw();cur,prev,pct,cs,ps=comp
                summary.set(f'Текущий период: {tm.volume(cur)} ({cs} снимков) • предыдущий: {tm.volume(prev)} ({ps} снимков) • изменение: {tm.fmt(pct,"%")} (сравнение наблюдаемых объёмов)')
                status.set('Наведение на ячейку показывает подробности.')
            def error(msg):busy[0]=False;status.set(msg)
            self.pro_task(w,lambda:(n.heatmap(a.traffic_history,host,start,end,mac),n.comparison(a.traffic_history,host,start,end,mac)),done,error)
        c.bind('<Configure>',draw);self.bar(f,[('Обновить',refresh),('Закрыть',w.destroy)]);refresh()

    def archive_window(self):
        a=self.app;w,f=self.pro_dialog('Network Archive','610x380')
        ttk.Label(f,text='Срок хранения истории трафика и новых проверок доступности. Остальные прежние журналы — 30 дней. Уменьшение срока приводит к удалению старых данных при следующем сборе.',wraplength=560).pack(anchor='w')
        days=tk.StringVar(value=str(a.cfg.get('traffic_days',30)));ttk.Combobox(f,textvariable=days,values=tuple(map(str,n.DAYS)),state='readonly').pack(anchor='w',pady=6)
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=560).pack(anchor='w',pady=5)
        def save():
            new=int(days.get());old=a.cfg.get('traffic_days',30)
            if new<old and not a.confirm('Архив','Уменьшить срок хранения? Старые данные будут удалены.',parent=w):days.set(str(old));return
            a.cfg['traffic_days']=new
            if not a.persist():a.cfg['traffic_days']=old;days.set(str(old));return
            a.traffic_history.retention=new*86400;status.set('Срок хранения сохранён.')
        def backup():
            path=filedialog.asksaveasfilename(parent=w,defaultextension='.zip',initialfile='INTERHOST-full-backup.zip',filetypes=[('ZIP','*.zip')])
            if not path:return
            cfg=copy.deepcopy(a.cfg);status.set('Создание архива…')
            self.pro_task(w,lambda:n.archive(a.traffic_history.path.parent,path,cfg),lambda _:status.set('Архив сохранён: '+path),status.set)
        ttk.Label(f,text='Полная локальная копия: настройки и базы SQLite. Пароли Windows и PIN не включаются. ZIP содержит сведения о локальной сети — храните его безопасно.',wraplength=560).pack(anchor='w',pady=8)
        self.bar(f,[('Сохранить срок',save),('Создать ZIP',backup),('Закрыть',w.destroy)])

    def report_center(self):
        a=self.app;host=a.cfg['host'];w,f=self.pro_dialog('Report Center','640x360')
        ttk.Label(f,text='Отчёты WAN в Excel и PDF: наблюдаемые объёмы, пики, количество измерений. Автоматически создаются за предыдущие завершённые сутки и месяц при работающей программе.',wraplength=590).pack(anchor='w')
        enabled=tk.BooleanVar(value=a.cfg.get('auto_reports',False));status=tk.StringVar()
        def toggle():
            old=a.cfg.get('auto_reports',False);a.cfg['auto_reports']=enabled.get()
            if not a.persist():a.cfg['auto_reports']=old;enabled.set(old)
            a.n71_report_due=0
        ttk.Checkbutton(f,text='Автоматические локальные отчёты',variable=enabled,command=toggle).pack(anchor='w',pady=8)
        ttk.Label(f,textvariable=status,wraplength=590).pack(anchor='w')
        def make(days):
            folder=filedialog.askdirectory(parent=w)
            if not folder:return
            end=int(time.time())+1;start=end-days*86400;label='INTERHOST-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+str(days)+'d'
            status.set('Создаём отчёты…');self.pro_task(w,lambda:n.report_files(a.traffic_history,host,start,end,folder,label),lambda r:status.set('Сохранено:\n'+'\n'.join(r)),status.set)
        def open_folder():
            folder=a.traffic_history.path.parent/'reports'/host;folder.mkdir(parents=True,exist_ok=True)
            import os
            if os.name=='nt':os.startfile(folder)
            else:status.set(str(folder))
        self.bar(f,[('Отчёт 24 часа',lambda:make(1)),('Отчёт 30 дней',lambda:make(30)),('Папка автоотчётов',open_folder),('Качество интернета',lambda:(w.destroy(),self.report_window())),('Закрыть',w.destroy)])

    def network_map_window(self):
        a=self.app;host=a.cfg['host'];w,f=self.pro_dialog('Network Map / Health','850x590')
        ttk.Label(f,text='Интерактивный реестр сети. Связи между клиентами и Mesh не предполагаются; нажмите на устройство для карточки.',wraplength=800).pack(anchor='w')
        status=tk.StringVar();ttk.Label(f,textvariable=status,wraplength=800).pack(anchor='w')
        query=tk.StringVar();ttk.Entry(f,textvariable=query).pack(fill='x',pady=5)
        body=ttk.Frame(f);body.pack(fill='both',expand=True);c=tk.Canvas(body,highlightthickness=0);sb=ttk.Scrollbar(body,command=c.yview);c.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');c.pack(fill='both',expand=True)
        def draw(*_):
            if a.cfg['host']!=host:return
            c.delete('all');dark=a.cfg['dark'];bg='#18292D' if dark else '#FFFFFF';fg='#E8F3F1' if dark else '#172C31';c.configure(bg=bg);width=max(c.winfo_width(),400)
            c.create_rectangle(width/2-100,10,width/2+100,55,fill='#016660',outline='');c.create_text(width/2,32,text='Роутер '+host,fill='white')
            rows=[d for d in a.rows if query.get().casefold() in (a.name(d)+' '+d.ip_text+' '+d.mac).casefold()]
            cols=max(1,int(width/165));cw=width/cols
            for i,d in enumerate(rows):
                x=(i%cols+.5)*cw;y=85+i//cols*70;tag='device'+str(i)
                c.create_rectangle(x-cw/2+5,y,x+cw/2-5,y+59,fill='#101C20' if dark else '#F3F6F5',outline='#168F82' if d.online is True else '#829AAB',tags=tag)
                c.create_text(x,y+17,text=a.name(d)[:20],fill=fg,tags=tag);c.create_text(x,y+38,text=d.ip_text[:22],fill=fg,font=('Segoe UI',8),tags=tag)
                c.tag_bind(tag,'<Button-1>',lambda e,d=d:a.edit_device(d,parent=w))
            c.configure(scrollregion=(0,0,width,100+math.ceil(len(rows)/cols)*70))
            known=[d for d in a.rows if d.online is not None];online=sum(d.online is True for d in known)
            status.set(f'Клиентов в API: {len(a.rows)} • онлайн: {online} • состояние известно: {len(known)}. Доля онлайн не является оценкой здоровья сети.')
        query.trace_add('write',draw);c.bind('<Configure>',draw)
        self.bar(f,[('Обновить',draw),('Мониторинг',lambda:(w.destroy(),self.availability_window())),('Закрыть',w.destroy)]);draw()

    def verified_update_window(self):
        a=self.app;w,f=self.pro_dialog('Network Update • SHA-256','590x330')
        ttk.Label(f,text='Проверка EXE из официального GitHub Release. Скачивание только по запросу; файл проверяется по размеру и SHA-256 GitHub. Это контроль целостности, не цифровая подпись издателя. Автоматического запуска нет.',wraplength=540).pack(anchor='w')
        status=tk.StringVar(value='Получение сведений о релизе…');ttk.Label(f,textvariable=status,wraplength=540).pack(anchor='w',pady=10)
        asset=[None];busy=[True]
        def done(result):
            busy[0]=False;asset[0]=result;status.set('Релиз '+result['tag']+' · '+tm.volume(result['size'])+' · SHA-256 доступен')
        def error(msg):busy[0]=False;status.set(msg)
        def download():
            if busy[0] or not asset[0]:return
            path=filedialog.asksaveasfilename(parent=w,defaultextension='.exe',initialfile='INTERHOST_Network_Pro-'+asset[0]['tag']+'.exe',filetypes=[('Windows EXE','*.exe')])
            if not path:return
            busy[0]=True;status.set('Скачивание и проверка…');current=dict(asset[0])
            def saved(p):busy[0]=False;status.set('SHA-256 совпал. Сохранён файл: '+p+'\\nЗакройте старую версию перед запуском новой.')
            self.pro_task(w,lambda:n.download_release(current,path),saved,error)
        self.bar(f,[('Скачать с проверкой',download),('Закрыть',w.destroy)]);self.pro_task(w,n.release_asset,done,error)
