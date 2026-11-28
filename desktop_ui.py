"""Polished native workspace; engine work and all model imports stay off Tk's thread."""
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog,messagebox,ttk
from collections import deque
from datetime import datetime
from pathlib import Path
import numpy as np
from voice_engine import VoiceSettings
from chat_settings import ChatSettings
from context_time import ContextSettings,tz_for
from avatar_actions import ActionSettings
from ui_theme import BG,PANEL,CARD,BORDER,TEXT,MUTED,CYAN,PURPLE,apply_theme,button,ThemeManager
from appearance import Appearance,THEMES
from interaction import InteractionSettings
from startup_view import StartupView

ROOT=Path(__file__).resolve().parent

class VoiceUI:
    def __init__(self):
        self.root=tk.Tk()
        self.root.title('Linh • Không gian trò chuyện')
        self.root.geometry('1160x850')
        self.root.minsize(960,740)
        self.root.configure(bg=BG)
        try:
            self._icon=tk.PhotoImage(file=str(ROOT/'assets/linh.png'))
            self.root.iconphoto(True,self._icon)
        except tk.TclError:
            pass
        self.style=apply_theme(self.root)
        self.appearance=Appearance(ROOT/'data/appearance.json')
        self.theme=ThemeManager(self.root,self.appearance.theme)
        self.theme_var=tk.StringVar(value=THEMES[self.appearance.theme])
        self.events=queue.Queue()
        self.chat_settings=ChatSettings(ROOT/'data/chat-settings.json')
        self.action_settings=ActionSettings(ROOT/'data/avatar-actions')
        self.context_settings=ContextSettings(ROOT/'data/context-settings.json')
        self.interaction_settings=InteractionSettings(ROOT/'data/interaction-settings.json')
        from tiktok_live import LiveComments
        self.live_comments=LiveComments(ROOT/'data/tiktok-live-settings.json', upgraded=True,
                                       on_join=lambda name: self.emit('notice', f'👋 {name} đã tham gia livestream'))
        self.history_sources=[]
        self.voice_settings=VoiceSettings(ROOT/'data/voice-settings.json')
        self.history_gate=threading.Lock()
        self.interaction_phase='idle'
        self.voice_commands=queue.Queue();self.chat_models=[];self.voice_names=[];self.voice_active_device='Chưa nạp'
        self.lock=threading.Lock();self.output=None;self.output_schedule=deque(maxlen=300)
        self.output_rate=16000;self.output_started=0
        self.cancel,self.shutdown=threading.Event(),threading.Event()
        self.closed=False;self.is_ready=False;self._engine=None;self._worker=None;self._worker_generation=0;self._tick_started=False
        self.status=tk.StringVar(value='Đang khởi động…')
        self.session_label=tk.StringVar(value='ĐANG CHUẨN BỊ');self.model_text=tk.StringVar(value='Chưa kết nối')
        self.voice_text=tk.StringVar(value='TTS · đang chờ');self.clock_text=tk.StringVar();self.auto_scroll=tk.BooleanVar(value=True)
        self._last_clock=0;self._transcript_started=False
        self._build_workspace()
        self.loading_view=StartupView(self)
        self.theme.apply(self.appearance.theme)
        self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.root.bind('<Escape>',lambda event:self.stop() if self.is_ready else None)
        self.root.bind('<Control-comma>',lambda event:self.open_chat())
        self.root.bind('<Control-3>',lambda event:self.open_avatar())
        self.root.bind('<Control-Shift-C>',lambda event:self.copy_transcript())
        self.root.bind('<F1>',lambda event:self.show_help())

    def _build_workspace(self):
        shell=tk.Frame(self.root,bg=BG);shell.pack(fill='both',expand=True)
        sidebar=tk.Frame(shell,bg='#0c1423',width=212);sidebar.pack(side='left',fill='y');sidebar.pack_propagate(False)
        brand=tk.Frame(sidebar,bg='#0c1423');brand.pack(fill='x',padx=22,pady=(20,18))
        tk.Label(brand,text='linh',fg=TEXT,bg='#0c1423',font=('Segoe UI',32,'bold')).pack(anchor='w')
        tk.Label(brand,text='VOICE COMPANION',fg=CYAN,bg='#0c1423',font=('Segoe UI',8,'bold')).pack(anchor='w',pady=(1,0))
        tk.Label(sidebar,text='KHÔNG GIAN',fg='#5f7390',bg='#0c1423',font=('Segoe UI',8,'bold')).pack(anchor='w',padx=24,pady=(0,8))
        for label,action in [('●  Hội thoại',lambda:self.chat.focus_set()),('▶  Phòng điều khiển LIVE',self.open_live),('▣  Sân khấu (LIVE Studio/OBS)',self.open_stage),('◇  Nhân vật 3D',self.open_avatar),('Giả lập bình luận',self.open_simulator),('Tương tác quà tặng',self.open_gifts)]:
            control=button(sidebar,label,action,compact=True);control.configure(anchor='w',bg='#163139' if 'Hội' in label else '#0c1423',fg=CYAN if 'Hội' in label else TEXT,pady=7)
            control.pack(fill='x',padx=12,pady=3)
        tk.Frame(sidebar,height=1,bg='#1c2940').pack(fill='x',padx=22,pady=14)
        tk.Label(sidebar,text='TÙY CHỈNH',fg='#5f7390',bg='#0c1423',font=('Segoe UI',8,'bold')).pack(anchor='w',padx=24,pady=(0,8))
        for label,action in [('Giọng nói',self.open_voice),('Vai trò & model',self.open_chat),('Tương tác & bộ nhớ',self.open_interaction),('Ngữ cảnh & lịch sử',self.open_context),('Hành động nhân vật',self.open_actions)]:
            control=button(sidebar,label,action,compact=True);control.configure(bg='#0c1423',anchor='w',pady=7);control.pack(fill='x',padx=12,pady=3)
        footer=tk.Frame(sidebar,bg='#0c1423');footer.pack(side='bottom',fill='x',padx=18,pady=14)
        button(footer,'Phím tắt  /  F1',self.show_help,compact=True).pack(fill='x',pady=(0,10))
        tk.Label(footer,text='DỮ LIỆU TRÊN MÁY',bg='#0c1423',fg='#61748e',font=('Segoe UI',8,'bold')).pack(anchor='w')
        tk.Label(footer,textvariable=self.clock_text,bg='#0c1423',fg=MUTED,font=('Segoe UI',9),justify='left').pack(anchor='w',pady=(7,0))
        metadata=tk.Frame(sidebar,bg='#101e30',padx=12,pady=12);metadata.pack(side='bottom',fill='x',padx=14,pady=8)
        tk.Label(metadata,text='MODEL HỘI THOẠI',bg='#101e30',fg='#617c9e',font=('Segoe UI',7,'bold')).pack(anchor='w')
        tk.Label(metadata,textvariable=self.model_text,bg='#101e30',fg=TEXT,font=('Segoe UI',9),wraplength=160,justify='left').pack(anchor='w',pady=(6,12))
        tk.Label(metadata,text='GIỌNG ĐỌC',bg='#101e30',fg='#617c9e',font=('Segoe UI',7,'bold')).pack(anchor='w')
        tk.Label(metadata,textvariable=self.voice_text,bg='#101e30',fg=CYAN,font=('Segoe UI',9),wraplength=160).pack(anchor='w',pady=(6,0))
        main=tk.Frame(shell,bg=BG);main.pack(side='left',fill='both',expand=True,padx=28,pady=24)
        top=tk.Frame(main,bg=BG);top.pack(fill='x')
        tk.Label(top,text='Không gian trò chuyện',fg=TEXT,bg=BG,font=('Segoe UI',22,'bold')).pack(side='left')
        self.make_theme_picker(top).pack(side='right',padx=8)
        self.restart_button=button(top,'Khởi động lại',self.retry_startup,compact=True)
        tk.Label(top,textvariable=self.session_label,fg=CYAN,bg='#112831',padx=12,pady=7,font=('Segoe UI',8,'bold')).pack(side='right')
        tk.Label(main,text='Nhập tin nhắn hoặc theo dõi bình luận LIVE. Linh sẽ phản hồi bằng giọng nói.',fg=MUTED,bg=BG,font=('Segoe UI',10)).pack(anchor='w',pady=(8,20))
        signal=tk.Frame(main,bg=PANEL,highlightbackground=BORDER,highlightthickness=1);signal.pack(fill='x')
        signal_top=tk.Frame(signal,bg=PANEL);signal_top.pack(fill='x',padx=18,pady=(15,0))
        tk.Label(signal_top,text='VOICE SPACE',fg='#8aa1c0',bg=PANEL,font=('Segoe UI',8,'bold')).pack(side='left')
        self.visual=tk.Canvas(signal,bg=PANEL,height=170,highlightthickness=0);self.visual.pack(fill='x',padx=10)
        state=tk.Frame(main,bg=BG);state.pack(fill='x',pady=(14,18))
        tk.Label(state,text='●',fg=CYAN,bg=BG,font=('Segoe UI',11)).pack(side='left')
        tk.Label(state,textvariable=self.status,fg=TEXT,bg=BG,font=('Segoe UI',10),anchor='w',wraplength=640).pack(side='left',fill='x',expand=True,padx=8)
        self.stop_button=button(state,'Dừng AI  ·  Esc',self.stop,compact=True);self.stop_button.pack(side='right')
        labels=tk.Frame(main,bg=BG);labels.pack(fill='x',pady=(0,10))
        tk.Label(labels,text='HỘI THOẠI',fg=MUTED,bg=BG,font=('Segoe UI',9,'bold')).pack(side='left')
        button(labels,'Xuất',self.export_transcript,compact=True).pack(side='right',padx=(6,0))
        button(labels,'Nguồn lịch sử',self.open_sources,compact=True).pack(side='right',padx=4)
        button(labels,'Sao chép',self.copy_transcript,compact=True).pack(side='right',padx=6)
        tk.Checkbutton(labels,text='Tự cuộn',variable=self.auto_scroll,bg=BG,fg=MUTED,selectcolor=CARD,activebackground=BG,activeforeground=TEXT,bd=0,font=('Segoe UI',9)).pack(side='right',padx=8)
        self.history_tabs=ttk.Notebook(main);self.history_tabs.pack(fill='both',expand=True)
        holder=tk.Frame(self.history_tabs,bg=PANEL,highlightbackground=BORDER,highlightthickness=1)
        self.history_tabs.add(holder,text='Hội thoại')
        log_page=ttk.Frame(self.history_tabs);self.history_tabs.add(log_page,text='Log phản hồi & thống kê')
        from response_log_panel import ResponseLogPanel
        self.response_panel=ResponseLogPanel(log_page,self)
        self.chat=tk.Text(holder,bg=PANEL,fg=TEXT,font=('Segoe UI',11),height=6,wrap='word',relief='flat',padx=22,pady=18,state='disabled',spacing1=4,spacing3=6,selectbackground='#2a4769',insertbackground=CYAN)
        scrollbar=ttk.Scrollbar(holder,command=self.chat.yview,orient='vertical')
        scrollbar.pack(side='right',fill='y');self.chat.configure(yscrollcommand=scrollbar.set);self.chat.pack(fill='both',expand=True)
        self.chat.tag_configure('user',foreground=CYAN,font=('Segoe UI',11,'bold'))
        self.chat.tag_configure('assistant',foreground=PURPLE,font=('Segoe UI',11,'bold'))
        self.chat.tag_configure('notice',foreground=MUTED,font=('Segoe UI',9))
        self.chat.tag_configure('welcome',foreground='#7a8eab',font=('Segoe UI',12))
        self.chat.configure(state='normal');self.chat.insert('end',"""Câu chuyện bắt đầu từ giọng nói của bạn.

Lịch sử gần đây sẽ hiện ở đây khi ứng dụng sẵn sàng.""",'welcome');self.chat.configure(state='disabled')
        command_row=ttk.Frame(main);command_row.pack(fill='x',pady=(8,0))
        self.command_text=tk.StringVar()
        entry=ttk.Entry(command_row,textvariable=self.command_text);entry.pack(side='left',fill='x',expand=True)
        entry.bind('<Return>',lambda event:self.send_command())
        ttk.Button(command_row,text='Gửi tin nhắn',command=self.send_command).pack(side='right',padx=(6,0))
        bottom=tk.Frame(main,bg=BG);bottom.pack(fill='x',pady=(12,0))
        tk.Label(bottom,text='Bình luận & quà tặng LIVE  ·  Esc để dừng AI',bg=BG,fg='#647b9a',font=('Segoe UI',8)).pack(side='left')
        tk.Label(bottom,text='Ctrl + 3  Avatar',bg=BG,fg='#647b9a',font=('Segoe UI',8)).pack(side='right')

    def open_simulator(self):
        if not getattr(self,'avatar_server',None):
            from avatar_3d import AvatarServer
            self.avatar_server=AvatarServer(self)
        self.avatar_server.open_simulator()
    def open_gifts(self):
        if not getattr(self,'avatar_server',None):
            from avatar_3d import AvatarServer
            self.avatar_server=AvatarServer(self)
        self.avatar_server.open_gifts()
    def send_command(self):
        text=self.command_text.get().strip()
        if not text:return
        if not self.is_ready:
            messagebox.showinfo('Chưa sẵn sàng','Chờ model nạp xong để trò chuyện.',parent=self.root);return
        self.stop();self.voice_commands.put(('correct',text));self.command_text.set('')
    def set_phase(self,phase):
        self.interaction_phase=phase
        if getattr(self,'avatar_server',None):self.avatar_server.set_phase(phase)
    def open_interaction(self):
        from interaction_dialog import open_interaction_settings
        open_interaction_settings(self)
    def open_sources(self):
        from interaction_dialog import open_sources
        open_sources(self)
    def open_chat(self):
        from chat_dialog import open_chat_settings
        open_chat_settings(self)
    def make_theme_picker(self,parent):
        picker=ttk.Combobox(parent,textvariable=self.theme_var,values=list(THEMES.values()),state='readonly',width=16)
        picker.bind('<<ComboboxSelected>>',lambda event:self.change_theme())
        return picker
    def change_theme(self):
        name=next(key for key,label in THEMES.items() if label==self.theme_var.get())
        try:self.appearance.save(name)
        except OSError as error:
            messagebox.showerror('Không lưu được theme',str(error),parent=self.root);return
        self.theme.apply(name)
    def open_voice(self):
        from voice_dialog import open_voice_settings
        open_voice_settings(self)
    def open_context(self):
        from context_dialog import open_context_settings
        open_context_settings(self)
    def open_actions(self):
        from action_dialog import open_action_settings
        open_action_settings(self)
    def open_avatar(self):
        from avatar_3d import open_avatar
        open_avatar(self)
        self.avatar_server.set_phase(self.interaction_phase)
    def open_live(self):
        from avatar_3d import open_avatar
        open_avatar(self,live=True)
        self.avatar_server.set_phase(self.interaction_phase)
    def open_stage(self):
        from avatar_3d import open_stage
        open_stage(self)
        self.avatar_server.set_phase(self.interaction_phase)
    def open_logs(self):
        path=ROOT/'data/logs';path.mkdir(parents=True,exist_ok=True)
        try:os.startfile(str(path))
        except OSError as error:messagebox.showerror('Không mở được thư mục',str(error),parent=self.root)
    def show_help(self):
        messagebox.showinfo('Phím tắt & thao tác', """Esc — Dừng AI nói
Ctrl + , — Cài đặt AI
Ctrl + 3 — Mở Avatar 3D
Ctrl + Shift + C — Sao chép hội thoại đang xem
F1 — Hướng dẫn phím tắt

Trong Avatar: H — Ẩn/hiện giao diện, F — Toàn màn hình, Esc — Trở lại.

Xuất/Sao chép chỉ dùng phần hội thoại đang hiển thị; lịch sử đầy đủ ở Ngữ cảnh & lịch sử.""",parent=self.root)
    def _remove_placeholder(self):
        if self._transcript_started:return
        self._transcript_started=True;self.chat.configure(state='normal');self.chat.delete('1.0','end');self.chat.configure(state='disabled')
    def copy_transcript(self):
        if not self._transcript_started:return
        text=self.chat.get('1.0','end-1c').strip()
        if not text:return
        self.root.clipboard_clear();self.root.clipboard_append(text);self.status.set('Đã sao chép phần hội thoại đang hiển thị')
    def export_transcript(self):
        if not self._transcript_started:return
        path=filedialog.asksaveasfilename(parent=self.root,title='Xuất hội thoại đang hiển thị',defaultextension='.txt',filetypes=[('Văn bản UTF-8','*.txt')],initialfile='linh-hoi-thoai-'+datetime.now().strftime('%Y%m%d-%H%M')+'.txt')
        if path:
            try:Path(path).write_text(self.chat.get('1.0','end-1c'),encoding='utf-8');self.status.set('Đã xuất hội thoại đang hiển thị')
            except OSError as error:messagebox.showerror('Không xuất được',str(error),parent=self.root)
    def _update_clock(self):
        now=time.monotonic()
        if now-self._last_clock<1:return
        self._last_clock=now
        zone=tz_for(self.context_settings.snapshot()['timezone'])
        self.clock_text.set(datetime.now(zone).strftime('%d.%m.%Y  /  %H:%M'))
        name=self.appearance.reload()
        if name!=self.theme.name:
            self.theme_var.set(THEMES[name]);self.theme.apply(name)
    def worker_running(self):
        return self._worker is not None and self._worker.is_alive()
    def start_engine(self,engine=None):
        if self.closed or self.worker_running():return False
        if engine is not None:self._engine=engine
        if self._engine is None:return False
        # No old lifecycle/ready event may advance a newly retried startup.
        while True:
            try:self.events.get_nowait()
            except queue.Empty:break
        self._transcript_started=False
        self.chat.configure(state='normal');self.chat.delete('1.0','end');self.chat.configure(state='disabled')
        self.cancel,self.shutdown=threading.Event(),threading.Event()
        self.is_ready=False;self.session_label.set('ĐANG CHUẨN BỊ')
        self.restart_button.pack_forget();self.clear_output();self.loading_view.reset()
        while not self.voice_commands.empty():
            try:self.voice_commands.get_nowait()
            except queue.Empty:break
        self._worker_generation+=1;generation=self._worker_generation
        cancel,shutdown=self.cancel,self.shutdown
        def work():
            try:self._engine(cancel,shutdown)
            except Exception as error:
                if self.is_ready:self.emit('error',str(error))
                else:self.emit('startup_failed',dict(stage='unknown',error=str(error)))
            finally:self.emit('worker_exited',generation)
        self._worker=threading.Thread(target=work,daemon=True,name='linh-engine');self._worker.start();return True
    def retry_startup(self):
        if self.worker_running():
            self.loading_view.detail.set('Đang chờ phiên trước dừng xong.');return False
        return self.start_engine()
    def cancel_startup(self):
        self.cancel.set();self.shutdown.set()
        self.loading_view.title.set('Đang dừng khởi động…')
        self.loading_view.detail.set('Đang chờ bước nạp hiện tại trả quyền điều khiển; không đóng model cưỡng bức.')
        self.loading_view.cancel_button.configure(state='disabled',text='Đang dừng…')

    def process_event(self,kind,value):
        if kind=='startup':
            self.loading_view.set_progress(value)
        elif kind=='ready':
            if self.shutdown.is_set():return
            self.is_ready=True;self.session_label.set('SẴN SÀNG')
            self.model_text.set(str(value.get('llm','Ollama'))[:90])
            self.voice_text.set(str(value.get('tts','ZeroTTS'))+' · '+str(value.get('device',self.voice_active_device)).upper())
            self.loading_view.ready();self.status.set('Sẵn sàng • Nhập tin nhắn hoặc theo dõi bình luận LIVE')
            self.set_phase('idle')
            generation=self._worker_generation
            def reveal():
                if not self.closed and self.is_ready and generation==self._worker_generation:self.loading_view.hide()
            self.root.after(350,reveal)
        elif kind=='startup_failed':
            self.is_ready=False;self.session_label.set('CẦN KIỂM TRA')
            if not self.loading_view.failed:self.loading_view.fail(value)
        elif kind=='startup_cancelled':
            self.is_ready=False;self.loading_view.cancelled()
        elif kind=='worker_exited':
            if value!=self._worker_generation:return
            if self.loading_view.visible:
                if not self.loading_view.failed:self.loading_view.cancelled()
                self.loading_view.retry_button.configure(state='normal')
            if self.is_ready:
                self.is_ready=False;self.session_label.set('PHIÊN ĐÃ KẾT THÚC');self.restart_button.pack(side='right',padx=8)
        elif kind == 'status':
            self.status.set(value)
        elif kind == 'interaction_phase':
            self.set_phase(value)
        elif kind == 'history_sources':
            self.history_sources=value
            if value:self.append('\n[Nguồn lịch sử: '+', '.join('#'+str(s['id'])+' • '+s['date'] for s in value)+']\n','notice')
        elif kind == 'avatar_stop':
            self.stop()
        elif kind == 'speech_comment':
            if self.avatar_server:
                self.avatar_server.set_speech_comment(value)
        elif kind == 'speech_comment_fade':
            if getattr(self, 'avatar_server', None):
                self.avatar_server.fade_speech_comment()
        elif kind == 'subtitle':
            if getattr(self, 'avatar_server', None):
                self.avatar_server.set_subtitle(value)
        elif kind == 'open_dialog':
            opener=dict(voice=self.open_voice,chat=self.open_chat,interaction=self.open_interaction,
                        context=self.open_context,actions=self.open_actions,logs=self.open_logs).get(value)
            if opener:
                self.root.deiconify();self.root.lift();opener()
        elif kind == 'open_action_settings':
            from action_dialog import open_action_settings
            open_action_settings(self)
        elif kind == 'avatar_action':
            if getattr(self, 'avatar_server', None):
                self.avatar_server.dispatch(value)
            self.append('\n[Biểu cảm: '+value['emotion']+' • Động tác: '+value['name']+']\n', 'notice')
        elif kind == 'avatar_cancel':
            if getattr(self, 'avatar_server', None):
                self.avatar_server.cancel_actions()
        elif kind == 'speech_finished':
            if getattr(self, 'avatar_server', None):
                self.avatar_server.finish_speech()
        elif kind == 'chat_models':
            self.chat_models = value
            picker = getattr(self, 'chat_model_picker', None)
            if picker is not None and picker.winfo_exists():
                picker.configure(values=value)
        elif kind == 'voices':
            self.voice_names = value
            picker = getattr(self, 'voice_picker', None)
            if picker is not None and picker.winfo_exists():
                picker.configure(values=['']+value)
                picker.set(self.voice_settings.snapshot()['voice'])
        elif kind == 'voice_device':
            self.voice_active_device = value.upper()
            label = getattr(self, 'voice_device_label', None)
            if label is not None and label.winfo_exists():
                label.configure(text='Đang chạy: '+self.voice_active_device)
        elif kind == 'history':
            if value:self._remove_placeholder()
            for item in value:
                role = 'Bạn' if item['role']=='user' else 'AI'
                self.append(f"{role}  ·  {item['content']}\n\n", item['role'])
        elif kind == 'user':
            self._remove_placeholder()
            self.append('\nBạn  ·  ', 'user')
            self.append(value+'\n\n')
        elif kind == 'assistant_start':
            self._remove_placeholder()
            self.append('AI  ·  ', 'assistant')
        elif kind == 'assistant_token':
            self.append(value)
        elif kind == 'interrupted':
            self.append('\n[Đã ngắt phản hồi]\n', 'notice')
        elif kind == 'error':
            self._remove_placeholder()
            self.append('\nLỗi: '+value+'\n', 'notice')
            self.status.set('Có lỗi • Xem chi tiết trong hội thoại')
        elif kind == 'notice':
            self.append('\n'+value+'\n', 'notice')
        elif kind == 'ended':
            self.is_ready=False
            self.session_label.set('PHIÊN ĐÃ KẾT THÚC')
            self.restart_button.pack(side='right',padx=8)
            self.clear_output()

    def emit(self, kind, value):
        self.events.put((kind, value))


    def set_output(self, samples, rate):
        with self.lock:
            self.output = samples
            self.output_rate = rate
            self.output_started = time.monotonic()

    def clear_output(self):
        with self.lock:
            self.output = None
            self.output_schedule.clear()

    def schedule_output(self,samples,rate,due):
        with self.lock:
            self.output_schedule.append((due,samples.copy(),rate))

    def stop(self):
        self.cancel.set()
        self.set_phase('idle')
        if getattr(self, 'avatar_server', None):
            self.avatar_server.cancel_actions()
            self.avatar_server.set_subtitle('')
        self.clear_output()
        self.status.set('Đã yêu cầu dừng • Vẫn theo dõi bình luận' if self.is_ready else 'Đã yêu cầu dừng')

    def append(self, text, tag=None):
        self._remove_placeholder()
        self.chat.configure(state='normal')
        self.chat.insert('end', text, tag or ())
        self.chat.configure(state='disabled')
        if self.auto_scroll.get():self.chat.see('end')

    def tick(self):
        if self.closed:
            return
        self.live_comments.game_tick()
        # Drain in batches so long responses never block animation or input.
        for _ in range(200):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            self.process_event(kind,value)
        with self.lock:
            now=time.monotonic()
            while self.output_schedule and self.output_schedule[0][0]<=now:
                self.output_started,self.output,self.output_rate=self.output_schedule.popleft()
            start = int((time.monotonic()-self.output_started)*self.output_rate)
            output = None if self.output is None else self.output[start:start+max(1,int(self.output_rate*.045))].copy()
        self.draw(output)
        if getattr(self, 'avatar_server', None):
            audio_level = 0. if output is None or not len(output) else float(np.sqrt(np.mean(output*output)))
            self.avatar_server.publish(audio_level, self.status.get())
        self._update_clock()
        self.root.after(33, self.tick)

    def draw(self, output):
        c=self.visual;c.delete('all')
        w,h=max(c.winfo_width(),420),c.winfo_height();left,right=24,w-24
        center,baseline=w/2,h*.54
        c.create_text(left+4,28,text='AI / GIỌNG ĐỌC',fill=MUTED,anchor='w',font=('Segoe UI',10,'bold'))
        c.create_line(left+4,baseline,right-4,baseline,fill='#26354d')
        level=0 if output is None or not len(output) else float(np.sqrt(np.mean(output*output)))
        radius=26+min(level*90,10)
        for extra,shade in ((10,'#1b2342'),(5,'#302a55'),(0,'#493b78')):
            c.create_oval(center-radius-extra,baseline-radius-extra,center+radius+extra,baseline+radius+extra,outline=shade,width=3)
        if output is not None and len(output)>1:
            indexes=np.linspace(0,len(output)-1,180).astype(int);points=[]
            for i,sample in enumerate(output[indexes]):points.extend((left+4+(right-left-8)*i/179,baseline-float(np.clip(sample*3,-1,1))*40))
            c.create_line(*points,fill=PURPLE,width=2,smooth=True)
        c.create_text(center,h-22,text='Đang phát giọng AI' if level>.003 else 'Chờ phản hồi',fill=PURPLE if level>.003 else MUTED,font=('Segoe UI',10))
        self.theme.canvas(c)

    def close(self):
        if self.closed:return
        self.closed = True
        self.cancel.set()
        self.shutdown.set()
        self.live_comments.close()
        if getattr(self, 'avatar_server', None):
            self.avatar_server.close()
        # Flush pending ttk ThemeChanged idle work while widgets still exist.
        self.root.update_idletasks()
        for timer in self.root.tk.call('after','info'):
            try:self.root.after_cancel(timer)
            except tk.TclError:pass
        self.root.destroy()

    def run(self,engine):
        self.start_engine(engine)
        if not self._tick_started:self._tick_started=True;self.tick()
        self.root.mainloop()
