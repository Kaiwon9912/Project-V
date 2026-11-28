"""Animated opening screen driven by real engine milestones, not a fake timer."""
import math
import time
import tkinter as tk
from ui_theme import BG,PANEL,CARD,BORDER,TEXT,MUTED,CYAN,PURPLE,button

class StartupView:
    def __init__(self,ui):
        self.ui=ui
        self.root=ui.root
        self.frame=tk.Frame(self.root,bg=BG)
        self.visible=True;self.failed=False;self.progress=0;self.started=time.monotonic();self.phase=0
        self.stage_keys=['tts','ollama','history','audio']
        self.active_index=-1
        top=tk.Frame(self.frame,bg=BG);top.pack(fill='x',padx=36,pady=(24,0))
        tk.Label(top,text='linh',fg=TEXT,bg=BG,font=('Segoe UI',22,'bold')).pack(side='left')
        tk.Label(top,text='LOCAL VOICE COMPANION',fg=MUTED,bg=BG,font=('Segoe UI',9)).pack(side='left',padx=14,pady=(7,0))
        tk.Label(top,text='KHỞI ĐỘNG',fg=CYAN,bg=BG,font=('Segoe UI',9,'bold')).pack(side='right')
        ui.make_theme_picker(top).pack(side='right',padx=18)
        center=tk.Frame(self.frame,bg=BG);center.pack(expand=True,fill='both',padx=30,pady=10)
        art=tk.Frame(center,bg=BG);art.pack(expand=True)
        self.canvas=tk.Canvas(art,width=420,height=170,bg=BG,highlightthickness=0);self.canvas.pack()
        tk.Label(art,text='Một giọng nói. Một người bạn.',fg=TEXT,bg=BG,font=('Segoe UI',24,'bold')).pack(pady=(0,8))
        tk.Label(art,text='Linh đang chuẩn bị không gian trò chuyện của bạn.',fg=MUTED,bg=BG,font=('Segoe UI',11)).pack(pady=(0,20))
        card=tk.Frame(art,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=24,pady=18);card.pack(fill='x')
        self.title=tk.StringVar(value='Đang mở ứng dụng…')
        self.detail=tk.StringVar(value='Cửa sổ vẫn hoạt động trong khi các model được nạp.')
        self.elapsed=tk.StringVar(value='00:00')
        line=tk.Frame(card,bg=PANEL);line.pack(fill='x')
        tk.Label(line,textvariable=self.title,bg=PANEL,fg=TEXT,font=('Segoe UI',12,'bold'),anchor='w',wraplength=460).pack(side='left',fill='x',expand=True)
        tk.Label(line,textvariable=self.elapsed,bg=PANEL,fg=MUTED,font=('Consolas',10)).pack(side='right',padx=(16,0))
        self.bar=tk.Canvas(card,height=5,bg='#213049',highlightthickness=0,width=560);self.bar.pack(fill='x',pady=(14,12))
        tk.Label(card,textvariable=self.detail,bg=PANEL,fg=MUTED,font=('Segoe UI',10),wraplength=560,justify='left',anchor='w').pack(fill='x')
        self.rows=[]
        for name in ['Giọng đọc TTS','Model hội thoại','Lịch sử & bộ nhớ','Đầu ra âm thanh AI']:
            line=tk.Frame(card,bg=PANEL);line.pack(fill='x',pady=(9,0))
            mark=tk.Label(line,text='○',fg='#50617c',bg=PANEL,font=('Segoe UI',11));mark.pack(side='left',padx=(0,10))
            label=tk.Label(line,text=name,bg=PANEL,fg=MUTED,font=('Segoe UI',10));label.pack(side='left')
            self.rows.append((mark,label))
        self.actions=tk.Frame(art,bg=BG);self.actions.pack(fill='x',pady=(18,0))
        self.retry_button=button(self.actions,'Thử lại',ui.retry_startup,accent=True)
        self.settings_button=button(self.actions,'Cài đặt AI',ui.open_chat,compact=True);self.settings_button.pack(side='left')
        button(self.actions,'Giọng nói',ui.open_voice,compact=True).pack(side='left',padx=8)
        self.cancel_button=button(self.actions,'Hủy khởi động',ui.cancel_startup,compact=True);self.cancel_button.pack(side='right')
        bottom=tk.Frame(self.frame,bg=BG);bottom.pack(fill='x',padx=36,pady=(0,24))
        tk.Label(bottom,text='DỮ LIỆU TRÊN MÁY  /  GIỌNG NÓI TIẾNG VIỆT',fg='#61748f',bg=BG,font=('Segoe UI',8)).pack(side='left')
        button(bottom,'Mở nhật ký',ui.open_logs,compact=True).pack(side='right')
        self.show()
        self._animate()
    def show(self):
        self.visible=True;self.frame.place(x=0,y=0,relwidth=1,relheight=1);self.frame.lift()
    def reset(self):
        self.failed=False;self.progress=0;self.active_index=-1;self.started=time.monotonic()
        self.title.set('Đang mở ứng dụng…');self.detail.set('Đang chuẩn bị các thành phần chạy local.')
        self.retry_button.pack_forget();self.cancel_button.configure(state='normal',text='Hủy khởi động')
        self._paint_rows();self.show()
    def set_progress(self,data):
        if self.failed:return
        self.show()
        self.progress=max(self.progress,min(100,float(data.get('progress',0))))
        stage=data.get('stage','').lower()
        aliases={'zerotts':'tts','llm':'ollama','memory':'history'}
        stage=aliases.get(stage,stage)
        if stage in self.stage_keys:self.active_index=self.stage_keys.index(stage)
        self.title.set(data.get('label','Đang chuẩn bị…'))
        self.detail.set(data.get('detail','Model lớn có thể cần vài phút; bạn vẫn có thể mở cài đặt.'))
        self._paint_rows()
    def _paint_rows(self):
        for i,(mark,label) in enumerate(self.rows):
            done=self.progress>=100 or i<self.active_index
            current=i==self.active_index and not done
            mark.configure(text='✓' if done else ('●' if current else '○'),fg=CYAN if done or current else '#50617c')
            label.configure(fg=TEXT if done or current else MUTED)
        self.ui.theme.tree(self.frame)
    def ready(self):
        self.progress=100;self.title.set('Mọi thứ đã sẵn sàng');self.detail.set('Đang mở không gian trò chuyện…');self._paint_rows()
    def hide(self):
        self.visible=False;self.frame.place_forget()
    def fail(self,data):
        self.failed=True;self.show();self.title.set('Chưa thể khởi động')
        message=str(data.get('error',data.get('detail','Vui lòng kiểm tra cài đặt và thử lại.')))
        self.detail.set(message[:650]+('… Xem nhật ký để đọc đầy đủ.' if len(message)>650 else ''))
        self.cancel_button.configure(state='disabled',text='Đã dừng')
        self.retry_button.pack(side='right',padx=8);self.retry_button.configure(state='disabled' if self.ui.worker_running() else 'normal')
    def cancelled(self):
        self.failed=True;self.show();self.title.set('Đã hủy khởi động');self.detail.set('Bạn có thể chỉnh cài đặt rồi thử lại.')
        self.cancel_button.configure(state='disabled',text='Đã dừng');self.retry_button.pack(side='right',padx=8)
        self.retry_button.configure(state='disabled' if self.ui.worker_running() else 'normal')
    def _animate(self):
        if self.ui.closed:return
        if self.visible:
            self.phase+=.065
            self.elapsed.set(f'{int(time.monotonic()-self.started)//60:02d}:{int(time.monotonic()-self.started)%60:02d}')
            c=self.canvas;c.delete('all');cx,cy=210,82
            for radius,color,width in [(66,'#10263b',1),(54,'#1c3e51',2),(42,'#1e4c5b',1)]:
                c.create_oval(cx-radius,cy-radius,cx+radius,cy+radius,outline=color,width=width)
            c.create_arc(cx-54,cy-54,cx+54,cy+54,start=self.phase*70 if not self.failed else 90,extent=100 if not self.failed else 35,outline='#ed9c9c' if self.failed else CYAN,width=3,style='arc')
            c.create_oval(cx-32,cy-32,cx+32,cy+32,fill='#122b3b',outline='#2f6570')
            c.create_text(cx,cy-2,text='l',fill=TEXT,font=('Segoe UI',35,'bold'))
            for i in range(26):
                x=60+i*12;height=2+math.sin(self.phase*2+i*.4)**2*(10 if not self.failed else 3)
                c.create_line(x,155-height,x,155+height,fill='#35677a',width=2)
            width=max(1,self.bar.winfo_width());self.bar.delete('all')
            self.bar.create_rectangle(0,0,width*self.progress/100,5,fill=CYAN,outline='')
            self.ui.theme.canvas(c);self.ui.theme.canvas(self.bar)
        self.root.after(50,self._animate)
