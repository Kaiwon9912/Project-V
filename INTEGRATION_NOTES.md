# Kiểm kê tích hợp AI VTuber TikTok LIVE

Kiểm kê trước nâng cấp ngày 06/11/2026 tại `D:\Project\Tiktok Idol`. Tên hiện tại trong ứng dụng và tài liệu là Linh. Workflow đề xuất Miu làm nhân vật mặc định. Vai trò và cách trò chuyện hiện đã có cài đặt riêng trong giao diện.

## Cây mã và đường chạy

```text
Tiktok Idol/
  Launch.cmd, launch.py, main.py, desktop_ui.py, startup_state.py, startup_view.py
  tiktok_live.py, gift_interactions.py, comment_simulator.py
  chat_settings.py, chat_dialog.py, conversation.py, context_time.py, context_dialog.py
  voice_engine.py, eleven_voice.py, voice_dialog.py, audio_playback.py
  interaction.py, interaction_dialog.py, response_log.py, response_log_panel.py
  avatar_3d.py, avatar_actions.py, action_dialog.py, setup_avatar.py, appearance.py, ui_theme.py
  benchmark_context.py
  requirements-dev.txt, requirements-live.txt, requirements-voice.txt, requirements-voice-gpu.txt
  test_*.py, test_*.mjs, tests/
  avatar_web/
    index.html, app.mjs, studio.css, live.mjs, interaction-state.mjs, idle-cycle.mjs
    simulator.html, simulator.mjs, simulator.css, gifts.html, gifts.mjs, gifts.css
    models/, vendor/, THIRD_PARTY.txt
  README.md, docs/, assets/, audio/, models/, data/, env/, tools/
```

Lược bỏ cây con của môi trường Python, model, dữ liệu vận hành, ảnh và cache. Thư mục hiện tại không phải Git checkout theo `git rev-parse --show-toplevel`, vì vậy không có mã commit để ghi nhận cho mốc này.

- Windows PowerShell. Python của ứng dụng là 3.10.6 với SQLite 3.37.2. Node trên máy kiểm kê là 24.22.1. Giao diện trình duyệt dùng ES module tĩnh với thư viện vendor có sẵn.
- Các phiên bản đã kiểm tra trong `env` gồm TikTokLive 7.0.1, Ollama Python 0.6.2, ZeroTTS 0.1.5, ONNX Runtime GPU 1.23.2, sounddevice 0.5.6, NumPy 2.2.6, httpx 0.28.1 và Playwright 1.64.1.
- Mở `Launch.cmd` hoặc chạy `.\env\Scripts\python.exe launch.py`. `launch.py` khởi tạo Tk rồi chạy engine của `main.py` trong worker. Chế độ dòng lệnh hiện có là `.\env\Scripts\python.exe main.py --cli` cho hội thoại nhập tay.
- Bảng **Giả lập bình luận** chạy kịch bản JSON theo mốc thời gian qua `CommentSimulator`, có pause, step, inject và nguồn tách biệt với TikTok thật. Giao diện giả lập có thể mở cục bộ. Nghe AI phản hồi trong ứng dụng vẫn cần model hội thoại và đầu ra âm thanh.

## Đường đi của sự kiện

