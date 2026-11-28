"""Context controls, time-range history viewer and explicit deletion confirmation."""
import tkinter as tk
from tkinter import ttk,messagebox
from pathlib import Path
from datetime import datetime,timedelta
from context_time import tz_for,utc_sql,local_stamp,deletion_window
from conversation import Memory

ROOT=Path(__file__).resolve().parent

def confirm_delete(ui,value,parent):
    # Serialize against an entire voice turn: no in-flight reply can resurrect deleted context.
    if not ui.history_gate.acquire(blocking=False):
        messagebox.showinfo('Đang xử lý','AI đang xử lý một lượt nói. Bấm Dừng AI, chờ phản hồi kết thúc rồi thử lại.',parent=parent)
        return None
    memory=None
    try:
        start,end,label=deletion_window(value)
        memory=Memory(ROOT/'data/conversation.sqlite3')
        count=memory.history_count(start,end)
        if not count:
            messagebox.showinfo('Không có dữ liệu','Không có tin nhắn trong khoảng đã chọn.',parent=parent);return 0
        if not messagebox.askyesno('Xác nhận xóa lịch sử',f'{label}\n\nSẽ xóa {count} tin nhắn người dùng và AI. Không hoàn tác trong ứng dụng.\nBộ nhớ dài hạn và file backup cũ vẫn được giữ.\n\nBạn có chắc chắn muốn xóa?',parent=parent,default='no'):
            return None
        removed=memory.delete_history(start,end)
        ui.stop()
        # Drop queued old transcript fragments before drawing surviving history.
        import queue
        retained=[]
        while True:
            try:item=ui.events.get_nowait()
            except queue.Empty:break
            if item[0] not in ('user','history','assistant_start','assistant_token','interrupted','avatar_action'):retained.append(item)
        for item in retained:ui.events.put(item)
        ui.chat.configure(state='normal');ui.chat.delete('1.0','end');ui.chat.configure(state='disabled')
        ui.emit('history',memory.recent())
        return removed
    finally:
        if memory:memory.db.close()
        ui.history_gate.release()

