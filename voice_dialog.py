"""Native TTS settings dialog."""
from concurrent.futures import Future
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk, filedialog, messagebox
from voice_engine import PARAMS, DEFAULTS
from eleven_voice import VOICE_OPTIONS, catalog, open_key, seal_key


def eleven_panel(tab, values, variables, feedback, preview):
    tab.columnconfigure(1, weight=1)
    try:
        saved_key = open_key(values['eleven_key'])
    except (ValueError, OSError):
        saved_key = ''
        feedback.set('Không mở được API key đã lưu. Hãy nhập lại key ElevenLabs.')

    def field(row, key, label, **kwargs):
        name = 'eleven_' + key
        variable = variables[name] = tk.StringVar(value=saved_key if key == 'key' else str(values[name]))
        ttk.Label(tab, text=label).grid(row=row, column=0, sticky='w', pady=4)
        widget = ttk.Entry(tab, textvariable=variable, **kwargs)
        widget.grid(row=row, column=1, sticky='ew', padx=(12, 0))
        return widget

    field(0, 'key', 'API key', show='•')
    for row, key, title in [(1, 'voice_id', 'Voice ID'), (2, 'model_id', 'Model ID')]:
        field(row, key, title)
    choices = {}
    for row, key, label in [(1, 'voice_id', 'Chọn giọng đã tải'), (2, 'model_id', 'Chọn model đã tải')]:
        picker = ttk.Combobox(tab, state='readonly', width=22)
        picker.grid(row=row, column=2, padx=(8, 0), sticky='ew')
        picker.set(label)
        picker.bind('<<ComboboxSelected>>', lambda event, key=key:
                    variables['eleven_' + key].set(choices[key][event.widget.current()]))
        choices[key] = []
        choices[key + '_picker'] = picker

    def load_catalog():
        key = variables['eleven_key'].get().strip()
        result = Future()
        load.state(['disabled'])
        feedback.set('Đang tải giọng và model từ ElevenLabs…')

        def fetch():
            try:
                result.set_result(catalog(key))
            except Exception as error:
                result.set_exception(error)

        def finish():
            if not result.done():
                tab.after(100, finish)
                return
            load.state(['!disabled'])
            try:
                voices, models = result.result()
                for key, items in [('voice_id', voices), ('model_id', models)]:
                    choices[key] = [item[key] for item in items]
                    picker = choices[key + '_picker']
                    picker.configure(values=[f"{item.get('name') or item[key]} · {item[key]}" for item in items])
                    if variables['eleven_' + key].get() in choices[key]:
                        picker.current(choices[key].index(variables['eleven_' + key].get()))
                feedback.set(f'Đã tải {len(voices)} giọng và {len(models)} model TTS.')
            except Exception as error:
                feedback.set('Chưa tải được danh sách. ' + str(error))

        threading.Thread(target=fetch, daemon=True).start()
        tab.after(100, finish)

    load = ttk.Button(tab, text='Tải giọng và model từ tài khoản', command=load_catalog)
    load.grid(row=3, column=1, columnspan=2, sticky='w', padx=(12, 0), pady=6)
    field(4, 'language', 'Mã ngôn ngữ (trống = tự động)')
    field(5, 'seed', 'Seed (trống = ngẫu nhiên)')
    variables['eleven_normalization'] = tk.StringVar(value=values['eleven_normalization'])
    ttk.Label(tab, text='Chuẩn hóa văn bản').grid(row=6, column=0, sticky='w')
    ttk.Combobox(tab, textvariable=variables['eleven_normalization'], values=('auto', 'on', 'off'),
                 state='readonly').grid(row=6, column=1, sticky='ew', padx=(12, 0))
    for row, (name, (_, low, high, label)) in enumerate(VOICE_OPTIONS.items(), 7):
        key = 'eleven_' + name
        variables[key] = tk.StringVar(value=str(values[key]))
        ttk.Label(tab, text=label).grid(row=row, column=0, sticky='w', pady=4)
        ttk.Spinbox(tab, textvariable=variables[key], from_=low, to=high,
                    increment=.05).grid(row=row, column=1, sticky='ew', padx=(12, 0))
    for row, name, label in [(12, 'eleven_override', 'Dùng thông số bên trên thay cho cấu hình giọng trên ElevenLabs'),
                             (13, 'eleven_speaker_boost', 'Tăng độ giống người nói (Speaker Boost)')]:
        variables[name] = tk.BooleanVar(value=values[name])
        ttk.Checkbutton(tab, text=label, variable=variables[name]).grid(row=row, columnspan=3, sticky='w', pady=4)
    ttk.Label(tab, text='Tùy chọn phụ thuộc model. Eleven v3 dùng các mức độ ổn định 0, 0.5 và 1.\n'
              'Văn bản được gửi đến ElevenLabs khi đọc và có thể dùng hạn mức API.',
              wraplength=650, justify='left').grid(row=14, columnspan=3, sticky='w', pady=8)
    ttk.Label(tab, text='Câu nghe thử').grid(row=15, column=0, sticky='w')
    sample = tk.StringVar(value='Xin chào, mừng bạn đến với livestream!')
    ttk.Entry(tab, textvariable=sample).grid(row=15, column=1, columnspan=2, sticky='ew', padx=(12, 0))
    ttk.Button(tab, text='Lưu & nghe thử ElevenLabs', command=lambda: preview(sample.get())).grid(
        row=16, columnspan=3, sticky='w', pady=8)


