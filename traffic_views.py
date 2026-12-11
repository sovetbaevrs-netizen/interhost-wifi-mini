"""Traffic analytics nested in the Traffic page; queries run outside the Tk thread."""
import csv
import math
import time
import tkinter as tk
from tkinter import ttk,filedialog
from datetime import datetime,timedelta
import telemetry as tm
from traffic_history import WAN,RETENTION,csv_safe

PERIODS={'1 час':3600,'6 часов':21600,'24 часа':86400,'7 дней':604800,'30 дней':2592000,'90 дней':7776000,'180 дней':15552000,'365 дней':31536000}
STEPS={'1 минута':60,'5 минут':300,'15 минут':900,'1 час':3600,'6 часов':21600,'1 день':86400}
COLORS=('#28B8A6','#E5A447','#9B8BEA','#5C9BE1','#E66F83','#8BC46A','#91A4AA','#BA9271')

def range_params(period,granularity,first,last,now=None):
    now=int(time.time() if now is None else now)
    if period=='Свой период':
        def parse(value):
            for fmt in ('%Y-%m-%d %H:%M','%Y-%m-%d'):
                try:return int(datetime.strptime(value.strip(),fmt).timestamp())
                except ValueError:pass
            raise ValueError('Введите даты в формате ГГГГ-ММ-ДД или ГГГГ-ММ-ДД ЧЧ:ММ.')
        start,end=parse(first),parse(last)
        if len(last.strip())==10:end=int((datetime.fromtimestamp(end)+timedelta(days=1)).timestamp())
        end=min(end,now+1)
    else:
        end=now+1;start=end-PERIODS[period]
    if start<now-RETENTION-60 or end<=start or end-start>RETENTION+60:raise ValueError('Выберите период до 365 дней в пределах текущего времени.')
    if granularity=='Авто':
        span=end-start;step=300 if span<=3600 else 900 if span<=21600 else 3600 if span<=86400 else 21600 if span<=604800 else 86400
    else:step=STEPS[granularity]
    if math.ceil((end-start)/step)>750:raise ValueError('Слишком много интервалов. Выберите более крупную детализацию.')
    # Storage aligns buckets to local clock boundaries and excludes data
    # outside the exact requested interval.
    return start,end,step

def combined(d,u):
    return None if d is None and u is None else (d or 0)+(u or 0)

def graph(canvas,timeline,indices,labels,unit,dark,bar=False):
    canvas.delete('all');w=canvas.winfo_width();h=canvas.winfo_height()
    bg='#18292D' if dark else '#FFFFFF';fg='#A5B9BB' if dark else '#52696E';grid='#304247' if dark else '#DCE5E4';canvas.configure(bg=bg)
    if w<180 or h<90:return
    left,right,top,bottom=59,w-14,24,h-25
    if not timeline or not any(r[k] is not None for r in timeline for k in indices):
        canvas.create_text(w/2,h/2,text='Нет подтверждённых данных за период',fill=fg);return
    scale=max([sum((r[k] or 0) for k in indices) if bar else max((r[k] or 0) for k in indices) for r in timeline]+[.001])
    if bar:scale/=1e9
    scale=max(scale,.000001)
    for i in range(5):
        y=bottom-(bottom-top)*i/4;canvas.create_line(left,y,right,y,fill=grid);canvas.create_text(left-5,y,text=f'{scale*i/4:.3g}',anchor='e',fill=fg,font=('Segoe UI',8))
    canvas.create_text(5,7,text=unit,anchor='nw',fill=fg,font=('Segoe UI',8))
    lx=left
    for j,label in enumerate(labels):
        canvas.create_rectangle(lx,6,lx+10,15,fill=COLORS[j],outline='');item=canvas.create_text(lx+15,11,anchor='w',text=label,fill=fg,font=('Segoe UI',8));lx=canvas.bbox(item)[2]+12
    n=len(timeline);dx=(right-left)/max(n,1)
    span=timeline[-1][0]-timeline[0][0]
    for i in sorted(set(round((n-1)*j/4) for j in range(5))):
        x=left+dx*(i+.5);label=datetime.fromtimestamp(timeline[i][0]).strftime('%d.%m' if span>=172800 else '%H:%M')
        canvas.create_text(x,bottom+12,text=label,fill=fg,font=('Segoe UI',8))
    if bar:
        for i,r in enumerate(timeline):
            x=left+dx*i;stack=0
            for j,k in enumerate(indices):
                if r[k] is None:continue
                v=r[k]/1e9;y=bottom-(bottom-top)*(stack+v)/scale;y0=bottom-(bottom-top)*stack/scale
                if v>0:canvas.create_rectangle(x+min(1,dx/4),y,x+max(dx-min(1,dx/4),.5),y0,fill=COLORS[j],outline='')
                stack+=v
    else:
        for j,k in enumerate(indices):
            prev=None
            for i,r in enumerate(timeline):
                if r[k] is None:prev=None;continue
                x=left+dx*(i+.5);y=bottom-(bottom-top)*r[k]/scale
                if prev:canvas.create_line(*prev,x,y,fill=COLORS[j],width=2)
                if n<=100:canvas.create_oval(x-2,y-2,x+2,y+2,fill=COLORS[j],outline='')
                prev=(x,y)

