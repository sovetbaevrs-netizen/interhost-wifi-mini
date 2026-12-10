"""Standard editing shortcuts across Tk widgets, including Cyrillic layout."""
import sys
import tkinter as tk
from tkinter import ttk

KEYS={'a':'a','c':'c','v':'v','f':'f',
      'ф':'a','с':'c','м':'v','а':'f',
      'cyrillic_ef':'a','cyrillic_es':'c','cyrillic_em':'v','cyrillic_a':'f'}
WINDOWS_KEYS={65:'a',67:'c',86:'v',70:'f'}

def shortcut_action(keysym,keycode=0,windows=False):
    if windows and keycode in WINDOWS_KEYS:
        return WINDOWS_KEYS[keycode]
    return KEYS.get(str(keysym).casefold())

def copy_text(widget,text):
    if not text:return False
    widget.clipboard_clear()
    widget.clipboard_append(str(text))
    return True

def install_shortcuts(root,find):
    tag='INTERHOST_EDIT_KEYS'
    def attach(w):
        try:
            tags=w.bindtags()
            if tag not in tags:w.bindtags((tag,)+tags)
        except (AttributeError,tk.TclError):
            pass
    def visit(w):
        attach(w)
        for child in w.winfo_children():visit(child)
    def mapped(e):
        attach(e.widget)
    def handler(e):
        w=e.widget
        # Ctrl+Alt / AltGr and shifted shortcuts remain available to the OS.
        if e.state & (0x0001|0x0008|0x0080|0x20000):
            return
        action=shortcut_action(e.keysym,e.keycode,sys.platform=='win32')
        if not action:return
        if action=='f':
            if w.winfo_toplevel()==root and not root.grab_current():
                find();return 'break'
            return
        if isinstance(w,(tk.Entry,ttk.Entry,ttk.Combobox,tk.Text,ttk.Spinbox,tk.Spinbox)):
            if action=='a':
                if isinstance(w,tk.Text):
                    w.tag_remove('sel','1.0','end');w.tag_add('sel','1.0','end-1c')
                else:
                    w.selection_range(0,'end');w.icursor('end')
                return 'break'
            if action=='c':
                # Keep password masking intact: never copy from masked fields.
                try:
                    if not isinstance(w,tk.Text) and w.cget('show'):return 'break'
                except tk.TclError:pass
                if isinstance(w,tk.Text):
                    try:copy_text(w,w.get('sel.first','sel.last'))
                    except tk.TclError:pass
                else:
                    try:copy_text(w,w.selection_get(selection='PRIMARY'))
                    except tk.TclError:
                        try:copy_text(w,w.get()[w.index('sel.first'):w.index('sel.last')])
                        except tk.TclError:pass
                return 'break'
            if action=='v':
                # Tk's virtual paste respects readonly/disabled state.
                w.event_generate('<<Paste>>');return 'break'
        if isinstance(w,ttk.Treeview) and action=='c':
            lines=['\t'.join(str(v) for v in w.item(i,'values')) for i in w.selection()]
            if lines:copy_text(w,'\n'.join(lines))
            return 'break'
        # Preserve single-selection tables: Ctrl+A must not trigger mass actions.
        if isinstance(w,ttk.Treeview) and action=='a':return 'break'
    root.bind_class(tag,'<Control-KeyPress>',handler)
    root.bind_all('<Map>',mapped,add='+')
    visit(root)
