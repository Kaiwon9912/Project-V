"""Explicit create/edit modes for persistent avatar action mappings."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


def open_action_settings(ui):
    previous=getattr(ui,'action_window',None)
    if previous is not None and previous.winfo_exists():previous.lift();return
    ui.action_editor=ActionEditor(ui)


class ActionEditor:
    def __init__(self,ui):
        self.ui=ui;self.settings=ui.action_settings
        self.win=ui.action_window=tk.Toplevel(ui.root)
        self.win.title('Hành động AI → VRMA');self.win.geometry('900x760');self.win.minsize(800,650)
        self.current=None;self.loading=False;self.baseline=('', '', True)
        self.name=tk.StringVar();self.source=tk.StringVar();self.enabled=tk.BooleanVar(value=True)
        self.mode=tk.StringVar();self.feedback=tk.StringVar();self.count=tk.StringVar()
        body=ttk.Frame(self.win,padding=18);body.pack(fill='both',expand=True)
        header=ttk.Frame(body);header.pack(fill='x')
        ttk.Label(header,text='Hành động AI → VRMA',font=('Segoe UI',15,'bold')).pack(side='left')
        ttk.Label(body,text='Chọn hành động trong danh sách để sửa. Bấm Thêm mới để tạo hành động riêng.',wraplength=840).pack(anchor='w',pady=10)
        toolbar=ttk.Frame(body);toolbar.pack(fill='x',pady=(0,8))
        ttk.Button(toolbar,text='+ Thêm mới',command=self.new).pack(side='left')
        ttk.Label(toolbar,textvariable=self.count).pack(side='right')
        # Reserve the form and buttons before allocating the flexible list area.
        form=ttk.Frame(body);form.pack(side='bottom',fill='x',pady=(14,0))
        holder=ttk.Frame(body);holder.pack(fill='both',expand=True)
        self.table=ttk.Treeview(holder,columns=('name','enabled'),show='headings',height=5,selectmode='browse')
        for key,title,width in [('name','Tên hành động dùng trong phản hồi AI',600),('enabled','AI được sử dụng',130)]:
            self.table.heading(key,text=title);self.table.column(key,width=width)
        scroll=ttk.Scrollbar(holder,command=self.table.yview);scroll.pack(side='right',fill='y')
        self.table.configure(yscrollcommand=scroll.set);self.table.pack(fill='both',expand=True)
        self.table.bind('<<TreeviewSelect>>',self.select)
        ttk.Label(form,textvariable=self.mode,font=('Segoe UI',12,'bold')).pack(anchor='w',pady=(0,8))
        ttk.Label(form,text='Tên hành động (không cần dấu ngoặc):').pack(anchor='w')
        self.name_entry=ttk.Entry(form,textvariable=self.name);self.name_entry.pack(fill='x',pady=(4,10))
        ttk.Label(form,text='File VRMA đang dùng / file thay thế:').pack(anchor='w')
        row=ttk.Frame(form);row.pack(fill='x',pady=4)
        self.source_entry=ttk.Entry(row,textvariable=self.source);self.source_entry.pack(side='left',fill='x',expand=True)
        ttk.Button(row,text='Chọn / thay VRMA…',command=self.choose).pack(side='right',padx=(6,0))
        ttk.Label(form,text='Hiển thị đường dẫn bản VRMA đã lưu trong app. Chọn file khác để thay clip; đổi tên không tạo lại bản sao. FBX Mixamo: chuyển trong Avatar Studio (mục Hành động) rồi chọn ở thư mục data/converted-motions.',wraplength=840).pack(anchor='w',pady=4)
        ttk.Checkbutton(form,text='Cho phép AI sử dụng hành động này',variable=self.enabled).pack(anchor='w',pady=8)
        ttk.Label(form,textvariable=self.feedback,wraplength=840).pack(anchor='w',pady=8)
        buttons=ttk.Frame(form);buttons.pack(fill='x',pady=(4,0))
        self.save_button=ttk.Button(buttons,text='Thêm hành động',command=self.save,style='Accent.TButton');self.save_button.pack(side='left')
        self.revert_button=ttk.Button(buttons,text='Hoàn tác sửa',command=self.revert);self.revert_button.pack(side='left',padx=6)
        self.preview_button=ttk.Button(buttons,text='Chạy thử đã lưu',command=self.preview);self.preview_button.pack(side='left')
        self.delete_button=ttk.Button(buttons,text='Xóa hành động…',command=self.remove);self.delete_button.pack(side='right')
        for var in (self.name,self.source,self.enabled):var.trace_add('write',self.changed)
        self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.refresh();self.load(None)

    def values(self):return (self.name.get(),self.source.get(),self.enabled.get())
    @property
    def dirty(self):return self.values()!=self.baseline

    def changed(self,*args):
        if self.loading:return
        editing=self.current is not None
        self.mode.set(('ĐANG SỬA HÀNH ĐỘNG' if editing else 'THÊM HÀNH ĐỘNG MỚI')+(' • Chưa lưu' if self.dirty else ''))
        self.save_button.configure(text='Lưu thay đổi' if editing else 'Thêm hành động',state='normal' if self.dirty and self.name.get().strip() and (editing or self.source.get().strip()) else 'disabled')
        self.revert_button.configure(state='normal' if editing and self.dirty else 'disabled')
        self.delete_button.configure(state='normal' if editing else 'disabled')
        self.preview_button.configure(state='normal' if editing and not self.dirty and self.enabled.get() else 'disabled')

    def refresh(self,selected=None):
        self.loading=True
        for child in self.table.get_children():self.table.delete(child)
        rows=self.settings.snapshot()
        for row in rows:self.table.insert('','end',iid=row['id'],values=(row['name'],'Có' if row['enabled'] else 'Không'))
        if selected and self.table.exists(selected):self.table.selection_set(selected);self.table.see(selected)
        self.count.set(f'{len(rows)}/32 hành động')
        self.loading=False

    def load(self,row):
        self.loading=True;self.current=row['id'] if row else None
        self.name.set(row['name'] if row else '')
        path=(self.settings.root/row['file']).resolve() if row else None
        if path and not path.is_relative_to(self.settings.root.resolve()):path=None
        self.source.set(str(path) if path else '');self.enabled.set(row['enabled'] if row else True)
        self.baseline=self.values();self.loading=False
        self.feedback.set(('Đang sửa: '+row['name']+'. Thay đổi chỉ áp dụng khi bấm Lưu thay đổi.') if row else 'Nhập tên và chọn VRMA, sau đó bấm Thêm hành động.')
        if path and not path.is_file():self.feedback.set('Không tìm thấy file đã lưu. Hãy chọn VRMA thay thế.')
        self.changed()

    def confirm_pending(self):
        if not self.dirty:return True
        answer=messagebox.askyesnocancel('Thay đổi chưa lưu','Lưu thay đổi hiện tại trước khi chuyển?\nCó: lưu. Không: bỏ thay đổi. Hủy: tiếp tục chỉnh sửa.',parent=self.win)
        if answer is None:return False
        return self.save() if answer else True

    def select(self,event=None):
        selected=self.table.selection()
        if self.loading or not selected or selected[0]==self.current:return
        key=selected[0]
        if not self.confirm_pending():
            if self.current:self.table.selection_set(self.current)
            else:self.table.selection_remove(self.table.selection())
            return
        row=next((r for r in self.settings.snapshot() if r['id']==key),None)
        if row:
            self.load(row);self.table.selection_set(key)

    def choose(self):
        current=Path(self.source.get()) if self.source.get() else None
        # Clips converted from Mixamo FBX in the Avatar studio land in data/converted-motions.
        converted=Path(__file__).resolve().parent/'data/converted-motions'
        folder=current.parent if current and current.parent.is_dir() else converted if converted.is_dir() else None
        path=filedialog.askopenfilename(parent=self.win,filetypes=[('VRM Animation','*.vrma')],initialdir=str(folder) if folder else None)
        if path:
            self.source.set(path)
            if self.current is None and not self.name.get().strip():
                self.name.set(' '.join(Path(path).stem.translate(str.maketrans('(),','   ')).split())[:60])

    def save(self):
        try:
            item=self.settings.put(self.name.get(),self.source.get().strip(),'neutral',self.enabled.get(),self.current)
            self.load(item);self.refresh(item['id'])
            self.feedback.set('Đã lưu “'+item['name']+'”. Áp dụng từ phản hồi AI tiếp theo.')
            return True
        except Exception as error:messagebox.showerror('Không lưu được',str(error),parent=self.win);return False

    def new(self):
        if not self.confirm_pending():return
        self.table.selection_remove(self.table.selection());self.load(None);self.name_entry.focus_set()

    def revert(self):
        row=next((r for r in self.settings.snapshot() if r['id']==self.current),None)
        self.load(row)

    def remove(self):
        row=next((r for r in self.settings.snapshot() if r['id']==self.current),None)
        if not row:return
        if not messagebox.askyesno('Xóa hành động?',f'Xóa ánh xạ “{row["name"]}”?\nFile VRMA vẫn được giữ. Các thay đổi chưa lưu của dòng này sẽ bị bỏ.',parent=self.win,default='no'):return
        self.settings.delete(self.current);self.load(None);self.refresh()
        self.feedback.set('Đã xóa hành động. Có thể thêm hành động mới.')

    def preview(self):
        if self.dirty:self.feedback.set('Hãy lưu thay đổi trước khi chạy thử.');return
        row=next((r for r in self.settings.snapshot() if r['id']==self.current),None)
        if not row:return
        if not row['enabled']:self.feedback.set('Hành động đang tắt.');return
        if not getattr(self.ui,'avatar_server',None):self.feedback.set('Mở Avatar 3D trước khi chạy thử.');return
        self.ui.avatar_server.dispatch(dict(row,emotion='neutral'))
        self.feedback.set('Đang chạy thử: '+row['name'])

    def close(self):
        if self.confirm_pending():self.win.destroy()
