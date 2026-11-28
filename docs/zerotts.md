# ZeroTTS trong trợ lý

Nguồn: https://github.com/zeroweight-ai/ZeroTTS — sử dụng gói PyPI zerotts 0.1.5; API thực tế kiểm tra trong gói đã cài. Model được tải vào models/zerotts và mặc định chạy CPU, có thể chọn CUDA trong cài đặt. Không tự tải lên âm thanh cá nhân.

Mở **Cài đặt giọng** ở góc phải ứng dụng. Có 8 giọng theo model đã tải: baotrang, giahuy, hamy, huuduc, kimoanh, maichi, quangminh, tiendat. Giọng mặc định maichi; để trống để dùng giọng không điều kiện (không ổn định giữa các lần sinh).

Tab cơ bản: chọn giọng, nhập ZIP/thư mục voice pack, seed, chuẩn hóa số/ngày/giờ tiếng Việt, chia đoạn văn bản, streaming và câu nghe thử. Tab nâng cao có toàn bộ tham số sinh âm thanh của synthesize_stream: cfg_scale, text_temperature, text_topk, audio_temperature, audio_topk, audio_topp, audio_repetition_penalty, min_frames, max_frames, eoa_extra_frames, first_chunk_frames, max_chunk_frames. max_chunk_sec điều khiển bộ chia đoạn của repo. Các khoảng nhập là giới hạn ứng dụng, không phải giới hạn được repo cam kết.

**Lưu cài đặt** áp dụng từ đoạn đọc tiếp theo, ghi tại data/voice-settings.json. **Lưu & nghe thử** xếp câu thử vào luồng xử lý hiện tại; chờ phản hồi đang chạy kết thúc. Có thể ngắt bằng giọng hoặc nút Dừng AI. Nhập giọng cũng được xếp hàng, không chạy trên luồng giao diện. ZIP được thư viện ZeroTTS cài vào thư mục user voices của nó; thư mục pack dùng tại chỗ, không di chuyển hoặc xóa sau khi nhập. Settings lưu đường dẫn để nạp lại. Lỗi pack được báo trong hội thoại.

Bản repo này không có voice encoder để nhân bản trực tiếp từ WAV/MP3. Chỉ nhập giọng đã có dưới dạng pack hợp lệ. Không thêm nút pitch, tốc độ, cảm xúc vì API này không có các tham số tương ứng; temperature và CFG không phải điều khiển cảm xúc/tốc độ.

Seed đặt trạng thái NumPy theo cơ chế CLI repo, giúp lặp lại sampling nhưng không hứa âm thanh giống hệt trên mọi nền tảng. CFG > 1 tăng chi phí. Không streaming phải chờ tạo xong mỗi đoạn trước khi phát; khi đó ngắt trong lúc tạo có thể chậm hơn. max_frames quá thấp có thể cắt câu.

Kiểm thử: 17 unit tests đạt; GUI settings mở và cập nhật danh sách giọng thành công; model thật đã tạo 5 chunk, tổng 2,32 giây ở 48 kHz cho một câu tiếng Việt. Không tự mở mic hoặc phát loa trong kiểm thử này. Piper và model cũ được giữ trên đĩa, ứng dụng hiện dùng ZeroTTS.

Cài lại thư viện nếu cần:

```powershell
.\env\Scripts\python.exe -m pip install -r requirements-voice.txt
```

## CPU / GPU và ghi nhớ cấu hình

Trong **Cài đặt giọng → CPU / GPU**, chọn CPU hoặc GPU NVIDIA (CUDA), bấm **Lưu cài đặt**, rồi đóng và mở lại app. Lựa chọn chỉ đổi ZeroTTS. Whisper/Ollama giữ cấu hình riêng. Tab này hiển thị thiết bị đang chạy thật, khác với lựa chọn mới đang chờ khởi động lại. Nếu CUDA thiếu DLL hoặc không khởi tạo được, ứng dụng báo trong hội thoại và dùng CPU, nhưng giữ lựa chọn GPU đã lưu để thử lại lần sau. Có thể chọn CPU và Lưu để trở lại mặc định.

Cấu hình vẫn ở `data/voice-settings.json`; file cũ tự nhận mặc định device=cpu. Tất cả tham số và voice đã chọn được nạp lại. ZIP đã nhập được tìm trong thư viện giọng đã cài, không cần giữ ZIP nguồn; thư mục pack dùng tại chỗ vẫn cần tồn tại.

Môi trường dự án đã được chuyển sang onnxruntime-gpu 1.23.2 (có cả CPU provider), bổ sung CUDA runtime và cuFFT trong venv. Không cần đổi cài đặt CUDA toàn hệ thống. Không cài đồng thời gói onnxruntime CPU vào cùng môi trường vì dùng chung module. Sau khi cập nhật thư viện cần đóng app cũ rồi mở lại để nạp DLL mới.

## Hướng dẫn clone giọng

Tài liệu chính thức: https://github.com/zeroweight-ai/ZeroTTS/blob/main/docs/VOICES.md

Bản mở không cung cấp encoder clone từ bản thu. Theo hướng dẫn của repo, tạo giọng tại https://platform.zeroweight.ai/audio, tải ZIP từ thư viện giọng, rồi nhập ZIP vào app. Đây là bước dùng dịch vụ bên ngoài, không phải xử lý clone offline. Các yêu cầu tài khoản và dịch vụ theo nền tảng đó.

1. Trong tab **Clone giọng • Hướng dẫn**, bấm **Mở nền tảng tạo giọng**.
2. Tạo giọng từ bản thu theo hướng dẫn nền tảng.
3. Tải ZIP của giọng từ thư viện; không cần giải nén.
4. Bấm **Nhập ZIP giọng đã tạo** trong app, chờ thông báo nhập thành công.
5. Chọn giọng, bấm **Lưu & nghe thử**. Giọng được lưu và dùng cho những lần mở sau.

Ứng dụng không tự upload audio hoặc đăng ký dịch vụ thay bạn. Chưa kiểm thử clone trên dịch vụ bên ngoài vì không có giọng cá nhân để nhập; chỉ kiểm tra luồng hướng dẫn và cơ chế voice pack.


Kiểm chứng bản CPU/GPU: 20 unit tests đạt và giao diện cập nhật nhãn thiết bị đạt. Đã kiểm tra thực tế đường GPU lỗi DLL tự về CPU và vẫn tạo âm thanh. Sau khi bổ sung DLL, phép thử CUDA mất nhiều thời gian ở giai đoạn nạp model và đã dừng; chưa xác nhận tổng hợp CUDA hoàn chỉnh hoặc đo tốc độ. Vì vậy giữ CPU mặc định, không khẳng định GPU nhanh hơn.
