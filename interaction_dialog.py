"""Editable explicit memories, source inspection, and persistent interaction controls."""
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from conversation import Memory

ROOT = Path(__file__).resolve().parent


def open_sources(ui):
    sources = getattr(ui, 'history_sources', [])
    win=tk.Toplevel(ui.root);win.title('Nguồn lịch sử của phản hồi gần nhất');win.geometry('820x570')
    text=tk.Text(win,wrap='word',padx=15,pady=15);text.pack(fill='both',expand=True)
    memory=Memory(ROOT/'data/conversation.sqlite3')
    try:
        if not sources:text.insert('end','Chưa có nguồn lịch sử được truy xuất trong phản hồi này.')
        for source in sources:
            row=memory.db.execute('SELECT role,content FROM history WHERE id=?',(source['id'],)).fetchone()
            text.insert('end',f"\n#{source['id']} • {source['date']}\n")
            text.insert('end',f'{row[0]}: {row[1]}\n' if row else 'Tin nhắn đã được xóa.\n')
    finally:memory.db.close()
    text.configure(state='disabled')


def open_interaction_settings(ui):
    old=getattr(ui,'interaction_window',None)
    if old is not None and old.winfo_exists():old.lift();return
    win=ui.interaction_window=tk.Toplevel(ui.root);win.title('Tương tác & bộ nhớ');win.geometry('820x700')
    tabs=ttk.Notebook(win);tabs.pack(fill='both',expand=True,padx=16,pady=16)
    config=ttk.Frame(tabs,padding=18);mem=ttk.Frame(tabs,padding=18)
    tabs.add(config,text='Tương tác');tabs.add(mem,text='AI nhớ gì về bạn')
    data=ui.interaction_settings.snapshot();variables={}
    for key,label in [('proactive','Cho phép AI chủ động hỏi tiếp khi im lặng')]:
        variables[key]=tk.BooleanVar(value=data[key])
        ttk.Checkbutton(config,text=label,variable=variables[key]).pack(anchor='w',pady=10)
    for key,label,low,high in [('idle_seconds','Chờ im lặng (giây)',30,3600),('cooldown_seconds','Khoảng cách tối thiểu giữa các lần chủ động (giây)',60,86400),('quiet_start','Không làm phiền từ giờ',0,23),('quiet_end','Đến giờ',0,23)]:
        row=ttk.Frame(config);row.pack(fill='x',pady=10)
        ttk.Label(row,text=label).pack(side='left');variables[key]=tk.StringVar(value=str(data[key]))
        ttk.Spinbox(row,from_=low,to=high,textvariable=variables[key],width=9).pack(side='right')
    ttk.Label(config,wraplength=730,text='AI chỉ chủ động sau khi bạn đã trò chuyện trong phiên này, tối đa một lần cho đến khi bạn trả lời. Không chủ động lúc đang nghe hoặc đang chờ xác nhận bản nghe. Giờ theo cài đặt Ngữ cảnh; giờ bắt đầu = kết thúc nghĩa là không có giờ yên lặng. Mặc định tắt chủ động, yên lặng 22h–8h.').pack(anchor='w',pady=15)
    def save():
        try:
            ui.interaction_settings.save({key:var.get() for key,var in variables.items()})
            messagebox.showinfo('Đã lưu','Áp dụng ngay và lưu cho lần mở sau.',parent=win)
        except Exception as error:messagebox.showerror('Không lưu được',str(error),parent=win)
    ttk.Button(config,text='Lưu cài đặt',command=save).pack(anchor='e',pady=10)
    def try_proactive():
        if not ui.is_ready:
            messagebox.showinfo('Chưa sẵn sàng','Chờ app nạp xong model rồi thử lại.',parent=win);return
        ui.voice_commands.put(('nudge',''))
    ttk.Button(config,text='Thử chủ động ngay',command=try_proactive).pack(anchor='e',pady=8)
    ttk.Label(config,text='Thử ngay bỏ qua thời gian chờ và giờ yên lặng; được xử lý lần lượt cùng các yêu cầu hội thoại. Muốn tự động, bật tùy chọn chủ động rồi bấm Lưu.',wraplength=730).pack(anchor='w',pady=8)
    ttk.Button(config,text='Tạm ngừng chủ động đến lượt nói tiếp',command=lambda:ui.voice_commands.put(('pause_proactive',''))).pack(anchor='e')
    ttk.Label(mem,text='Bộ nhớ do bạn thêm hoặc yêu cầu “nhớ rằng …”. Chọn một dòng để sửa.',wraplength=720).pack(anchor='w')
    holder=ttk.Frame(mem);holder.pack(fill='both',expand=True,pady=10)
    listing=ttk.Treeview(holder,columns=('content',),show='headings',height=9)
    listing.heading('content',text='Thông tin AI đang nhớ');listing.column('content',width=680)
    scroll=ttk.Scrollbar(holder,orient='vertical',command=listing.yview);scroll.pack(side='right',fill='y');listing.configure(yscrollcommand=scroll.set)
    listing.pack(side='left',fill='both',expand=True)
    editor=tk.Text(mem,height=5,wrap='word');editor.pack(fill='x',pady=8)
    rows={}
    def load():
        memory=Memory(ROOT/'data/conversation.sqlite3')
        try:
            rows.clear()
            for child in listing.get_children():listing.delete(child)
            for rowid,content in memory.list_memories():
                rows[str(rowid)]=content;listing.insert('','end',iid=str(rowid),values=(content,))
        finally:memory.db.close()
    def select(event):
        chosen=listing.selection()
        if chosen:editor.delete('1.0','end');editor.insert('1.0',rows[chosen[0]])
    listing.bind('<<TreeviewSelect>>',select)
    def mutate(mode):
        if not ui.history_gate.acquire(blocking=False):
            messagebox.showinfo('Đang xử lý','Dừng AI và chờ hết lượt trước khi sửa bộ nhớ.',parent=win);return
        memory=None
        try:
            chosen=listing.selection()
            if mode!='add' and not chosen:raise ValueError('Chọn một dòng bộ nhớ trước')
            if mode=='delete' and not messagebox.askyesno('Quên thông tin này?',rows[chosen[0]],parent=win,default='no'):return
            memory=Memory(ROOT/'data/conversation.sqlite3')
            if mode=='add':memory.remember(editor.get('1.0','end').strip())
            elif mode=='edit':memory.edit_memory(int(chosen[0]),editor.get('1.0','end').strip())
            else:memory.delete_memory(int(chosen[0]))
            load();editor.delete('1.0','end')
        except Exception as error:messagebox.showerror('Không sửa được',str(error),parent=win)
        finally:
            if memory:memory.db.close()
            ui.history_gate.release()
    buttons=ttk.Frame(mem);buttons.pack(fill='x',pady=8)
    for label,mode in [('Thêm mới','add'),('Lưu sửa','edit'),('Quên dòng đã chọn…','delete')]:
        ttk.Button(buttons,text=label,command=lambda mode=mode:mutate(mode)).pack(side='left',padx=4)
    ttk.Button(buttons,text='Làm mới',command=load).pack(side='right')
    ttk.Label(mem,text='Sửa bộ nhớ không sửa lịch sử gốc. Có thể xóa lịch sử riêng trong Ngữ cảnh & lịch sử.',wraplength=710).pack(anchor='w',pady=8)
    load()
