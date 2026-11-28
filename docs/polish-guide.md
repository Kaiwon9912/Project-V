# Giao diện mới, launcher và Avatar Studio

## Mở ứng dụng

Đóng phiên Linh đang chạy, rồi double-click **Launch.cmd**, hoặc:

```powershell
.\env\Scripts\python.exe launch.py
```

Launcher tạo cửa sổ trước khi import engine giọng nói. Màn mở đầu có hoạt ảnh, thanh tiến độ theo mốc thực và trạng thái của ZeroTTS, model Ollama, bộ nhớ và đầu ra âm thanh. Chỉ chuyển vào không gian trò chuyện khi các bước kiểm tra/nạp model hoàn tất và đầu ra âm thanh hợp lệ. Mốc % không phải phần trăm tải model hoặc dự báo thời gian; một bước lớn có thể đứng lâu.

Có thể mở cài đặt AI/giọng nói khi đang chờ. Nếu nạp lỗi, màn hình giữ thông báo, mở nhật ký và cho thử lại sau khi worker cũ kết thúc. Nút Hủy yêu cầu dừng ở điểm kiểm tra tiếp theo; không cưỡng ép ngắt ONNX/CTranslate2 khi đang gọi native. Đóng cửa sổ sẽ yêu cầu dừng engine. Không khởi chạy thêm worker trong cùng cửa sổ khi worker trước vẫn chạy.

Đây là launcher trong dự án, chưa đóng gói EXE. Venv, model và Ollama vẫn cần như trước. `main.py` và chế độ `--cli` tiếp tục dùng được. Log startup/fatal ở `data/logs/launcher.log`; không sao chép toàn bộ transcript vào log. Chi tiết kỹ thuật ở [startup-launcher.md](startup-launcher.md).

## Không gian desktop

- Sidebar gom Avatar, giọng nói, vai trò/model, ngữ cảnh/lịch sử và hành động nhân vật.
- Giao diện tối thống nhất với các hộp cài đặt, icon riêng, sóng âm thanh giọng AI và nhãn model/CPU/GPU đang dùng.
- **Tự cuộn** có thể tắt khi đọc đoạn cũ.
- **Sao chép / Xuất** dùng phần hội thoại đang hiển thị (không phải toàn bộ database). Xuất TXT UTF-8 qua hộp chọn vị trí; chưa chọn file thì không ghi gì.
- Các nút và bố cục được kiểm tra ở kích thước 1160×850 và 960×740.

| Phím | Tác dụng trên desktop |
|---|---|
| Esc | Dừng AI khi phiên đã sẵn sàng |
| Ctrl + , | Cài đặt AI |
| Ctrl + 3 | Avatar 3D |
| Ctrl + Shift + C | Sao chép hội thoại đang xem |
| F1 | Hướng dẫn phím tắt |

## Avatar Studio

Bấm **Avatar 3D**. Giao diện có panel chia nhóm nhân vật, chuyển động, giọng/khẩu hình và màn loading riêng cho model 3D.

- **Cài đặt** bật/tắt panel, vẫn giữ header và trạng thái.
- Nút **chỉ nhân vật** hoặc **H** ẩn header, menu, trạng thái và sàn. Mô hình và hoạt ảnh vẫn chạy. Di chuột hiện nút khôi phục trong chốc lát; **H** hoặc **Esc** khôi phục giao diện. Nút khôi phục cũng truy cập được bằng bàn phím.
- **F** bật/tắt fullscreen nếu trình duyệt cho phép.
- **1 / 2** hoặc nút **Toàn thân / Cận cảnh** chọn góc nhìn nhanh. **Đặt lại** trở về toàn thân.
- Nút camera lưu PNG của canvas 3D, không kèm panel/header. Trình duyệt xử lý tải xuống; chưa có trình sửa ảnh.
- Phím tắt H/F/1/2 không kích hoạt khi đang gõ trong ô nhập, textarea, select hoặc nội dung có thể chỉnh sửa.
- Thiết lập menu ẩn/hiện, chỉ nhân vật và góc nhìn lưu ở `data/avatar-view.json`, nạp lại qua server local cả khi địa chỉ cổng đổi. localStorage cũng giữ trạng thái dự phòng trong phiên.
- Giữ nguyên các chức năng model, VRMA nền/idle, động tác AI, biểu cảm, lip-sync và điều khiển dừng. Các hiệu ứng UI tôn trọng prefers-reduced-motion; không đồng nghĩa tự tắt animation VRMA của nhân vật.

Chế độ fullscreen và WebGPU phụ thuộc trình duyệt/driver. Đã kiểm tra trên Edge headless bằng WebGL fallback, chưa xác nhận mọi cấu hình WebGPU native.

## Kiểm chứng

- 48 unit tests Python đạt: lịch sử, playback, ánh xạ hành động, startup và vòng đời UI.
- `node test_idle_cycle.mjs`: chu kỳ idle/rest đạt.
- Edge: kiểm tra VRM/VRMA thật, lưu/nạp, âm thanh giả lập→miệng, hành động, Neutral, idle, panel/focus/khôi phục, góc nhìn, phím tắt không phá nhập liệu, ảnh PNG không rỗng và bố cục mobile.
- Preview desktop dùng trạng thái mẫu, không tải model. Đã xem ảnh thực tế và chỉnh lại các chỗ cắt bố cục. Chưa đo khởi động toàn bộ model trên GPU thật trong đợt polish này.

```powershell
.\env\Scripts\python.exe -m unittest test_desktop_loading test_startup test_context_time test_avatar_actions test_avatar test_chat_settings test_voice_settings test_audio_playback test_context test_voice test_recognition -q
node test_idle_cycle.mjs
.\env\Scripts\python.exe test_avatar_browser.py
.\env\Scripts\python.exe test_avatar_polish.py
```

Hai bài browser cần Playwright, Edge và Pillow cho kiểm tra PNG; app không cần các thư viện kiểm thử này để chạy. Các bài test không thu âm. Ảnh preview: `docs/linh-launcher-preview.png`, `docs/linh-desktop-preview.png`, `docs/avatar-studio-polished.png`, `docs/avatar-focus-preview.png`.
