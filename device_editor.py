"""Shared editable device card, keyed by the active router profile and MAC."""
import tkinter as tk
from tkinter import ttk
import device_types as dt
from network_v6 import wake
from keyboard_tools import copy_text
from router import local_address,RouterError
from smart_tools import tool
import threading

TEXT_FIELDS = {'name':120,'owner':250,'location':250,'notes':250}
RESERVED = {'все','все группы','избранные'}

def save_metadata(cfg, mac, values, persist):
    """Validate and persist only editable fields; roll back if saving fails."""
    group = str(values.get('group','')).strip() or 'Без группы'
    if len(group)>60:
        raise ValueError('Название группы должно содержать не более 60 символов.')
    if group.casefold() in RESERVED:
        raise ValueError('Это название группы зарезервировано.')
    if any(ord(c)<32 for c in group):
        raise ValueError('Недопустимые символы в названии группы.')
    category = values.get('device_type',dt.AUTO)
    if category not in (dt.AUTO,)+dt.TYPES:
        raise ValueError('Выберите тип устройства из списка.')
    groups = cfg['groups']
    group = next((g for g in groups if g.casefold()==group.casefold()),group)
    devices = cfg['devices']
    existed = mac in devices
    meta = devices.setdefault(mac,{})
    previous = dict(meta)
    old_groups = list(groups)
    for k,limit in TEXT_FIELDS.items():
        if k in values:
            meta[k]=str(values[k]).strip()[:limit]
    meta['group']=group
    for k in ('fav','protected'):
        if k in values:
            meta[k]=bool(values[k])
    if category==dt.AUTO:
        meta.pop('device_type',None)
    else:
        meta['device_type']=category
    if group not in groups:
        groups.append(group)
    try:
        ok=persist()
    except Exception:
        ok=False
    if not ok:
        groups[:]=old_groups
        if existed:
            meta.clear();meta.update(previous)
        else:
            devices.pop(mac,None)
        raise OSError('Не удалось сохранить карточку. Изменения не применены.')
    return group

def ping_addresses(device):
    ips=[]
    for ip in device.ips:
        try:
            address=local_address(ip)
            if address==ip and address not in ips:ips.append(address)
        except (RouterError,AttributeError):pass
    return ips

