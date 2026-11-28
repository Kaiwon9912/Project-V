import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from chat_settings import MODEL_DIR


def refresh_models(ui):
    def work():
        try:
            import ollama
            client=ollama.Client(host=os.getenv('OLLAMA_HOST','http://127.0.0.1:11434'),timeout=10)
            ui.emit('chat_models',[m.model for m in client.list().models])
        except Exception as error:
            ui.emit('notice','Không tải được danh sách model Ollama: '+str(error))
    threading.Thread(target=work,daemon=True).start()


def open_chat_settings(ui):
    old=getattr(ui,'chat_window',None)
    if old is not None and old.winfo_exists():
        old.lift()
        return
    win=ui.chat_window=tk.Toplevel(ui.root)
    win.title('Cài đặt AI • Vai trò & model')
    win.geometry('800x850')
    ttk.Button(win,text='Tương tác & bộ nhớ…',command=ui.open_interaction).pack(fill='x',padx=18,pady=(8,0))
    from action_dialog import open_action_settings
    ttk.Button(win,text='Cài đặt hành động AI → VRMA…',command=lambda:open_action_settings(ui)).pack(fill='x',padx=18,pady=(12,0))
    from context_dialog import open_context_settings
    ttk.Button(win,text='Ngữ cảnh • Thời gian & lịch sử…',command=lambda:open_context_settings(ui)).pack(fill='x',padx=18,pady=(8,0))
    body=ttk.Frame(win,padding=18)
    body.pack(fill='both',expand=True)
    data=ui.chat_settings.snapshot()
    ttk.Label(body,text='Vai trò (không bắt buộc)',font=('Segoe UI',12,'bold')).pack(anchor='w')
    role=tk.Text(body,height=4,wrap='word',font=('Segoe UI',11))
    role.insert('1.0',data['role'])
    role.pack(fill='x',pady=6)
    ttk.Label(body,text='Ví dụ: Bạn là gia sư tiếng Anh, giúp tôi luyện giao tiếp.').pack(anchor='w')
    ttk.Label(body,text='Cách trò chuyện (không bắt buộc)',font=('Segoe UI',12,'bold')).pack(anchor='w',pady=(16,0))
    style=tk.Text(body,height=4,wrap='word',font=('Segoe UI',11))
    style.insert('1.0',data['style'])
    style.pack(fill='x',pady=6)
    ttk.Label(body,text='Ví dụ: Xưng mình–bạn, trả lời ngắn, hỏi từng câu. Để trống = mặc định.').pack(anchor='w')
    source=tk.StringVar(value=data['source'])
    model=tk.StringVar(value=data['model'])
    local=tk.StringVar(value=data['local_path'])
    ttk.Radiobutton(body,text='Model có sẵn trong Ollama',variable=source,value='ollama').pack(anchor='w',pady=(18,4))
    row=ttk.Frame(body)
    row.pack(fill='x')
    picker=ui.chat_model_picker=ttk.Combobox(row,textvariable=model,values=ui.chat_models,state='readonly')
    picker.pack(side='left',fill='x',expand=True)
    ttk.Button(row,text='Làm mới',command=lambda:refresh_models(ui)).pack(side='right',padx=8)
    ttk.Radiobutton(body,text='Model GGUF local trong models\\llama',variable=source,value='local').pack(anchor='w',pady=(16,4))
    files=[str(p) for p in MODEL_DIR.rglob('*.gguf')] if MODEL_DIR.exists() else []
    if not local.get() and files:
        local.set(files[0])
    ttk.Combobox(body,textvariable=local,values=files).pack(fill='x')
    def browse():
        path=filedialog.askopenfilename(parent=win,initialdir=str(MODEL_DIR),filetypes=[('GGUF models','*.gguf')])
        if path:
            local.set(path)
            source.set('local')
    ttk.Button(body,text='Chọn tệp GGUF…',command=browse).pack(anchor='w',pady=6)
    ttk.Label(body,text='Tệp GGUF sẽ được nhập vào Ollama khi hỏi câu tiếp theo. Lần đầu có thể lâu và cần thêm dung lượng đĩa. Ollama phải đang chạy và hỗ trợ kiến trúc model. Không tự tải model mới từ mạng.',wraplength=710).pack(anchor='w',pady=10)
    status=tk.StringVar(value='Lưu để áp dụng từ câu hỏi tiếp theo. Lịch sử và bộ nhớ hiện tại được giữ.')
    ttk.Label(body,textvariable=status,wraplength=710).pack(anchor='w',pady=10)
    def save():
        try:
            ui.chat_settings.save(dict(role=role.get('1.0','end').strip(),style=style.get('1.0','end').strip(),
                                       source=source.get(),model=model.get(),local_path=local.get()))
            status.set('Đã lưu. Áp dụng từ câu hỏi tiếp theo, tự nạp lại khi mở ứng dụng.')
        except Exception as error:
            messagebox.showerror('Không lưu được',str(error),parent=win)
    ttk.Button(body,text='Lưu cài đặt',command=save).pack(side='right',pady=10)
    ttk.Button(body,text='Đóng',command=win.destroy).pack(side='right',padx=10)
    refresh_models(ui)
