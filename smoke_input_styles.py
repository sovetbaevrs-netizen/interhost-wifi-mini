"""Real Tk regression checks for light/dark input states and popups."""
import tkinter as tk
from tkinter import ttk
from modern_ui import input_styles

def check(root,style):
    frame=ttk.Frame(root)
    combo=ttk.Combobox(frame,state='readonly',values=('24 часа','7 дней'))
    combo.current(0);combo.pack()
    entry=ttk.Entry(frame,state='readonly');entry.pack()
    popup=root.tk.call('ttk::combobox::PopdownWindow',str(combo))
    listbox=str(popup)+'.f.l'
    try:
        for dark in (True,False,True):
            input_styles(root,style,dark)
            field='#18292D' if dark else '#FFFFFF'
            fg='#E8F3F1' if dark else '#172C31'
            for name in ('TCombobox','TEntry','TSpinbox'):
                for states in ((),('readonly',),('readonly','focus'),('active',),('focus',)):
                    assert style.lookup(name,'fieldbackground',states)==field,(name,states)
                    assert style.lookup(name,'foreground',states)==fg,(name,states)
            assert style.lookup('TCombobox','selectbackground',('readonly','focus'))==field
            assert style.lookup('TCheckbutton','indicatorbackground',('selected',))=='#016660'
            assert style.lookup('TCheckbutton','indicatorbackground',())==field
            assert root.tk.call(listbox,'cget','-background')==field
            assert root.tk.call(listbox,'cget','-foreground')==fg
            # A popup created after changing the theme must inherit it too.
            fresh=ttk.Combobox(frame,state='readonly',values=('a','b'))
            new=root.tk.call('ttk::combobox::PopdownWindow',str(fresh))
            assert root.tk.call(str(new)+'.f.l','cget','-background')==field
            fresh.destroy()
    finally:
        frame.destroy()
        input_styles(root,style,True)

if __name__=='__main__':
    root=tk.Tk();style=ttk.Style(root);style.theme_use('clam')
    try:check(root,style);print('Input styles: dark/light, readonly/focus, checkboxes and popups OK')
    finally:root.destroy()
