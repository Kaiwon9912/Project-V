"""Live response table and evidence-based summary, with file loading off Tk."""
from datetime import datetime, timedelta, timezone
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk
import response_log


class ResponseLogPanel:
    def __init__(self,parent,ui):
        self.ui=ui;self.parent=parent;self.events=queue.Queue();self.busy=False;self.stamp=None;self.rows=[];self.force=True
        top=ttk.Frame(parent);top.pack(fill='x',padx=8,pady=8)
        self.period=tk.StringVar(value='Tất cả');self.count=tk.StringVar(value='10')
        ttk.Label(top,text='Phạm vi:').pack(side='left')
        for variable,values,width in [(self.period,['1 giờ','24 giờ','7 ngày','Tất cả'],10),(self.count,['10','20','50'],5)]:
            picker=ttk.Combobox(top,textvariable=variable,values=values,state='readonly',width=width);picker.pack(side='left',padx=4)
            picker.bind('<<ComboboxSelected>>',lambda event:self.reload())
        ttk.Label(top,text='lượt gần nhất so với các lượt cũ').pack(side='left')
        ttk.Button(top,text='Mở file log',command=self.open_file).pack(side='right')
        self.status=tk.StringVar(value='Đang đọc file log…');ttk.Label(parent,textvariable=self.status,wraplength=800).pack(fill='x',padx=8)
        # Summary is always below the history and remains visible on small windows.
        bottom=ttk.Frame(parent);bottom.pack(side='bottom',fill='x',padx=8,pady=8)
        ttk.Label(bottom,text='TỔNG QUAN THỜI GIAN & INPUT / OUTPUT',font=('Segoe UI',9,'bold')).pack(anchor='w')
        self.summary=tk.Text(bottom,height=6,wrap='word',state='disabled',font=('Segoe UI',9));self.summary.pack(fill='x')
        middle=ttk.Panedwindow(parent,orient='vertical');middle.pack(fill='both',expand=True,padx=8,pady=8)
        holder=ttk.Frame(middle);middle.add(holder,weight=2)
        self.table=ttk.Treeview(holder,columns=('time','total','token','audio','io','state'),show='headings',height=4,selectmode='browse')
        for key,label,width in [('time','Giờ',95),('total','Tổng (s)',75),('token','Token đầu (s)',90),('audio','Giọng đầu (s)',95),('io','In / Out ký tự',105),('state','Trạng thái',100)]:
            self.table.heading(key,text=label);self.table.column(key,width=width,minwidth=55)
        scroll=ttk.Scrollbar(holder,command=self.table.yview);scroll.pack(side='right',fill='y');self.table.configure(yscrollcommand=scroll.set);self.table.pack(fill='both',expand=True)
        self.table.bind('<<TreeviewSelect>>',self.select)
        self.detail=tk.Text(middle,height=4,wrap='word',state='disabled',font=('Segoe UI',9));middle.add(self.detail,weight=1)
        self.poll()
        self.last_reload=time.monotonic()

    def write(self,widget,text):
        widget.configure(state='normal');widget.delete('1.0','end');widget.insert('1.0',text);widget.configure(state='disabled')

    def reload(self):self.force=True

    def open_file(self):
        path=response_log.LOG_PATH
        if path.exists():os.startfile(str(path))
        else:self.status.set('Chưa có log. File được tạo khi có lượt phản hồi đầu tiên.')

    def poll(self):
        if self.ui.closed or not self.parent.winfo_exists():return
        try:
            kind,result=self.events.get_nowait();self.busy=False
            if kind=='error':self.status.set('Không đọc được log: '+str(result))
            else:self.render(*result)
        except queue.Empty:pass
        try:stamp=response_log.LOG_PATH.stat().st_mtime_ns
        except OSError:stamp=0
        if not self.busy and (self.force or stamp!=self.stamp or time.monotonic()-getattr(self,'last_reload',0)>60):
            self.busy=True;self.force=False;self.stamp=stamp
            self.last_reload=time.monotonic()
            period=self.period.get();n=int(self.count.get())
            hours={'1 giờ':1,'24 giờ':24,'7 ngày':168}.get(period)
            since=(datetime.now(timezone.utc)-timedelta(hours=hours)).isoformat() if hours else None
            def work():
                try:
                    rows,invalid,total=response_log.read(since=since)
                    self.events.put(('ok',(rows,invalid,total,response_log.overview(rows,n))))
                except Exception as error:self.events.put(('error',str(error)))
            threading.Thread(target=work,daemon=True).start()
        self.ui.root.after(1000,self.poll)

    def render(self,rows,invalid,total,summary):
        selected=self.table.selection();key=selected[0] if selected else None
        self.rows=rows;self.by_id={r['id']:r for r in rows}
        for child in self.table.get_children():self.table.delete(child)
        def seconds(value):return f'{value/1000:.2f}' if isinstance(value,(int,float)) else '—'
        for row in rows[-300:]:
            try:stamp=datetime.fromisoformat(row['started_at']).astimezone().strftime('%d/%m %H:%M:%S')
            except (KeyError,ValueError):stamp='—'
            self.table.insert('','end',iid=row['id'],values=(stamp,seconds(row.get('total_ms')),seconds(row.get('first_token_ms')),seconds(row.get('first_audio_ms')),f'{row.get("input_chars",0)} / {row.get("output_chars",0)}',row.get('status','')))
        if rows:
            latest=rows[-1]
            summary+=f'\nLượt cuối: input {latest.get("input_chars",0)} / output {latest.get("output_chars",0)} ký tự; {latest.get("status")}; mã bản {latest.get("revision")}. '
            chosen=key if key and self.table.exists(key) else rows[-1]['id']
            self.table.selection_set(chosen);self.table.see(chosen);self.select()
        self.write(self.summary,summary)
        self.status.set(f'{total} lượt trong phạm vi • thống kê tối đa 5.000 lượt mới nhất, bảng hiện 300 • {invalid} dòng lỗi/khác phiên bản bỏ qua')

    def select(self,event=None):
        selected=self.table.selection()
        if not selected:return
        row=self.by_id.get(selected[0])
        if not row:return
        self.write(self.detail,f'{row.get("started_at")} • {row.get("model","lệnh local")} • {row.get("kind")} • bản {row.get("revision")}\nINPUT:\n{row.get("input","")}\n\nOUTPUT SINH RA (có thể gồm thẻ hành động):\n{row.get("output_generated","")}\n\nPHẦN ĐÃ ĐỌC XONG:\n{row.get("output_spoken","")}\n\nPrompt: {row.get("prompt_tokens")} token; output: {row.get("output_tokens")} token; xử lý prompt: {row.get("prompt_eval_ms")} ms; sinh token: {row.get("eval_ms")} ms; nạp model: {row.get("load_ms")} ms; tổng hợp + phát giọng: {row.get("speech_wall_ms")} ms.\n{row.get("error","")}')