def open_context_settings(ui):
    old=getattr(ui,'context_window',None)
    if old is not None and old.winfo_exists():old.lift();return
    win=ui.context_window=tk.Toplevel(ui.root);win.title('Ngữ cảnh • Thời gian & lịch sử');win.geometry('850x730')
    notebook=ttk.Notebook(win);notebook.pack(fill='both',expand=True,padx=15,pady=15)
    config=ttk.Frame(notebook,padding=18);history=ttk.Frame(notebook,padding=18)
    notebook.add(config,text='Ngữ cảnh & thời gian');notebook.add(history,text='Lịch sử & xóa')
    values=ui.context_settings.snapshot();variables={}
    variables['timezone']=tk.StringVar(value=values['timezone'])
    ttk.Label(config,text='Múi giờ dùng cho AI và lịch sử:').pack(anchor='w')
    ttk.Combobox(config,textvariable=variables['timezone'],values=['Asia/Ho_Chi_Minh','UTC','Máy tính'],state='readonly').pack(fill='x',pady=8)
    clock=tk.StringVar()
    def tick():
        if not win.winfo_exists():return
        clock.set('Hiện tại: '+datetime.now(tz_for(variables['timezone'].get())).strftime('%Y-%m-%d %H:%M:%S %z'))
        win.after(1000,tick)
    ttk.Label(config,textvariable=clock).pack(anchor='w',pady=10);tick()
    for key,label,low,high in [('max_chars','Ngân sách nội dung gửi AI (ký tự)',1000,32000),('recent_count','Số tin gần nhất',0,24),('recent_chars','Ngân sách lịch sử gần (ký tự)',0,16000),('temporal_limit','Số tin tối đa truy xuất theo ngày/giờ',1,100)]:
        row=ttk.Frame(config);row.pack(fill='x',pady=10)
        ttk.Label(row,text=label).pack(side='left');variables[key]=tk.StringVar(value=str(values[key]))
        ttk.Spinbox(row,from_=low,to=high,textvariable=variables[key],width=10).pack(side='right')
    ttk.Label(config,text='Thời gian được cập nhật ở mỗi câu hỏi. Câu hỏi về lịch sử có ngày/giờ sẽ lọc từ SQLite trước khi gửi cho AI. Nếu nhiều dữ liệu hơn ngân sách, AI được báo đó là trích đoạn, không phải toàn bộ lịch sử. Có thể xem đầy đủ bằng bộ lọc ở tab bên cạnh.',wraplength=750).pack(anchor='w',pady=14)
    feedback=tk.StringVar(value='Cài đặt được lưu cho lần mở sau.')
    def settings():
        data=ui.context_settings.snapshot();data.update({key:var.get() for key,var in variables.items()});return ui.context_settings.validate(data)
    def save():
        try:ui.context_settings.save(settings());feedback.set('Đã lưu; áp dụng từ câu hỏi tiếp theo.')
        except Exception as error:messagebox.showerror('Không lưu được',str(error),parent=win)
    ttk.Button(config,text='Lưu cài đặt',command=save).pack(anchor='e',pady=12)
    ttk.Label(config,textvariable=feedback,wraplength=730).pack(anchor='w')
    # A day range is inclusive in the UI, converted to half-open UTC SQL bounds.
    row=ttk.Frame(history);row.pack(fill='x')
    today=datetime.now(tz_for(values['timezone'])).strftime('%Y-%m-%d')
    first=tk.StringVar(value=today);last=tk.StringVar(value=today)
    for label,var in [('Từ ngày',first),('Đến hết ngày',last)]:
        ttk.Label(row,text=label).pack(side='left',padx=4);ttk.Entry(row,textvariable=var,width=12).pack(side='left')
    result=ttk.Treeview(history,columns=('date','role','text'),show='headings',height=12)
    for key,label,width in [('date','Thời gian',170),('role','Người nói',65),('text','Nội dung (chọn để xem đủ)',480)]:result.heading(key,text=label);result.column(key,width=width)
    result.pack(fill='both',expand=True,pady=10)
    details=tk.Text(history,height=4,wrap='word');details.pack(fill='x')
    preview_rows={};offset=[0]
    page_label=tk.StringVar();ttk.Label(history,textvariable=page_label).pack(anchor='w')
    def load(reset=True):
        memory=None
        try:
            if reset:offset[0]=0
            tz=tz_for(variables['timezone'].get())
            start=datetime.strptime(first.get(),'%Y-%m-%d').replace(tzinfo=tz)
            end=datetime.strptime(last.get(),'%Y-%m-%d').replace(tzinfo=tz)+timedelta(days=1)
            if start>=end:raise ValueError('Ngày bắt đầu phải trước ngày kết thúc')
            memory=Memory(ROOT/'data/conversation.sqlite3')
            total=memory.history_count(utc_sql(start),utc_sql(end))
            rows=memory.db.execute('SELECT id,role,created_at,content FROM history WHERE created_at>=? AND created_at<? ORDER BY created_at,id LIMIT 100 OFFSET ?', (utc_sql(start),utc_sql(end),offset[0])).fetchall()
            preview_rows.clear()
            for child in result.get_children():result.delete(child)
            for rowid,role,date,text in rows:
                result.insert('','end',iid=str(rowid),values=(local_stamp(date,tz),role,text[:180]));preview_rows[str(rowid)]=text
            page_label.set(f'{len(rows)} tin trên tổng {total}; vị trí {offset[0]+1 if rows else 0}. Ngày theo {variables["timezone"].get()}.')
        except Exception as error:messagebox.showerror('Không đọc được lịch sử',str(error),parent=win)
        finally:
            if memory:memory.db.close()
    def select(event):
        selected=result.selection()
        if selected:details.delete('1.0','end');details.insert('1.0',preview_rows.get(selected[0],''))
    result.bind('<<TreeviewSelect>>',select)
    ttk.Button(row,text='Xem (YYYY-MM-DD)',command=load).pack(side='right')
    pages=ttk.Frame(history);pages.pack(fill='x',pady=4)
    def move(delta):offset[0]=max(0,offset[0]+delta);load(False)
    ttk.Button(pages,text='Trang trước',command=lambda:move(-100)).pack(side='left')
    ttk.Button(pages,text='Trang sau',command=lambda:move(100)).pack(side='left',padx=8)
    ttk.Separator(history).pack(fill='x',pady=10)
    variables['delete_mode']=tk.StringVar(value=values['delete_mode']);variables['delete_unit']=tk.StringVar(value=values['delete_unit']);variables['delete_amount']=tk.StringVar(value=str(values['delete_amount']))
    modes=ttk.Frame(history);modes.pack(fill='x')
    for label,key in [('Trong N giờ/ngày gần nhất','recent'),('Cũ hơn N giờ/ngày','older'),('Xóa hết','all')]:ttk.Radiobutton(modes,text=label,variable=variables['delete_mode'],value=key).pack(side='left',padx=5)
    delete_row=ttk.Frame(history);delete_row.pack(fill='x',pady=10)
    ttk.Label(delete_row,text='N (mặc định 1):').pack(side='left')
    ttk.Spinbox(delete_row,from_=1,to=87600,width=8,textvariable=variables['delete_amount']).pack(side='left',padx=8)
    ttk.Radiobutton(delete_row,text='Giờ',variable=variables['delete_unit'],value='hours').pack(side='left');ttk.Radiobutton(delete_row,text='Ngày',variable=variables['delete_unit'],value='days').pack(side='left')
    def remove():
        try:
            value=settings();ui.context_settings.save(value)
            count=confirm_delete(ui,value,win)
            if count is not None:messagebox.showinfo('Kết quả',f'Đã xóa {count} tin nhắn.',parent=win);load()
        except Exception as error:messagebox.showerror('Không xóa được',str(error),parent=win)
    ttk.Button(delete_row,text='Xóa lịch sử…',command=remove).pack(side='right')
    ttk.Label(history,text='Luôn hỏi xác nhận với số tin và khoảng thời gian cụ thể. Giữ bộ nhớ dài hạn và các file backup cũ.',wraplength=750).pack(anchor='w')
