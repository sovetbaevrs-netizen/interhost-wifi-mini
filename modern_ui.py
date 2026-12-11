import os, threading, time, tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk

def center(win, size=None):
    if not win.winfo_exists(): return
    win.update_idletasks()
    w,h=size or (max(win.winfo_width(),win.winfo_reqwidth()),max(win.winfo_height(),win.winfo_reqheight()))
    sw,sh=win.winfo_screenwidth(),win.winfo_screenheight()
    if os.name=='nt':
        try:
            import ctypes
            from ctypes import wintypes
            r=wintypes.RECT();ctypes.windll.user32.SystemParametersInfoW(48,0,ctypes.byref(r),0)
            sw,sh=r.right-r.left,r.bottom-r.top
        except Exception: pass
    win.geometry(f'{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2)}')

def round_window(win,dark=False):
    if os.name!='nt': return
    try:
        import ctypes
        from ctypes import wintypes
        u=ctypes.windll.user32;u.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT];u.GetAncestor.restype=wintypes.HWND
        hwnd=u.GetAncestor(win.winfo_id(),2)
        if not hwnd:return
        dwm=ctypes.windll.dwmapi;dwm.DwmSetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
        for attr,v in ((33,2),(20,int(dark))):
            val=ctypes.c_int(v);dwm.DwmSetWindowAttribute(hwnd,attr,ctypes.byref(val),ctypes.sizeof(val))
    except Exception: pass

class Dialog(tk.Toplevel):
    def __init__(self,master,dark=False):
        super().__init__(master);self.withdraw();self._dark=dark;self._old_grab=master.grab_current();self._want_grab=False
        self.configure(background='#101C20' if dark else '#F3F6F5');self.bind('<Escape>',lambda e:self.destroy());self.after_idle(self._present)
    def grab_set(self):
        self._want_grab=True
        if self.winfo_viewable(): super().grab_set()
    def _present(self):
        if not self.winfo_exists(): return
        # Native ownership on Windows avoids borderless popups being lost on Alt+Tab.
        self.chrome=None if os.name=='nt' else Chrome(self,self.title() or 'INTERHOST WiFi Mini',self.destroy)
        center(self);self.deiconify();self.lift();round_window(self,self._dark)
        if self._want_grab:super().grab_set()
    def destroy(self):
        old=self._old_grab
        super().destroy()
        if old and old!=self and old.winfo_exists():
            try: old.grab_set()
            except tk.TclError:pass

