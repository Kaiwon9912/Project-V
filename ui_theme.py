"""Semantic appearance palettes for desktop, opening screen and settings dialogs."""
import tkinter as tk
from tkinter import ttk

BG='#080e1a'
PANEL='#101b2d'
CARD='#142138'
BORDER='#263650'
TEXT='#e6eefb'
MUTED='#8c9db8'
CYAN='#62e2ce'
PURPLE='#b59cff'

def _base_theme(root):
    style=ttk.Style(root)
    if style.theme_use()!='clam':style.theme_use('clam')
    style.configure('.',font=('Segoe UI',10),background=PANEL,foreground=TEXT)
    style.configure('TFrame',background=PANEL)
    style.configure('TLabel',background=PANEL,foreground=TEXT)
    style.configure('TButton',background=CARD,foreground=TEXT,bordercolor=BORDER,lightcolor=CARD,darkcolor=CARD,padding=(12,8),relief='flat')
    style.map('TButton',background=[('active','#223b56'),('disabled','#111a28')],foreground=[('disabled','#61718a')])
    style.configure('Accent.TButton',background=CYAN,foreground='#08232a',bordercolor=CYAN)
    style.map('Accent.TButton',background=[('active','#97f3e3')])
    style.configure('TEntry',fieldbackground=BG,foreground=TEXT,bordercolor=BORDER,insertcolor=TEXT,padding=6)
    for name in ('TCombobox','TSpinbox'):
        style.configure(name,fieldbackground=BG,background=CARD,foreground=TEXT,arrowcolor=CYAN,bordercolor=BORDER,padding=5)
        style.map(name,fieldbackground=[('readonly',BG)],foreground=[('readonly',TEXT)])
    style.configure('TCheckbutton',background=PANEL,foreground=TEXT)
    style.configure('TRadiobutton',background=PANEL,foreground=TEXT)
    for name in ('TCheckbutton','TRadiobutton'):
        style.map(name,background=[('active',PANEL)],indicatorbackground=[('selected',CYAN)])
    style.configure('TNotebook',background=PANEL,borderwidth=0)
    style.configure('TNotebook.Tab',background=CARD,foreground=MUTED,padding=(15,10))
    style.map('TNotebook.Tab',background=[('selected','#23334e')],foreground=[('selected',CYAN)])
    style.configure('Treeview',background=BG,fieldbackground=BG,foreground=TEXT,rowheight=30,bordercolor=BORDER)
    style.map('Treeview',background=[('selected','#27465f')],foreground=[('selected','#ffffff')])
    style.configure('Treeview.Heading',background=CARD,foreground=MUTED,padding=8,relief='flat')
    style.configure('Vertical.TScrollbar',background=CARD,troughcolor=PANEL,bordercolor=PANEL,lightcolor=CARD,darkcolor=CARD,borderwidth=0,arrowcolor=MUTED,arrowsize=10)
    style.map('Vertical.TScrollbar',background=[('active','#29445d'),('!active',CARD)])
    # Plain Text inputs in the existing dialogs inherit accessible editing colors.
    root.option_add('*Text.background',BG)
    root.option_add('*Text.foreground',TEXT)
    root.option_add('*Text.insertBackground',CYAN)
    root.option_add('*Text.selectBackground','#2a4767')
    root.option_add('*Toplevel.background',PANEL)
    root.option_add('*TCombobox*Listbox.background',CARD)
    root.option_add('*TCombobox*Listbox.foreground',TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground','#2a4767')
    return style

def button(parent,text,command,accent=False,compact=False):
    return tk.Button(parent,text=text,command=command,font=('Segoe UI',10,'bold' if accent else 'normal'),
        bg=CYAN if accent else CARD,fg='#09222a' if accent else TEXT,
        activebackground='#94efdf' if accent else '#22364f',activeforeground='#09222a' if accent else TEXT,
        relief='flat',borderwidth=0,cursor='hand2',padx=14,pady=8 if compact else 11,
        disabledforeground='#61718a',highlightthickness=0)

# Widget constructors retain the original palette; ThemeManager remembers their
# semantic colors once, then switches existing widgets without rebuilding the UI.
PALETTES={
 'dark':dict(BG=BG,PANEL=PANEL,CARD=CARD,BORDER=BORDER,TEXT=TEXT,MUTED='#a4b3c9',CYAN=CYAN,PURPLE=PURPLE,SIDEBAR='#0c1423',ACTIVE='#163139',HOVER='#223b56',SELECT='#27465f',ON_ACCENT='#08232a',ON_SELECT='#ffffff',ERROR='#ed9c9c'),
 'light':dict(BG='#f0f4f9',PANEL='#ffffff',CARD='#e2eaf4',BORDER='#b4c3d5',TEXT='#17283e',MUTED='#4f637a',CYAN='#006c5c',PURPLE='#7040b0',SIDEBAR='#e6edf5',ACTIVE='#d2eee6',HOVER='#cfdfeb',SELECT='#236280',ON_ACCENT='#ffffff',ON_SELECT='#ffffff',ERROR='#a92e3c'),
 'warm':dict(BG='#f4f0e7',PANEL='#fffdf8',CARD='#e7e1d5',BORDER='#c3b8a4',TEXT='#302d26',MUTED='#665d4d',CYAN='#286b51',PURPLE='#785180',SIDEBAR='#ece6da',ACTIVE='#dbe9da',HOVER='#dedbc9',SELECT='#5d6650',ON_ACCENT='#ffffff',ON_SELECT='#ffffff',ERROR='#a53035'),
 'contrast':dict(BG='#000000',PANEL='#080808',CARD='#212936',BORDER='#9eafc6',TEXT='#ffffff',MUTED='#d3deeb',CYAN='#70ffe2',PURPLE='#dcc3ff',SIDEBAR='#000000',ACTIVE='#143d3c',HOVER='#30445d',SELECT='#375d86',ON_ACCENT='#001c17',ON_SELECT='#ffffff',ERROR='#ffb6ba'),
}
COLOR_ROLES={BG:'BG',PANEL:'PANEL',CARD:'CARD',BORDER:'BORDER',TEXT:'TEXT',MUTED:'MUTED',CYAN:'CYAN',PURPLE:'PURPLE'}
for _value in ('#0c1423',):COLOR_ROLES[_value]='SIDEBAR'
for _value in ('#163139','#112831','#122b3b'):COLOR_ROLES[_value]='ACTIVE'
for _value in ('#101e30','#111a28','#10263b','#1b2342'):COLOR_ROLES[_value]='CARD'
for _value in ('#1c2940','#24314a','#26354d','#213049','#1c3e51','#1e4c5b','#2f6570','#302a55','#493b78'):COLOR_ROLES[_value]='BORDER'
for _value in ('#5f7390','#61748e','#617c9e','#647b9a','#7a8eab','#8aa1c0','#50617c','#61748f','#35677a','#61718a'):COLOR_ROLES[_value]='MUTED'
for _value in ('#223b56','#22364f','#23334e','#29445d','#94efdf','#97f3e3'):COLOR_ROLES[_value]='HOVER'
for _value in ('#27465f','#2a4767','#2a4769'):COLOR_ROLES[_value]='SELECT'
for _value in ('#08232a','#09222a'):COLOR_ROLES[_value]='ON_ACCENT'
COLOR_ROLES['#ffffff']='ON_SELECT';COLOR_ROLES['#ed9c9c']='ERROR'


def apply_theme(root,name='dark'):
    palette=PALETTES[name]
    def color(value):return palette.get(COLOR_ROLES.get(str(value).lower()),value)
    style=_base_theme(root)
    names=['.','TFrame','TLabel','TButton','Accent.TButton','TEntry','TCombobox','TSpinbox','TCheckbutton','TRadiobutton','TNotebook','TNotebook.Tab','Treeview','Treeview.Heading','Vertical.TScrollbar']
    for item in names:
        options=style.configure(item) or {}
        options={key:color(value) for key,value in options.items()}
        if options:style.configure(item,**options)
        maps=style.map(item)
        if maps:style.map(item,**{key:[(*entry[:-1],color(entry[-1])) for entry in entries] for key,entries in maps.items()})
    for option,role in [('background','BG'),('foreground','TEXT'),('insertBackground','CYAN'),('selectBackground','SELECT'),('selectForeground','ON_SELECT')]:root.option_add('*Text.'+option,palette[role])
    root.option_add('*Toplevel.background',palette['PANEL'])
    root.option_add('*TCombobox*Listbox.background',palette['PANEL']);root.option_add('*TCombobox*Listbox.foreground',palette['TEXT']);root.option_add('*TCombobox*Listbox.selectBackground',palette['SELECT']);root.option_add('*TCombobox*Listbox.selectForeground',palette['ON_SELECT'])
    return style

class ThemeManager:
    OPTIONS=('background','foreground','activebackground','activeforeground','disabledforeground','highlightbackground','highlightcolor','selectbackground','selectforeground','insertbackground','selectcolor','troughcolor')
    def __init__(self,root,name):
        self.root=root;self.name=name;self.pending=None
        root.bind_all('<Map>',lambda event:self.schedule(),add='+')
    def color(self,value):return PALETTES[self.name].get(COLOR_ROLES.get(str(value).lower()),value)
    def schedule(self):
        if self.pending is None:self.pending=self.root.after_idle(self._scheduled)
    def _scheduled(self):
        self.pending=None
        try:self.tree(self.root)
        except tk.TclError:pass
    def apply(self,name):
        self.name=name;apply_theme(self.root,name);self.tree(self.root)
    def tree(self,widget):
        try:
            if not hasattr(widget,'_color_origins'):
                widget._color_origins={}
                keys=widget.configure()
                for option in self.OPTIONS:
                    if option not in keys:continue
                    value=widget.cget(option);role=COLOR_ROLES.get(str(value).lower())
                    if role:widget._color_origins[option]=str(value).lower()
                    elif isinstance(widget,tk.Text) and option in ('background','foreground','insertbackground','selectbackground','selectforeground'):
                        role={'background':'BG','foreground':'TEXT','insertbackground':'CYAN','selectbackground':'SELECT','selectforeground':'ON_SELECT'}[option]
                        widget._color_origins[option]=next(key for key,val in COLOR_ROLES.items() if val==role)
                    elif isinstance(widget,tk.Toplevel) and option=='background':widget._color_origins[option]=PANEL
            if not hasattr(widget,'_color_applied'):widget._color_applied={}
            for option,original in list(widget._color_origins.items()):
                current=str(widget.cget(option)).lower()
                if option in widget._color_applied and current!=widget._color_applied[option] and current in COLOR_ROLES:
                    original=current;widget._color_origins[option]=original
                value=self.color(original);widget.configure(**{option:value});widget._color_applied[option]=str(value).lower()
            if isinstance(widget,tk.Text):
                if not hasattr(widget,'_tag_origins'):widget._tag_origins={tag:widget.tag_cget(tag,'foreground') for tag in widget.tag_names() if widget.tag_cget(tag,'foreground')}
                for tag,value in widget._tag_origins.items():widget.tag_configure(tag,foreground=self.color(value))
            for child in widget.winfo_children():self.tree(child)
        except tk.TclError:pass
    def canvas(self,canvas):
        for item in canvas.find_all():
            options=canvas.itemconfigure(item)
            for key in ('fill','outline'):
                if key in options:
                    value=canvas.itemcget(item,key)
                    if value:canvas.itemconfigure(item,**{key:self.color(value)})