| Hệ thống | Điểm vào và dữ liệu hiện tại | Hành vi cần giữ |
| --- | --- | --- |
| TikTok | `LiveComments._listen` đăng ký `ConnectEvent`, `CommentEvent`, `DisconnectEvent`, `GiftEvent`, `JoinEvent` trong vòng lặp asyncio chạy trên thread riêng. SDK khởi động với `process_connect_events=False` và `fetch_gift_info=False`. | Tiếp tục nhận qua tài khoản @ do người vận hành chọn. Callback kiểm tra nguồn, trạng thái và thế hệ kết nối. |
| Bình luận | `receive` nhận ID người xem, tên, nội dung, `common.msg_id` nếu có và thế hệ. Hàng hiển thị dùng ID UUID cục bộ cùng `kind`, `viewer`, `comment`, `state` và `source`. `_user`, `_at`, `_generation` dùng nội bộ. | Màn hình thấy bình luận, chọn trả lời thủ công, giới hạn hàng đợi và bỏ qua bình luận quá hạn. Chế độ đọc nguyên văn thuộc cài đặt hiện có. |
| Tham gia | `receive_join` nhận tên và `common.msg_id` nếu có, hiển thị trong bảng LIVE và xếp hàng chào riêng. | Lời chào đi sau các bình luận đang chờ và có thể phát trong khoảng nghỉ nếu hàng bình luận trống. |
| Quà | `receive_gift_event` kiểm tra người gửi, thông tin quà và tài khoản nhận khi SDK cung cấp. `GiftInteractions.receive` lấy `gift_id`, `repeat_count`, metadata kim cương, `streaking`, `group_id`, và `common.msg_id` hoặc `order_id`. | Quà thật chỉ đến từ handler GiftEvent. Giữ chế độ template, AI, im lặng kèm biểu cảm, giới hạn/cooldown và nhãn giả lập. |
| Giả lập | `CommentSimulator._emit` gọi `receive(..., simulation=True)`. Quà thử đi qua bộ giảm quà hiện có với nguồn giả lập. | Test tách khỏi kết nối thật, tài khoản thật và bộ nhớ hội thoại cá nhân. |

Tên hiển thị có thể rỗng hoặc đổi. Baseline dùng `user.unique_id` trước rồi đến `user.id` khi có, tên lấy từ `nickname`. Hàng sự kiện cũ chưa có actor ID bền vững. Khi thêm nhận diện giữa các buổi, ưu tiên ID nền tảng ổn định, HMAC theo bí mật cấu hình và xem ID rỗng hoặc không xác minh được là chỉ dùng trong phiên. TikTokLive 7.0.1 cung cấp `ConnectEvent.room_id` và `client.room_id` nếu cần phạm vi phòng.

Bộ giảm quà đã xử lý combo lũy tiến đúng một lần trong phạm vi thông tin nhận dạng hiện có. Tiến trình chỉ cập nhật hàng trạng thái. Bản kết thúc lấy số lượng cuối. Khóa chống trùng dùng nhóm combo cùng người gửi, quà và người nhận, hoặc ID sự kiện nếu có. Các khóa hiện nằm trong bộ nhớ và có phạm vi kết nối. Khóa không đầy đủ cần ghi rõ độ tin cậy khi bổ sung biên nhận. `main.answer_live_comment` gọi duy nhất đường lời cảm ơn qua bộ tổng hợp giọng, nên lớp lưu trữ mới cần giữ nguyên quyền phát của đường này.

## LLM, giọng nói và avatar

- `ChatSettings` và `ModelResolver` hỗ trợ model Ollama có sẵn hoặc nhập GGUF vào Ollama. `main.respond` nhận luồng token, chia đoạn và gọi `speak`. Phản hồi LIVE ở baseline dùng văn bản cùng tín hiệu hành động avatar đã cấu hình. Tiện ích cấu hình vai trò và phong cách không giới hạn độ dài ở tầng nhập liệu.
- `ZeroVoice` và `ElevenVoice` trả các khối mẫu PCM theo cùng giao diện `synthesize`. ElevenLabs stream PCM 24 kHz qua HTTPS. API key ElevenLabs trong cài đặt giọng được mã hóa bằng Windows DPAPI theo người dùng. Việc gọi dịch vụ từ adapter chỉ xảy ra khi tổng hợp hoặc tải danh sách giọng.
- `main.speak` gọi đồng bộ `audio_playback.play_stream`. Thread producer lấy các khối audio và xếp vào bộ đệm giới hạn. Worker hội thoại sở hữu việc phát qua một `sounddevice.OutputStream`. Hủy dựa trên `threading.Event` và kiểm tra kết nối/generation của lượt LIVE. **Dừng AI** trong ứng dụng hủy lượt hiện tại. Pause giả lập và dừng một lượt là hai thao tác riêng.
- `AvatarServer` phục vụ trình xem Three.js/VRM và các trang LIVE, quà, giả lập trên `127.0.0.1`. Đường quản trị có token và kiểm tra Host/Origin theo loại yêu cầu. Avatar nhận tín hiệu pha nói, audio dự kiến theo độ trễ thiết bị và hành động biểu cảm. Baseline chưa đồng bộ phụ đề theo đoạn đang phát.
- Đường hiện tại để đưa avatar lên stream là capture cửa sổ trình xem cùng nguồn âm thanh trên máy. Mã khởi động chưa có kết nối OBS WebSocket hay VTube Studio API, thông tin xác thực, chuyển cảnh hoặc kiểm thử đối với hai dịch vụ đó. Trình xem hiện tại có thể dùng để kiểm thử logic overlay cục bộ.
- SQLite WAL của `conversation.Memory` tách hội thoại cá nhân, LIVE và giả lập. Nhật ký `data/telemetry/responses.jsonl` ghi hiệu năng cùng một số nội dung theo lượt. Xóa bộ nhớ người xem cần xét cả các đường ghi tên/nội dung cũ nếu triển khai việc xóa dữ liệu toàn diện. Cài đặt mới không nên nhập dữ liệu lịch sử thành dữ kiện cá nhân đã được đồng ý.