def rounded_styles(root,style,dark):
    bg='#101C20' if dark else '#F3F6F5'; fg='#E8F3F1' if dark else '#172C31';field='#18292D' if dark else '#FFFFFF';border='#304247' if dark else '#DCE5E4'
    if not hasattr(root,'_rounded_images'):root._rounded_images={}
    for name,normal,hover,disabled,text in [('Soft',field,border,bg,fg),('Accent','#016660','#087B70',border,'white'),('Green','#168806','#117609',border,'white'),('Danger','#B42318','#982219',border,'white')]:
        images=[]
        for i,color in enumerate((normal,hover,disabled)):
            key=(name,dark,i);im=root._rounded_images.get(key)
            if im is None:
                source=Image.new('RGBA',(14,14),(0,0,0,0));d=ImageDraw.Draw(source);d.rounded_rectangle((0,0,13,13),radius=5,fill=color,outline=border if name=='Soft' else color,width=1);im=ImageTk.PhotoImage(source,master=root);root._rounded_images[key]=im
            images.append(im)
        element=f'{name}{int(dark)}.rounded'
        if element not in style.element_names():style.element_create(element,'image',images[0],('disabled',images[2]),('pressed',images[1]),('active',images[1]),border=4,sticky='nsew')
        target='TButton' if name=='Soft' else name+'.TButton'
        style.layout(target,[(element,{'sticky':'nsew','children':[('Button.padding',{'sticky':'nsew','children':[('Button.focus',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})]})]);style.configure(target,foreground=text,background=bg,padding=(5,2),width=0,font=('Segoe UI',9,'bold'));style.map(target,background=[('active',bg),('disabled',bg)])

def input_styles(root,style,dark):
    """Override clam's state-specific pale defaults, including popup lists."""
    bg='#101C20' if dark else '#F3F6F5'
    fg='#E8F3F1' if dark else '#172C31'
    field='#18292D' if dark else '#FFFFFF'
    border='#304247' if dark else '#DCE5E4'
    muted='#A5B9BB' if dark else '#52696E'
    accent='#016660'
    focus='#28B8A6' if dark else accent
    disabled='#1B3034' if dark else '#E4ECEA'
    for name in ('TEntry','TCombobox','TSpinbox'):
        style.configure(name,background=field,fieldbackground=field,foreground=fg,
                        bordercolor=border,lightcolor=border,darkcolor=border,
                        insertcolor=fg,selectbackground=accent,selectforeground='#FFFFFF',
                        arrowcolor=focus)
        style.map(name,
                  fieldbackground=[('disabled',disabled),('readonly',field),('!disabled',field)],
                  foreground=[('disabled',muted),('readonly',fg),('!disabled',fg)],
                  background=[('disabled',disabled),('pressed',border),('active',border),('!disabled',field)],
                  bordercolor=[('disabled',border),('focus',focus),('!focus',border)],
                  lightcolor=[('focus',focus),('!focus',border)],
                  darkcolor=[('focus',focus),('!focus',border)],
                  arrowcolor=[('disabled',muted),('!disabled',focus)],
                  selectbackground=[('readonly',field),('!readonly',accent)],
                  selectforeground=[('readonly',fg),('!readonly','#FFFFFF')])
    for name in ('TCheckbutton','TRadiobutton'):
        style.configure(name,background=bg,foreground=fg,indicatorbackground=field,
                        indicatorforeground='#FFFFFF',upperbordercolor=border,lowerbordercolor=border)
        style.map(name,
                  background=[('!disabled',bg)],
                  foreground=[('disabled',muted),('!disabled',fg)],
                  indicatorbackground=[('disabled',disabled),('selected',accent),
                                       ('alternate',accent),('pressed',border),('!selected',field)],
                  indicatorforeground=[('disabled',muted),('!disabled','#FFFFFF')])
    # ttk's popup contains a classic Tk Listbox, not a themed widget.
    options={'background':field,'foreground':fg,'selectBackground':accent,
             'selectForeground':'#FFFFFF','highlightBackground':border,
             'highlightColor':focus}
    for key,value in options.items():
        root.option_add('*TCombobox*Listbox.'+key,value,80)
    # An already-created popup doesn't re-read the option database on theme
    # changes. Recolour existing popup Listboxes without opening them.
    def walk(path):
        for child in root.tk.splitlist(root.tk.call('winfo','children',path)):
            if str(child).endswith('.popdown.f.l') and root.tk.call('winfo','class',child)=='Listbox':
                root.tk.call(child,'configure','-background',field,'-foreground',fg,
                             '-selectbackground',accent,'-selectforeground','#FFFFFF',
                             '-highlightbackground',border,'-highlightcolor',focus)
            else:
                walk(child)
    walk(str(root))

class GlobalHotkey:
    """Dedicated Windows message thread; no keyboard hooks or keystroke logging."""
    def __init__(self,events,callback):
        self.stop_event=threading.Event();self.ready=threading.Event();self.active=False
        if os.name=='nt':threading.Thread(target=self._run,args=(events,callback),daemon=True).start()
        else:self.ready.set()
    def _run(self,events,callback):
        import ctypes
        from ctypes import wintypes
        u=ctypes.windll.user32;msg=wintypes.MSG();ID=0x4A11;WM=0x312
        self.active=bool(u.RegisterHotKey(None,ID,0x4000|0x0002|0x0001,ord('W')));self.ready.set()
        if not self.active:return
        try:
            while not self.stop_event.wait(.05):
                while u.PeekMessageW(ctypes.byref(msg),None,WM,WM,1):
                    if msg.wParam==ID:events.put(callback)
        finally:u.UnregisterHotKey(None,ID)
    def stop(self):self.stop_event.set()

def message(parent,dark,title,body,kind='info'):
    w=Dialog(parent,dark);w.title(title);w.transient(parent);w.resizable(False,False);w.grab_set();answer=[False]
    f=ttk.Frame(w,padding=20);f.pack(fill='both',expand=True)
    ttk.Label(f,text={'error':'Ошибка','warning':'Внимание','question':'Подтверждение','info':'Информация'}[kind],font=('Segoe UI',16,'bold')).pack(anchor='w',pady=(0,10))
    ttk.Label(f,text=body,wraplength=390,justify='left').pack(fill='x',pady=(0,16));row=ttk.Frame(f);row.pack(fill='x')
    def finish(value):answer[0]=value;w.destroy()
    if kind=='question':
        ttk.Button(row,text='Да',style='Accent.TButton',command=lambda:finish(True)).pack(side='right',padx=(5,0));b=ttk.Button(row,text='Отмена',command=lambda:finish(False));b.pack(side='right');w.bind('<Return>',lambda e:finish(False))
    else:b=ttk.Button(row,text='Понятно',style='Accent.TButton',command=lambda:finish(True));b.pack(fill='x');w.bind('<Return>',lambda e:finish(True))
    w.after_idle(b.focus_set);parent.wait_window(w);return answer[0]

def integer_dialog(parent,dark,title,prompt,minvalue=1,maxvalue=1440):
    w=Dialog(parent,dark);w.title(title);w.transient(parent);w.resizable(False,False);w.grab_set();result=[None]
    f=ttk.Frame(w,padding=20);f.pack(fill='both',expand=True);ttk.Label(f,text=prompt,font=('Segoe UI',13,'bold')).pack(anchor='w');v=tk.StringVar(value='30');e=ttk.Entry(f,textvariable=v,width=28);e.pack(fill='x',pady=8);err=tk.StringVar();ttk.Label(f,textvariable=err).pack(anchor='w')
    def commit():
        try:n=int(v.get());assert minvalue<=n<=maxvalue
        except (ValueError,AssertionError):err.set(f'Введите число от {minvalue} до {maxvalue}');return
        result[0]=n;w.destroy()
    ttk.Button(f,text='Применить',style='Accent.TButton',command=commit).pack(fill='x',pady=(6,4));ttk.Button(f,text='Отмена',command=w.destroy).pack(fill='x');w.bind('<Return>',lambda event:commit());w.after_idle(lambda:(e.focus_set(),e.select_range(0,'end')));parent.wait_window(w);return result[0]

class Chrome:
    """Compact client-side title bar, with native fallback when the tray is unavailable."""
    def __init__(self,win,title,close,minimum=(430,480),main=False,settings=None,managed=False):
        self.win=win; self.minimum=minimum; self.main=main; self.normal=None; self.drag=None; self.managed=managed
        self.bar=tk.Frame(win,bg='#183337',height=max(30,int(float(win.tk.call('tk','scaling'))*23))); self.bar.pack_propagate(False)
        first=win.pack_slaves(); self.bar.pack(fill='x',before=first[0]) if first else self.bar.pack(fill='x')
        self.title=tk.Label(self.bar,text=title,bg='#183337',fg='white',font=('Segoe UI',10,'bold'),padx=10,anchor='w');self.controls={}
        def button(key,text,command,hover):
            b=tk.Button(self.bar,text=text,command=command,bg='#183337',fg='white',activebackground=hover,activeforeground='white',font=('Segoe UI',10),bd=0,relief='flat',width=2,takefocus=True,cursor='hand2',highlightthickness=0)
            b.pack(side='right',fill='y');b.bind('<Enter>',lambda e:b.configure(bg=hover));b.bind('<Leave>',lambda e:b.configure(bg='#183337'));self.controls[key]=b
        button('close','×',close,'#B42318')
        if main:
            button('max','□',self.maximize,'#087B70');button('min','—',self.minimize,'#087B70')
            if settings:button('settings','⚙',settings,'#087B70')
        self.title.pack(side='left',fill='both',expand=True)
        self.bar.configure(height=max(int(self.bar.cget('height')),self.title.winfo_reqheight(),*(b.winfo_reqheight() for b in self.controls.values())))
        for w in (() if managed else (self.bar,self.title)):
            w.bind('<ButtonPress-1>',self.start_drag);w.bind('<B1-Motion>',self.move)
            if main:w.bind('<Double-Button-1>',lambda e:self.maximize())
        if managed:
            # Keep internal branding and settings; Windows supplies real caption controls.
            for key in ('close','max','min'):
                if key in self.controls:self.controls[key].pack_forget()
        win.overrideredirect(not managed)
    def start_drag(self,e):
        if self.normal:return
        self.drag=(e.x_root-self.win.winfo_x(),e.y_root-self.win.winfo_y())
    def move(self,e):
        if self.drag and not self.normal:self.win.geometry(f'{e.x_root-self.drag[0]:+d}{e.y_root-self.drag[1]:+d}')
    def workarea(self):
        if os.name=='nt':
            try:
                import ctypes
                from ctypes import wintypes
                u=ctypes.windll.user32; r=wintypes.RECT();u.SystemParametersInfoW(48,0,ctypes.byref(r),0);return r.left,r.top,r.right-r.left,r.bottom-r.top
            except Exception:pass
        return 0,0,self.win.winfo_screenwidth(),self.win.winfo_screenheight()
    def maximize(self):
        if self.normal:
            self.win.geometry(self.normal);self.normal=None;self.controls['max'].configure(text='□')
        else:
            self.normal=self.win.geometry();x,y,w,h=self.workarea();self.win.geometry(f'{w}x{h}{x:+d}{y:+d}');self.controls['max'].configure(text='❐')
    def minimize(self):
        if self.managed:self.win.iconify();return
        # Tk cannot iconify an override-redirect window. Restore its chrome on Map.
        self.win.overrideredirect(False);self.win.iconify()
        def restore(event):
            if event.widget is self.win and self.win.state()=='normal':
                self.win.unbind('<Map>',binding);self.win.overrideredirect(True);self.win.lift();round_window(self.win)
        binding=self.win.bind('<Map>',restore,add='+')
    def add_grip(self,parent):
        grip=tk.Label(parent,text='◢',bg='#183337',fg='white',cursor='size_nw_se' if os.name=='nt' else 'bottom_right_corner',font=('Segoe UI',9));grip.pack(side='right',padx=(3,0));start=[]
        def down(e):start[:]=[e.x_root,e.y_root,self.win.winfo_width(),self.win.winfo_height()]
        def resize(e):
            if start and not self.normal:self.win.geometry(f'{max(self.minimum[0],start[2]+e.x_root-start[0])}x{max(self.minimum[1],start[3]+e.y_root-start[1])}')
        grip.bind('<ButtonPress-1>',down);grip.bind('<B1-Motion>',resize);return grip