def distribution(canvas,rows,dark):
    canvas.delete('all');w=canvas.winfo_width();h=canvas.winfo_height();bg='#18292D' if dark else '#FFFFFF';fg='#A5B9BB' if dark else '#52696E';canvas.configure(bg=bg)
    if w<220 or h<90:return
    valid=[(str(name),combined(d,u)) for _,name,d,u,*_ in rows if combined(d,u) is not None and combined(d,u)>0]
    valid.sort(key=lambda r:r[1],reverse=True)
    total=sum(v for _,v in valid)
    if not total:canvas.create_text(w/2,h/2,text='Нет наблюдаемого объёма для диаграммы',fill=fg);return
    parts=valid[:7]
    if len(valid)>7:parts.append(('Остальные',sum(v for _,v in valid[7:])))
    radius=min((h-12)/2,w*.19,100);cx=radius+10;cy=h/2;angle=90
    for i,(name,value) in enumerate(parts):
        sweep=360*value/total
        if len(parts)==1:canvas.create_oval(cx-radius,cy-radius,cx+radius,cy+radius,fill=COLORS[0],outline='')
        else:canvas.create_arc(cx-radius,cy-radius,cx+radius,cy+radius,start=angle,extent=-sweep,fill=COLORS[i],outline=bg)
        angle-=sweep
    canvas.create_oval(cx-radius*.60,cy-radius*.60,cx+radius*.60,cy+radius*.60,fill=bg,outline='')
    canvas.create_text(cx,cy,text=tm.volume(total),fill=fg,font=('Segoe UI',10,'bold'))
    left=cx+radius+16
    for i,(name,value) in enumerate(parts):
        y=9+i*max(15,min(23,(h-12)/len(parts)))
        canvas.create_rectangle(left,y,left+10,y+10,fill=COLORS[i],outline='')
        canvas.create_text(left+15,y+5,text=f'{name[:30]} · {100*value/total:.1f}% · {tm.volume(value)}',anchor='w',fill=fg,font=('Segoe UI',9))