def open_voice_settings(ui):
    if getattr(ui, 'voice_window', None) is not None and ui.voice_window.winfo_exists():
        ui.voice_window.lift()
        return
    win = ui.voice_window = tk.Toplevel(ui.root)
    win.title('Giọng AI • Cài đặt TTS')
    win.geometry('760x750')
    win.minsize(700, 650)
    values = ui.voice_settings.snapshot()
    variables = {'provider': tk.StringVar(value=values['provider'])}
    header = ttk.Frame(win, padding=(14, 12, 14, 0))
    header.pack(fill='x')
    ttk.Label(header, text='Bộ đọc TTS').pack(side='left', padx=(0, 12))
    ttk.Combobox(header, textvariable=variables['provider'], values=('zerotts', 'elevenlabs'),
                 state='readonly', width=16).pack(side='left')
    ttk.Label(header, text='Đổi bộ đọc có hiệu lực sau khi mở lại ứng dụng.').pack(side='left', padx=12)
    notebook = ttk.Notebook(win)
    notebook.pack(fill='both', expand=True, padx=14, pady=14)
    basic, advanced = ttk.Frame(notebook, padding=16), ttk.Frame(notebook, padding=16)
    notebook.add(basic, text='Giọng & nghe thử')
    notebook.add(advanced, text='Tùy chỉnh nâng cao')
    hardware = ttk.Frame(notebook, padding=20)
    cloning = ttk.Frame(notebook, padding=20)
    notebook.add(hardware, text='CPU / GPU')
    notebook.add(cloning, text='Clone giọng • Hướng dẫn')
    eleven = ttk.Frame(notebook, padding=16)
    notebook.add(eleven, text='ElevenLabs')
    if values['provider'] == 'elevenlabs':
        notebook.select(eleven)
    ttk.Label(hardware, text='Thiết bị tổng hợp giọng AI', font=('Segoe UI',16,'bold')).pack(anchor='w', pady=12)
    variables['device'] = tk.StringVar(value=values['device'])
    ttk.Radiobutton(hardware, text='CPU • mặc định, không dùng VRAM', variable=variables['device'], value='cpu').pack(anchor='w',pady=8)
    ttk.Radiobutton(hardware, text='GPU NVIDIA • CUDA', variable=variables['device'], value='cuda').pack(anchor='w',pady=8)
    ui.voice_device_label = ttk.Label(hardware, text='Đang chạy: '+ui.voice_active_device)
    ui.voice_device_label.pack(anchor='w',pady=12)
    ttk.Label(hardware, text='Bấm Lưu rồi đóng và mở lại ứng dụng để đổi CPU/GPU.\nNếu CUDA không hoạt động, ứng dụng báo và dùng CPU.\nGPU chia sẻ VRAM với Ollama; tốc độ cần đo trên máy thực tế.\nLựa chọn này chỉ đổi ZeroTTS, không đổi Ollama.', wraplength=650).pack(anchor='w',pady=12)
    ttk.Label(cloning, text='Dùng giọng cá nhân với ZeroTTS',font=('Segoe UI',16,'bold')).pack(anchor='w',pady=12)
    ttk.Label(cloning, text='Bản mã nguồn mở chưa có encoder clone từ bản thu.\nỨng dụng nhập voice pack đã tạo, không tự clone WAV/MP3.',wraplength=650).pack(anchor='w',pady=10)
    guide = ('1. Mở nền tảng ZeroWeight bằng nút bên dưới.\n\n'
             '2. Tạo giọng từ bản thu theo hướng dẫn trên nền tảng. Bước này diễn ra trên dịch vụ bên ngoài.\n\n'
             '3. Vào thư viện giọng của nền tảng, tải gói ZIP của giọng vừa tạo.\n\n'
             '4. Bấm Nhập ZIP bên dưới, chọn gói vừa tải. Không cần giải nén.\n\n'
             '5. Chờ thông báo nhập thành công; chọn giọng ở tab Giọng & nghe thử, bấm Lưu & nghe thử.\n\n'
             'Giọng và cấu hình được giữ cho lần mở sau. Không cần nhập lại ZIP mỗi lần.')
    ttk.Label(cloning,text=guide,wraplength=650,justify='left').pack(anchor='w',pady=12)
    ttk.Button(cloning,text='Mở nền tảng tạo giọng',command=lambda:webbrowser.open('https://platform.zeroweight.ai/audio')).pack(anchor='w',pady=6)
    ttk.Button(cloning,text='Đọc tài liệu chính thức',command=lambda:webbrowser.open('https://github.com/zeroweight-ai/ZeroTTS/blob/main/docs/VOICES.md')).pack(anchor='w',pady=6)
    ttk.Label(basic, text='Giọng nói ZeroTTS', font=('Segoe UI',16,'bold')).pack(anchor='w', pady=(0,12))
    ttk.Label(basic, text='Chọn voice pack. Để trống = giọng ngẫu nhiên của model.').pack(anchor='w')
    variables['voice'] = tk.StringVar(value=values['voice'])
    picker = ttk.Combobox(basic, textvariable=variables['voice'], values=['']+ui.voice_names)
    picker.pack(fill='x', pady=8)
    ui.voice_picker = picker
    ttk.Label(basic, text='Danh sách giọng xuất hiện sau khi model nạp xong.').pack(anchor='w')
    def import_voice(folder=False):
        path = filedialog.askdirectory(parent=win) if folder else filedialog.askopenfilename(
            parent=win, filetypes=[('ZeroTTS voice pack', '*.zip')])
        if path:
            ui.voice_commands.put(('import', path))
            ui.status.set('Đã xếp hàng nhập voice pack…')
    row = ttk.Frame(basic)
    row.pack(fill='x', pady=12)
    ttk.Button(row, text='Nhập ZIP giọng', command=import_voice).pack(side='left')
    ttk.Button(row, text='Nhập thư mục pack', command=lambda:import_voice(True)).pack(side='left', padx=8)
    ttk.Button(cloning,text='Nhập ZIP giọng đã tạo',command=import_voice).pack(anchor='w',pady=6)
    ttk.Label(basic, text='Repo chưa có encoder tạo giọng từ file thu âm.\nChỉ nhập voice pack đã có; không tự tải giọng cá nhân lên mạng.', wraplength=650).pack(anchor='w', pady=8)
    for key, label in [('normalize_text','Chuẩn hóa số, ngày và giờ sang tiếng Việt'),
                       ('segment_text','Chia văn bản dài thành đoạn'), ('streaming','Phát streaming (âm đầu sớm hơn)')]:
        variables[key] = tk.BooleanVar(value=values[key])
        ttk.Checkbutton(basic, text=label, variable=variables[key]).pack(anchor='w', pady=5)
    ttk.Label(basic, text='Seed (để trống để ngẫu nhiên):').pack(anchor='w', pady=(10,2))
    variables['seed'] = tk.StringVar(value=str(values['seed']))
    ttk.Entry(basic, textvariable=variables['seed']).pack(fill='x')
    ttk.Label(basic, text='Câu nghe thử:').pack(anchor='w', pady=(16,4))
    sample = tk.StringVar(value='Xin chào, mình là trợ lý của bạn. Hôm nay bạn cần giúp gì?')
    ttk.Entry(basic, textvariable=sample).pack(fill='x')
    feedback = tk.StringVar(value='Cài đặt được áp dụng từ đoạn đọc tiếp theo, lưu qua các lần mở app.')
    def save(test_eleven=False):
        try:
            data = ui.voice_settings.snapshot()
            data.update({k:v.get() for k,v in variables.items()})
            data['eleven_key'] = seal_key(data['eleven_key'].strip())
            if test_eleven and not all(data['eleven_' + field] for field in ('key', 'voice_id', 'model_id')):
                raise ValueError('ElevenLabs cần API key, Voice ID và Model ID.')
            if data['voice'] and ui.voice_names and data['voice'] not in ui.voice_names:
                raise ValueError('Hãy chọn giọng có trong danh sách hoặc nhập pack trước.')
            ui.voice_settings.save(data)
            feedback.set('Đã lưu. Đổi bộ đọc hoặc CPU/GPU cần mở lại ứng dụng.')
            return True
        except Exception as error:
            messagebox.showerror('Cài đặt chưa hợp lệ', str(error), parent=win)
            return False
    def preview():
        if save() and sample.get().strip():
            ui.voice_commands.put(('preview', sample.get().strip()))
            feedback.set('Đã xếp hàng nghe thử. Bấm Dừng AI để ngắt.')
    def preview_eleven(text):
        if text.strip() and save(test_eleven=True):
            ui.voice_commands.put(('preview_elevenlabs', text.strip()))
            feedback.set('Đã xếp hàng nghe thử ElevenLabs. Bấm Dừng AI để ngắt.')
    eleven_panel(eleven, values, variables, feedback, preview_eleven)
    ttk.Button(basic, text='Lưu & nghe thử', command=preview).pack(anchor='w', pady=12)
    ttk.Label(advanced, text='Thông số API ZeroTTS • giữ mặc định nếu chưa cần đổi', wraplength=650).grid(row=0,column=0,columnspan=3,pady=(0,10),sticky='w')
    for index, (key, (default, low, high, integer, help_text)) in enumerate(PARAMS.items(),1):
        variables[key] = tk.StringVar(value=str(values[key]))
        ttk.Label(advanced, text=key).grid(row=index,column=0,sticky='w',pady=5)
        ttk.Spinbox(advanced, from_=low, to=high, increment=1 if integer else .05,
                    textvariable=variables[key], width=9).grid(row=index,column=1,padx=10)
        ttk.Label(advanced, text=help_text, wraplength=350).grid(row=index,column=2,sticky='w')
    ttk.Label(advanced, text='CFG > 1 tăng chi phí. Frame giới hạn có thể cắt câu nếu đặt quá thấp.\nCác khoảng nhập là giới hạn của ứng dụng; không phải cam kết chất lượng của repo.', wraplength=650).grid(row=15,column=0,columnspan=3,sticky='w',pady=14)
    ttk.Label(win, textvariable=feedback, wraplength=700).pack(fill='x',padx=18)
    buttons = ttk.Frame(win, padding=12)
    buttons.pack(fill='x')
    def reset():
        for key, variable in variables.items():
            if key != 'eleven_key':
                variable.set(DEFAULTS[key])
        feedback.set('Đã khôi phục giá trị mặc định trên biểu mẫu; bấm Lưu để áp dụng.')
    ttk.Button(buttons,text='Khôi phục mặc định',command=reset).pack(side='left')
    ttk.Button(buttons,text='Lưu cài đặt',command=save).pack(side='right')
    ttk.Button(buttons,text='Đóng',command=win.destroy).pack(side='right',padx=8)