## Phương án tích hợp và quay lui

1. Bọc điểm nhận bình luận, tham gia và quà hiện có bằng lớp chuẩn hóa. Xác minh trên fixture và đồng hồ giả trước khi nối listener. Giữ trường hiện có cho các bảng và test; các trường của lớp mới có thể bổ sung dần.
2. Ghi SQLite ở cơ sở dữ liệu LIVE riêng. Tạo phiên theo nguồn, có cờ replay và phân biệt ID chính xác với trường hợp thiếu ID. Hàng ghi cần giới hạn dung lượng và công bố số lần bỏ qua. Giữ đường cấu hình/biểu cảm/lời cảm ơn của `GiftInteractions` làm một chủ duy nhất.
3. Thêm director ở điểm chọn việc cho worker, trước khi phát âm thanh. Giữ chế độ hiện có cho giả lập kiểm tra tương thích và tùy chọn tắt nâng cấp để quay về cách xếp hàng trước đó. Mỗi lượt cần kết thúc bằng trạng thái phát xong, hủy hoặc lỗi; chỉ đoạn thật sự phát được dùng làm ngữ cảnh đã nói.
4. Bắt đầu hồ sơ ở trạng thái chưa đồng ý ghi nhớ. Lệnh nhớ và quên phải có ID đã xác minh và bộ lọc dữ kiện riêng. Không chuyển thẳng lời model thành dữ kiện.
5. Nối dashboard và overlay qua máy chủ local hiện có. Chạy đồng hồ game độc lập với thời gian LLM/TTS, chỉ nhận hành động có trong luật và đúng phiên bản bảng. Các adapter OBS/VTube Studio cần địa chỉ, quyền và cấu hình riêng trước khi kiểm thử.

Khi quay về bản trước, giữ các tệp dữ liệu và cài đặt sẵn có; chỉ vô hiệu hóa đường director mới. Cơ sở dữ liệu LIVE mới có thể để riêng cho lần chạy sau. Quay lui không cần xóa lịch sử hoặc thay giọng đọc.

## Kiểm thử hiện có

- `test_tiktok_live.py`, `test_gift_interactions.py` và `test_comment_simulator.py` bao phủ SDK fake, chống trùng combo, quà giả, cách đọc/phản hồi, hủy kết nối, giới hạn hàng chờ và phân tách nguồn.
- `test_startup.py`, `test_voice_settings.py`, `test_audio_playback.py`, `test_voice.py` kiểm tra nạp model, không mở thiết bị thu, tham số giọng và vòng đời phát. `test_context.py`, `test_context_time.py`, `test_interaction.py`, `test_response_log.py` kiểm tra bộ nhớ hội thoại và nhật ký.
- `test_*_browser.py` và `test_*.mjs` kiểm tra các trang avatar, giả lập và quà; các kiểm thử trình duyệt dùng Playwright, một số cần Edge và socket loopback.

Baseline đã chạy tại máy kiểm kê:

```powershell
.\env\Scripts\python.exe -m unittest test_startup test_voice_settings test_audio_playback test_tiktok_live.ReplyTests test_gift_interactions.ReactionTests -q
```

Kết quả 22 bài đạt. Phạm vi này dùng dữ liệu giả và không xác nhận kết nối phòng TikTok LIVE, OBS, VTube Studio hoặc ElevenLabs thật.