class TrafficViews:
    def build_traffic_analytics(self,p):
        self.ta_page=p;self.ta_result=None;self.ta_generation=0;self.ta_busy=False;self.ta_due=0;self.ta_host=None;self.ta_scopes={}
        a=self.app
        line=ttk.Frame(p);line.pack(fill='x')
        ttk.Label(line,text='Период').pack(side='left')
        self.ta_period=tk.StringVar(value='24 часа');ttk.Combobox(line,textvariable=self.ta_period,state='readonly',values=tuple(PERIODS)+('Свой период',),width=13).pack(side='left',padx=3)
        ttk.Label(line,text='Интервал').pack(side='left')
        self.ta_step=tk.StringVar(value='Авто');ttk.Combobox(line,textvariable=self.ta_step,state='readonly',values=('Авто',)+tuple(STEPS),width=10).pack(side='left',padx=3)
        self.ta_record=tk.BooleanVar(value=a.cfg.get('traffic_recording',True));ttk.Checkbutton(line,text='Записывать историю',variable=self.ta_record,command=self.ta_record_changed).pack(side='right')
        second=ttk.Frame(p);second.pack(fill='x',pady=3)
        ttk.Label(second,text='Объект').pack(side='left')
        self.ta_scope=tk.StringVar(value='Все устройства (сумма)')
        self.ta_combo=ttk.Combobox(second,textvariable=self.ta_scope,state='readonly',width=30,values=('Все устройства (сумма)','WAN (роутер)'));self.ta_combo.pack(side='left',fill='x',expand=True,padx=3)
        ttk.Button(second,text='Обновить',command=self.traffic_query).pack(side='right')
        date=ttk.Frame(p);date.pack(fill='x')
        now=datetime.now();self.ta_first=tk.StringVar(value=(now-timedelta(days=1)).strftime('%Y-%m-%d %H:%M'));self.ta_last=tk.StringVar(value=now.strftime('%Y-%m-%d %H:%M'))
        ttk.Label(date,text='С').pack(side='left');ttk.Entry(date,textvariable=self.ta_first,width=18).pack(side='left',padx=3);ttk.Label(date,text='По').pack(side='left');ttk.Entry(date,textvariable=self.ta_last,width=18).pack(side='left',padx=3);ttk.Label(date,text='Для своего периода',style='Muted.TLabel').pack(side='left',padx=4)
        extra=ttk.Frame(p);extra.pack(fill='x');ttk.Button(extra,text='Тепловая карта / сравнение',command=self.heatmap_window).pack(side='left',padx=2);ttk.Button(extra,text='Лимиты трафика',command=self.quota_window).pack(side='left',padx=2);ttk.Button(extra,text='Архив истории',command=self.archive_window).pack(side='left',padx=2)
        self.ta_status=tk.StringVar(value='История накапливается после подключения.');ttk.Label(p,textvariable=self.ta_status,wraplength=780).pack(anchor='w',pady=2)
        cards=ttk.Frame(p);cards.pack(fill='x',pady=3);self.ta_values=[]
        for i,label in enumerate(('Получено','Отправлено','Пик загрузки','Пик отдачи')):
            f=ttk.LabelFrame(cards,text=label,padding=4);f.grid(row=0,column=i,sticky='nsew',padx=2);cards.columnconfigure(i,weight=1)
            v=tk.StringVar(value='—');self.ta_values.append(v);ttk.Label(f,textvariable=v,font=('Segoe UI',13,'bold')).pack(anchor='w')
        book=ttk.Notebook(p);self.ta_detail_book=book;book.pack(fill='both',expand=True)
        graphs=ttk.Frame(book);timeline=ttk.Frame(book);devices=ttk.Frame(book);self.ta_rating_page=devices;book.add(graphs,text='Графики');book.add(timeline,text='По времени');book.add(devices,text='Рейтинг / доли')
        self.ta_charts=[]
        for label in ('Объём по интервалам · ГБ','Средняя и пиковая скорость · Мбит/с'):
            ttk.Label(graphs,text=label,style='Muted.TLabel').pack(anchor='w')
            c=tk.Canvas(graphs,height=130,highlightthickness=0);c.pack(fill='both',expand=True);self.ta_charts.append(c);c.bind('<Configure>',lambda e:self.traffic_draw_analytics())
        self.ta_timeline=self.table(timeline,[('time','Начало',135),('d','Получено',95),('u','Отправлено',95),('ad','↓ сред.',80),('au','↑ сред.',80),('pd','↓ пик',80),('pu','↑ пик',80),('cnt','Снимки',65),('valid','Интервалы ↓/↑',100)])
        self.ta_pie=tk.Canvas(devices,height=150,highlightthickness=0);self.ta_pie.pack(fill='x');self.ta_pie.bind('<Configure>',lambda e:self.traffic_draw_analytics())
        self.ta_top=self.table(devices,[('name','Устройство',180),('mac','MAC',145),('d','Получено',105),('u','Отправлено',105),('share','Доля, %',75),('valid','Интервалы ↓/↑',100)])
        self.ta_top.bind('<Double-1>',self.traffic_drilldown)
        foot=ttk.Frame(p);foot.pack(side='bottom',fill='x')
        ttk.Button(foot,text='CSV отчёт',command=lambda:self.traffic_export(False)).pack(side='left',padx=2)
        ttk.Button(foot,text='Excel отчёт',command=lambda:self.traffic_export(True)).pack(side='left',padx=2)
        ttk.Label(foot,text='Объёмы — наблюдаемые приращения; пропуски не считаются нулём.',style='Muted.TLabel',wraplength=560).pack(side='left',padx=6)
        for var in (self.ta_period,self.ta_step,self.ta_scope,self.ta_first,self.ta_last):
            var.trace_add('write',lambda *_:self.traffic_schedule_query())

    def ta_record_changed(self):
        a=self.app;old=a.cfg.get('traffic_recording',True);a.cfg['traffic_recording']=self.ta_record.get()
        if not a.persist():a.cfg['traffic_recording']=old;self.ta_record.set(old);return
        a.traffic_due=0;self.ta_due=0
        self.traffic_analytics_refresh_if_visible()

    def traffic_reset_analytics(self):
        if not hasattr(self,'ta_page'):return
        self.ta_generation+=1;self.ta_result=None;self.ta_due=0;self.ta_host=None;self.ta_scopes={};self.ta_scope.set('Все устройства (сумма)')
        self.ta_combo.configure(values=('Все устройства (сумма)','WAN (роутер)'))
        self.fill(self.ta_timeline,[]);self.fill(self.ta_top,[])
        for v in self.ta_values:v.set('—')
        self.ta_status.set('История выбранного роутера.');self.traffic_draw_analytics()

    def traffic_schedule_query(self):
        self.ta_generation+=1;self.ta_result=None;self.ta_due=0
        if hasattr(self,'ta_page') and self.ta_page.winfo_exists():self.ta_page.after_idle(self.traffic_analytics_refresh_if_visible)

    def traffic_analytics_refresh_if_visible(self):
        if not hasattr(self,'ta_page') or not self.ta_page.winfo_exists():return
        if self.current_page()=='Трафик' and self.traffic_book.select()==str(self.ta_page) and time.monotonic()>=self.ta_due and not self.ta_busy:self.traffic_query()

    def traffic_sample_finished(self,ok):
        if hasattr(self,'ta_due'):
            self.ta_due=0;self.traffic_analytics_refresh_if_visible()

    def traffic_query(self):
        if self.ta_busy:return
        a=self.app;host=a.cfg['host']
        try:start,end,step=range_params(self.ta_period.get(),self.ta_step.get(),self.ta_first.get(),self.ta_last.get())
        except ValueError as e:self.ta_status.set(str(e));self.ta_due=time.monotonic()+15;return
        selected=self.ta_scope.get();mac=WAN if selected=='WAN (роутер)' else self.ta_scopes.get(selected,'')
        unit=a.cfg.get('rate_unit','bit/s');generation=self.ta_generation
        self.ta_result=None;self.ta_busy=True;self.ta_due=time.monotonic()+20;self.ta_status.set('Чтение истории…')
        def read():
            a.traffic_history.prune()
            return a.traffic_history.devices(host),a.traffic_history.report(host,start,end,step,mac,unit)
        def done(result):
            self.ta_busy=False
            if generation!=self.ta_generation or host!=a.cfg['host'] or unit!=a.cfg.get('rate_unit','bit/s'):self.ta_due=0;return
            if selected!=self.ta_scope.get():self.ta_due=0;return
            rows,report=result;names={m:a.cfg['devices'].get(m,{}).get('name') or n for m,n in rows}
            self.ta_scopes={f'{names[m]} · {m}':m for m,n in rows}
            self.ta_combo.configure(values=('Все устройства (сумма)','WAN (роутер)',*self.ta_scopes))
            if mac and mac!=WAN:
                label=next((k for k,v in self.ta_scopes.items() if v==mac),None)
                if label and label!=selected:
                    self.ta_scope.set(label);self.ta_due=0;return
            report['top']=[(m,names.get(m,n),*r) for m,n,*r in report['top']]
            report['host']=host;report['scope']=selected;report['start']=start;report['end']=end;report['step']=step
            self.ta_result=report;self.ta_host=host;self.traffic_render_analytics()
        def error(msg):
            self.ta_busy=False
            if generation==self.ta_generation:self.ta_status.set('Ошибка истории: '+msg)
            else:self.ta_due=0
        self.pro_task(self.window,read,done,error)

    def traffic_render_analytics(self):
        r=self.ta_result
        if not r:return
        for v,x in zip(self.ta_values,(tm.volume(r['download']),tm.volume(r['upload']),tm.fmt(r['peak_down'],'Мбит/с'),tm.fmt(r['peak_up'],'Мбит/с'))):v.set(x)
        count=r['samples'];expected=max(1,math.ceil((r['end']-r['start'])/60))
        busiest=max((x for x in r['timeline'] if combined(x[1],x[2]) is not None),key=lambda x:combined(x[1],x[2]),default=None)
        peak=(' • макс. объём: '+datetime.fromtimestamp(busiest[0]).strftime('%d.%m %H:%M')+' / '+tm.volume(combined(busiest[1],busiest[2]))) if busiest else ''
        a=self.app;note=' • сбор выключен' if not a.cfg.get('traffic_recording',True) else (' • ошибка сбора: '+a.traffic_record_error if a.traffic_record_error else '')
        self.ta_status.set(f'Снимков: {count} из ≈{expected} • известные интервалы ↓/↑: {r["valid_down"]}/{r["valid_up"]}'+peak+note)
        self.fill(self.ta_timeline,[(str(i),(datetime.fromtimestamp(t).strftime('%d.%m %H:%M'),tm.volume(d),tm.volume(u),tm.fmt(ad),tm.fmt(au),tm.fmt(pd),tm.fmt(pu),cnt,f'{nd}/{nu}')) for i,(t,d,u,ad,au,pd,pu,nd,nu,cnt) in enumerate(r['timeline'])])
        total=sum(combined(d,u) or 0 for _,_,d,u,*_ in r['top'])
        top=sorted(r['top'],key=lambda x:combined(x[2],x[3]) or 0,reverse=True)
        self.fill(self.ta_top,[(m,(n,m,tm.volume(d),tm.volume(u),f'{100*combined(d,u)/total:.1f}' if total and combined(d,u) is not None else '—',f'{nd}/{nu}')) for m,n,d,u,nd,nu in top])
        self.traffic_draw_analytics()

    def traffic_draw_analytics(self):
        if not hasattr(self,'ta_charts') or len(self.ta_charts)<2 or not hasattr(self,'ta_pie'):return
        r=self.ta_result or {'timeline':[],'top':[]};dark=self.app.cfg['dark']
        graph(self.ta_charts[0],r['timeline'],(1,2),('Получено','Отправлено'),'ГБ',dark,True)
        graph(self.ta_charts[1],r['timeline'],(3,4,5,6),('↓ сред.','↑ сред.','↓ пик','↑ пик'),'Мбит/с',dark)
        distribution(self.ta_pie,r['top'],dark)

    def traffic_drilldown(self,event=None):
        s=self.ta_top.selection()
        if not s:return
        label=next((k for k,v in self.ta_scopes.items() if v==s[0]),None)
        if label:self.ta_scope.set(label)

    def traffic_export(self,xlsx=False):
        r=self.ta_result
        if not r or r.get('host')!=self.app.cfg['host']:
            self.ta_status.set('Дождитесь актуального отчёта или нажмите «Обновить».');return
        ext='.xlsx' if xlsx else '.csv'
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=ext,initialfile='traffic-analysis'+ext,filetypes=[('Excel' if xlsx else 'CSV','*'+ext)])
        if not path:return
        try:
            if not xlsx:self.app.traffic_history.export(path,r)
            else:
                from openpyxl import Workbook
                from openpyxl.styles import Font,PatternFill
                from openpyxl.chart import BarChart,LineChart,Reference
                wb=Workbook();s=wb.active;s.title='По времени'
                s.append(['Начало','Получено, ГБ','Отправлено, ГБ','Средняя загрузка, Мбит/с','Средняя отдача, Мбит/с','Пик загрузки','Пик отдачи','Интервалы загрузки','Интервалы отдачи','Снимки'])
                for t,d,u,*rest in r['timeline']:s.append([datetime.fromtimestamp(t),None if d is None else d/1e9,None if u is None else u/1e9,*rest])
                for cell in s['A'][1:]:cell.number_format='dd.mm.yyyy hh:mm'
                z=wb.create_sheet('Устройства');z.append(['MAC','Имя','Получено, байт','Отправлено, байт','Известные интервалы ↓','Известные интервалы ↑'])
                for m,n,*v in r['top']:z.append([csv_safe(m),csv_safe(n),*v])
                info=wb.create_sheet('Период');info.append(['Роутер',r['host']]);info.append(['Объект',csv_safe(r['scope'])]);info.append(['С',datetime.fromtimestamp(r['start'])]);info.append(['По (не включительно)',datetime.fromtimestamp(r['end'])]);info.append(['Метод','Наблюдаемые приращения; пропуски не равны нулю.'])
                for ws in (s,z,info):
                    ws.freeze_panes='A2'
                    for c in ws[1]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='016660')
                    for col in ws.columns:
                        letter=col[0].column_letter;ws.column_dimensions[letter].width=min(46,max(15,max(len(str(c.value or '')) for c in col)+2))
                s.auto_filter.ref=s.dimensions;z.auto_filter.ref=z.dimensions
                if s.max_row>1:
                    chart=BarChart();chart.type='col';chart.grouping='stacked';chart.overlap=100;chart.title='Объём по времени, ГБ';chart.add_data(Reference(s,min_col=2,max_col=3,min_row=1,max_row=s.max_row),titles_from_data=True);chart.set_categories(Reference(s,min_col=1,min_row=2,max_row=s.max_row));s.add_chart(chart,'L2')
                    chart=LineChart();chart.title='Скорость по времени, Мбит/с';chart.display_blanks='gap';chart.add_data(Reference(s,min_col=4,max_col=7,min_row=1,max_row=s.max_row),titles_from_data=True);chart.set_categories(Reference(s,min_col=1,min_row=2,max_row=s.max_row));s.add_chart(chart,'L18')
                wb.save(path)
            self.ta_status.set('Отчёт сохранён: '+path)
        except Exception as exc:self.ta_status.set('Ошибка экспорта: '+str(exc))
