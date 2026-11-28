# Launcher và quá trình mở ứng dụng

Mở `Launch.cmd` bằng double-click, hoặc chạy:

```powershell
.\env\Scripts\python.exe launch.py
```

Launcher ưu tiên `env\Scripts\pythonw.exe` để không để cửa sổ terminal trước mặt. Nếu môi trường không có pythonw, dùng python.exe. Không cần đóng gói thành EXE; vẫn cần thư mục dự án, venv và các model như trước. `main.py` và `main.py --cli` vẫn hoạt động.

`launch.py` tạo giao diện trước, rồi mới import engine trong worker. Các bước engine báo theo mốc thực tế: đọc cài đặt → nạp/warm-up ZeroTTS → kết nối Ollama → nhập GGUF nếu đã chọn và cần nhập → nạp model trò chuyện → lịch sử → kiểm tra đầu ra âm thanh. Tiến độ phần trăm là mốc hoàn thành, không phải dự báo thời gian còn lại; một bước nạp model có thể đứng ở cùng mốc khá lâu.

Chỉ phát sự kiện `ready` khi model đã nạp, đầu ra hỗ trợ định dạng ZeroTTS mà không mở thiết bị thu âm. Ollama được preload bằng yêu cầu generate với prompt rỗng, không tạo một lượt hội thoại trong lịch sử. Tham khảo chính thức: https://github.com/ollama/ollama/blob/main/docs/faq.mdx . Model Ollama được giữ 15 phút, không có cam kết nó luôn ở VRAM nếu server chịu áp lực bộ nhớ.

Nếu đóng/hủy trong khi thư viện native đang nạp hoặc Ollama đang trả lời warm-up, engine kiểm tra lệnh hủy ngay sau khi thao tác đó trả về. Không cưỡng ép ngắt ONNX giữa chừng. Khi app còn mở, UI phải chờ worker cũ kết thúc mới cho thử lại để tránh hai bộ model đồng thời. Lỗi trước lúc sẵn sàng chứa tên bước cụ thể; model, database và client đã tạo được dọn trong finally.

Log chỉ chẩn đoán startup/fatal ở `data/logs/launcher.log`, quay vòng 1 MB, giữ hai bản cũ. Launcher không sao chép stdout hội thoại vào log; lịch sử vẫn lưu ở SQLite như cũ. Lỗi native ghi trực tiếp ra OS stderr có thể không có trong log khi chạy pythonw; thông báo exception Python sẽ được lưu. Không tự cài Ollama hoặc tải model thay cho việc chọn model.

Kiểm thử `test_startup.py` không tải model: xác nhận chỉ kiểm tra đầu ra, không mở InputStream, tin nhắn gõ đến được bộ phản hồi, preload model gọi đúng, hủy/lỗi không báo ready và dọn client. Chưa đo startup thực tế với cấu hình GPU của người dùng trong lần polish này.