def open_card(app, device, parent=None, nodes=()):
    parent=parent or app.root
    host=app.cfg['host']; profile=app.cfg['devices'];mac=device.mac
    meta=profile.get(mac,{})
    w=app.dialog(parent);w.title('Карточка устройства');w.geometry('680x620')
    w.transient(parent);w.grab_set()
    f=ttk.Frame(w,padding=14);f.pack(fill='both',expand=True)
    title=tk.StringVar(value=app.name(device))
    ttk.Label(f,textvariable=title,font=('Segoe UI',16,'bold'),wraplength=560).pack(anchor='w')
    info=tk.StringVar()
    ttk.Label(f,textvariable=info,style='Muted.TLabel',wraplength=560,justify='left').pack(anchor='w',pady=(3,8))
    address_frame=ttk.Frame(f);address_frame.pack(fill='x',pady=(0,5))
    address_frame.columnconfigure(1,weight=1)
    ip_value=tk.StringVar();mac_value=tk.StringVar(value=mac)
    ttk.Label(address_frame,text='IP').grid(row=0,column=0,sticky='w',padx=(0,8))
    ip_combo=ttk.Combobox(address_frame,textvariable=ip_value,state='readonly')
    ip_combo.grid(row=0,column=1,sticky='ew',padx=(0,5))
    ttk.Label(address_frame,text='MAC').grid(row=1,column=0,sticky='w')
    ttk.Entry(address_frame,textvariable=mac_value,state='readonly').grid(row=1,column=1,sticky='ew',padx=(0,5))
    book=ttk.Notebook(f);book.pack(fill='both',expand=True)
    details=ttk.Frame(book,padding=4);ping_tab=ttk.Frame(book,padding=8)
    book.add(details,text='Карточка');book.add(ping_tab,text='Ping')
    form=ttk.LabelFrame(details,text='Настройки устройства',padding=10);form.pack(fill='x')
    form.columnconfigure(1,weight=1)
    vars={k:tk.StringVar(value=meta.get(k,'')) for k in TEXT_FIELDS}
    vars['group']=tk.StringVar(value=meta.get('group','Без группы'))
    stored=meta.get('device_type')
    vars['device_type']=tk.StringVar(value=stored if stored in dt.TYPES else dt.AUTO)
    vars['fav']=tk.BooleanVar(value=bool(meta.get('fav')))
    vars['protected']=tk.BooleanVar(value=bool(meta.get('protected')))
    def row(i,label,control):
        ttk.Label(form,text=label).grid(row=i,column=0,sticky='w',padx=(0,12),pady=3)
        control.grid(row=i,column=1,sticky='ew',pady=3)
    row(0,'Название',ttk.Entry(form,textvariable=vars['name']))
    group_combo=ttk.Combobox(form,textvariable=vars['group'],values=list(app.cfg['groups']),state='normal')
    row(1,'Группа',group_combo)
    row(2,'Тип устройства',ttk.Combobox(form,textvariable=vars['device_type'],values=(dt.AUTO,)+dt.TYPES,state='readonly'))
    row(3,'Владелец',ttk.Entry(form,textvariable=vars['owner']))
    row(4,'Расположение / кабинет',ttk.Entry(form,textvariable=vars['location']))
    row(5,'Заметки',ttk.Entry(form,textvariable=vars['notes']))
    flags=ttk.Frame(form);flags.grid(row=6,column=0,columnspan=2,sticky='ew',pady=(5,0))
    ttk.Checkbutton(flags,text='Избранное',variable=vars['fav']).pack(side='left',padx=(0,12))
    ttk.Checkbutton(flags,text='Защита от блокировки',variable=vars['protected']).pack(side='left')
    ttk.Label(details,text='Пустое название = автоматическое. Выберите группу или введите новую. Тип можно исправить вручную.',wraplength=550,style='Muted.TLabel').pack(anchor='w',pady=(6,4))
    status=tk.StringVar(value='')
    ttk.Label(f,textvariable=status,wraplength=550).pack(anchor='w',pady=3)
    def snapshot():
        return {k:v.get() for k,v in vars.items()}
    baseline=[snapshot()]
    def current():
        if app.cfg['host']!=host or app.cfg['devices'] is not profile:
            return None
        return next((d for d in app.rows if d.mac==mac),None)
    def show_info(d):
        ips=list(dict.fromkeys(d.ips));ip_combo.configure(values=ips)
        if ip_value.get() not in ips:ip_value.set(ips[0] if ips else '')
        m=profile.get(mac,{})
        category,source=dt.classify(d,m,app.name(d),nodes)
        info.set(f'IP: {d.ip_text}  •  MAC: {mac}\nМодель: {d.model or "—"}  •  {d.online_text}  •  Интернет: {d.wan_text}\nТип: {category} ({source})  •  Имя: {app.name_origin(d)}\nПоследний IP: {m.get("last_ip","—")}  •  Появление: {m.get("last_seen","—")}')
        title.set(app.name(d))
    def copy(value,label):
        if not copy_text(w,value):
            status.set(label+' отсутствует.');return
        status.set(label+' скопирован в буфер обмена.')
    ttk.Button(address_frame,text='Копировать IP',command=lambda:copy(ip_value.get(),'IP')).grid(row=0,column=2,pady=2,sticky='ew')
    ttk.Button(address_frame,text='Копировать MAC',command=lambda:copy(mac,'MAC')).grid(row=1,column=2,pady=2,sticky='ew')
    ping_state=tk.StringVar(value='Выберите IP и запустите проверку: 4 ICMP-запроса.')
    ttk.Label(ping_tab,textvariable=ping_state,wraplength=600).pack(anchor='w',pady=(0,4))
    output=tk.Text(ping_tab,height=8,wrap='word',state='disabled',font=('Consolas',10),
                   bg='#18292D' if app.cfg['dark'] else '#FFFFFF',fg='#E8F3F1' if app.cfg['dark'] else '#172C31')
    output.pack(fill='both',expand=True)
    running=[False]
    def set_output(text):
        output.configure(state='normal');output.delete('1.0','end');output.insert('1.0',text);output.configure(state='disabled')
    def ping():
        if running[0]:return
        book.select(ping_tab)
        d=current();target=ip_value.get()
        if d is None or not app.connected or target not in ping_addresses(d):
            ping_state.set('Нет актуального локального IPv4-адреса для проверки.');return
        running[0]=True;ping_button.configure(state='disabled');ping_top.configure(state='disabled')
        ping_state.set('Проверяется '+target+'…');set_output('')
        def worker():
            try:result=tool('ping',target);label='Проверка завершена: '+target
            except Exception as exc:result=str(exc);label='Ошибка выполнения Ping'
            def done():
                if not w.winfo_exists():return
                running[0]=False;ping_button.configure(state='normal');ping_top.configure(state='normal')
                if current() is None:
                    ping_state.set('Профиль или устройство изменились.');return
                ping_state.set(label);set_output(result)
            app.events.put(done)
        threading.Thread(target=worker,daemon=True).start()
    ping_top=ttk.Button(address_frame,text='Ping',command=ping);ping_top.grid(row=0,column=3,padx=(5,0))
    ping_bar=ttk.Frame(ping_tab);ping_bar.pack(fill='x',pady=5)
    ping_button=ttk.Button(ping_bar,text='Проверить / повторить',command=ping);ping_button.pack(side='left')
    ttk.Button(ping_bar,text='Копировать результат',command=lambda:copy(output.get('1.0','end-1c'),'Результат Ping')).pack(side='left',padx=5)
    ttk.Label(ping_tab,text='Отсутствие ответа не означает, что устройство выключено: ICMP может быть заблокирован.',wraplength=600,style='Muted.TLabel').pack(anchor='w')
    def save():
        d=current()
        if d is None:
            status.set('Устройство или профиль изменился. Откройте карточку заново.');return
        if app.busy:
            status.set('Дождитесь окончания текущей операции и повторите сохранение.');return
        try:
            group=save_metadata(app.cfg,mac,snapshot(),app.persist)
        except (ValueError,OSError) as exc:
            status.set(str(exc));return
        vars['group'].set(group)
        for k in TEXT_FIELDS:
            vars[k].set(profile[mac].get(k,''))
        baseline[0]=snapshot()
        group_combo.configure(values=list(app.cfg['groups']))
        app.rebuild_tabs();app.render()
        panel=app.panel
        if panel and panel.exists():
            panel.update_clients();panel.refresh_children()
        app.log('Карточка устройства изменена: '+app.name(d))
        show_info(d)
        status.set('Изменения сохранены.')
    def access(enable):
        d=current()
        if d is None or not app.connected or app.busy:
            status.set('Нет актуального подключения.');return
        if snapshot()!=baseline[0]:
            status.set('Сначала сохраните изменения карточки.');return
        if not enable and (dt.infrastructure(d,nodes) or not app.safe_block(d)):
            status.set('Блокировка недоступна: защищённое устройство или управляющий ПК не определён.');return
        if app.confirm('Управление доступом',('Включить' if enable else 'Отключить')+' интернет: '+app.name(d)+'?',parent=w):
            if current() is not None and app.apply([mac],enable):
                w.destroy()
            else:
                status.set('Не удалось запустить операцию.')
    def wol():
        d=current()
        if d is None:
            status.set('Устройство больше не найдено.');return
        if not app.confirm('Wake-on-LAN','Отправить локальный пакет пробуждения?',parent=w):return
        try:
            wake(mac);status.set('Пакет WOL отправлен.')
        except Exception as exc:
            status.set(str(exc))
    buttons=ttk.Frame(f);buttons.pack(side='bottom',fill='x')
    for i,(label,cmd) in enumerate([('Отключить интернет',lambda:access(False)),('Включить интернет',lambda:access(True)),('Wake-on-LAN',wol)]):
        ttk.Button(buttons,text=label,command=cmd).grid(row=0,column=i,sticky='ew',padx=2,pady=2)
        buttons.columnconfigure(i,weight=1)
    ttk.Button(buttons,text='Сохранить изменения',style='Accent.TButton',command=save).grid(row=1,column=0,columnspan=2,sticky='ew',padx=2,pady=2)
    ttk.Button(buttons,text='Закрыть',command=w.destroy).grid(row=1,column=2,sticky='ew',padx=2,pady=2)
    show_info(device)
    return w
