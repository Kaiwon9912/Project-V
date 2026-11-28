# Linh · Avatar livestream tiếng Việt

Ứng dụng nhận **tin nhắn gõ, bình luận và quà TikTok LIVE**, tạo phản hồi qua Ollama rồi phát bằng ZeroTTS với Avatar 3D. Không thu âm, không cần thiết bị đầu vào và không nạp model nhận dạng giọng nói.

## Mở ứng dụng

Double-click `Launch.cmd`, hoặc chạy từ PowerShell:

```powershell
.\env\Scripts\python.exe launch.py
```

Cần Ollama đang chạy, model hội thoại đã cài (mặc định `gemma4:e4b`), model ZeroTTS trong `models/zerotts` và một đầu ra âm thanh. Màn khởi động chỉ nạp giọng đọc/model hội thoại, khôi phục lịch sử và kiểm tra thiết bị phát.

Nhập tin nhắn ở ô hội thoại. **Dừng AI / Esc** hủy phản hồi đang phát; đóng cửa sổ để kết thúc. Có thể chạy dòng lệnh với đầu vào văn bản:

```powershell
.\env\Scripts\python.exe main.py --cli
```

Trong CLI, nhập `thoát` để kết thúc. Biến `OLLAMA_HOST`, `OLLAMA_MODEL` và `OLLAMA_THINK` vẫn dùng được. Các lựa chọn model GGUF, vai trò và phong cách nằm trong cài đặt AI.

## Avatar và giọng nói

- **Avatar 3D / Ctrl+3** mở trình xem VRM 0.x/1.0 cục bộ. Chọn model VRM, chuyển động VRMA hoặc FBX Mixamo (tự chuyển sang VRMA, xem [hướng dẫn](docs/avatar-actions.md#animation-mixamo-fbx)), thư viện idle và dáng thả lỏng riêng.
- **H** bật/tắt điều khiển, **F** toàn màn hình; chế độ chỉ nhân vật vẫn giữ bảng bình luận để đưa vào LIVE Studio.
- Khẩu hình và sóng âm dựa trên âm thanh AI thực sự phát; biểu cảm/động tác đi theo phản hồi hoặc cấu hình quà. Đây chưa phải lipsync theo từng âm vị.
- **Giọng nói** cho phép chọn/nhập voice pack, nghe thử, chỉnh tham số tổng hợp, chọn CPU/GPU. Đổi CPU/GPU cần mở lại ứng dụng.
- `sounddevice`, `numpy`, `tokenizers`, Hugging Face Hub và ONNX Runtime vẫn cần cho ZeroTTS/phát âm thanh. `faster-whisper`, `ctranslate2` và `av` đã được gỡ vì không còn nhận dạng giọng.

Xem [hành động Avatar](docs/avatar-actions.md), [ZeroTTS](docs/zerotts.md), [giao diện/theme](docs/themes.md), [khởi động](docs/startup-launcher.md).

## TikTok LIVE: sân khấu và phòng điều khiển

Ứng dụng tách hai cửa sổ:

- **Sân khấu** (thanh bên → *Sân khấu (LIVE Studio/OBS)*): chỉ có nhân vật 3D, nhãn "AI VTuber", phụ đề, bình chọn/đố vui, thông báo quà và bàn 2048. Không có nút nào, nên thêm thẳng cửa sổ này vào LIVE Studio hoặc OBS. Mở bằng Edge ở chế độ cửa sổ ứng dụng 540×960 nếu máy có Edge.
- **Phòng điều khiển** (thanh bên → *Phòng điều khiển LIVE*): 10 tab Trực tiếp, Chương trình, Nhân vật, Giọng nói, AI và tính cách, Tương tác, Bộ nhớ, Quà tặng, Kết nối, Dữ liệu. Thanh trên cùng luôn có trạng thái, đồng hồ im lặng (xanh/vàng/đỏ), Tạm dừng (Space), Tắt tiếng (M), Dừng lời (Esc), Tạm nghỉ, Kết thúc và Khẩn cấp.

Bắt đầu phát trong LIVE Studio, vào tab **Kết nối**, nhập @tài khoản rồi bấm **Kết nối**. Tích hợp dùng thư viện không chính thức và chỉ kết nối theo @tài khoản, không dùng phiên đăng nhập. Ứng dụng không tự đăng bình luận lên TikTok.

### Không im lặng

Bật *Chủ động nói khi không có bình luận* ở tab **Tương tác**. Mặc định: im 4 giây thì AI tự nói; nếu model chưa kịp, một câu đệm thu sẵn phát ở giây thứ 2,5 của lượt chờ; quá 6 giây model chưa trả lời thì dùng câu dự phòng. Ba lần lỗi liên tiếp chuyển sang chế độ *Dự phòng*, đọc nội dung soạn sẵn không cần model cho tới khi model trả lời lại. Model không còn được chọn im lặng.

Lời chủ động xoay vòng 16 kiểu (nối chủ đề, nhắc chuyện cũ, hỏi cả phòng, bình chọn 1/2, đố vui, kể chuyện nhiều kỳ, chuyện của nhân vật, theo giờ, tóm tắt cho người mới, mời người xem chào, rủ chơi 2048, nhắc follow, và bốn kiểu lấy từ bộ nhớ: kể điều về mình, nhắc buổi live trước, quay lại việc còn dở, trò đùa chung của phòng), leo thang theo thời gian phòng yên và không lặp kiểu liền nhau. Một câu chủ động được sinh sẵn trong lúc AI đang nói nên thường phát ngay. Nội dung soạn sẵn nằm trong `data/live-content/*.json` (tạo tự động lần đầu), sửa rồi bấm *Tải lại nội dung* ở tab **Chương trình**.

### Bộ nhớ ngắn hạn: 4 cặp gần nhất

Ngữ cảnh gửi model chỉ gồm 4 cặp bình luận–lời đáp gần nhất đã thực sự phát thành tiếng (chỉnh 1–8 cặp; không theo thời gian, cặp cũ hơn bị quên khi có cặp mới). Bình luận bị bỏ qua, hết hạn, bị lọc, lỗi hoặc chưa phát không bao giờ vào. Lời bị ngắt chỉ giữ phần câu đã phát và đánh dấu *bị ngắt*. Lời cảm ơn quà, lời chào và câu chủ động không phải cặp hỏi–đáp nên để riêng. Xem và xóa từng cặp ở tab **Bộ nhớ**.

### Bộ nhớ của nhân vật: không lặp, nhớ chuyện cũ

- **Chống lặp cả buổi:** mọi lời AI đã nói trong buổi được ghi vào sổ. AI không hỏi lại câu đã hỏi trong 20 phút, không dùng một câu cảm thán quá 2 lần trong 10 lời, và cho một chủ đề nghỉ 5 phút khi đã nhắc 3/6 lời gần nhất. Lời gần trùng lời cũ thì được viết lại.
- **Ghi chú buổi:** các cặp hỏi–đáp cũ thành ghi chú ngắn, chỉ đưa vào prompt khi bình luận mới liên quan. Sổ lời và ghi chú lưu ở `data/live-memory.sqlite3`, nên kết nối lại hoặc khởi động lại trong 2 giờ vẫn nhớ; quá 2 giờ thì bị xóa.
- **Bộ nhớ dài hạn** (cùng tệp): chỉ ba loại: điều nhân vật tự nói về mình, trò đùa và lời hứa chung của phòng, và tóm tắt mỗi buổi live. Không có gì về từng người xem; mọi điều chứa tên người xem bị loại. Khi một buổi kết thúc, model tóm tắt buổi và lưu những điều có trong lời AI đã nói. Mỗi lượt đáp đưa vào prompt tối đa 2 điều liên quan, và điều vừa nhắc thì nghỉ 10 phút.
- **Tìm theo nghĩa:** dùng model embedding `bge-m3` qua Ollama (chạy `ollama pull bge-m3` một lần). Thiếu model hoặc model chậm hơn 150 ms thì tìm theo từ khóa, lời đáp không phải chờ.
- **Tab Bộ nhớ:** xem câu đã hỏi, cảm thán, chủ đề đang nghỉ, ghi chú buổi và bộ nhớ dài hạn. Tìm, sửa, ghim, duyệt, xóa (xóa thật), xuất JSON, thêm tay điều nhân vật biết, và chỉnh mọi cài đặt bộ nhớ. Thẻ *Sức khỏe* ở tab Trực tiếp hiện tỉ lệ câu hỏi bị chặn, cảm thán bị cắt và lời phải viết lại trong 30 phút gần nhất.

Xem [kế hoạch bộ nhớ](docs/memory-plan.md).

### Sự kiện và an toàn

Ngoài bình luận, quà và người vào phòng, ứng dụng nhận follow, chia sẻ, đăng ký, tổng tim (mốc 1.000, 5.000, 10.000…), số người xem và sự kiện kết thúc LIVE. Cảm ơn và lời chào được gom thành một câu; phòng đông thì không chào riêng. Chủ đề chính trị, tôn giáo, y tế, pháp lý, cờ bạc, liên lạc ngoài nền tảng nhận câu né cố định, không qua model; nội dung về tự hại hiện cảnh báo đỏ trong phòng điều khiển. Vi phạm bộ lọc 3 lần thì người đó bị bỏ qua đến hết phiên. Lời nào của model có ý kêu gọi tặng quà bị loại.

Xem [hướng dẫn TikTok LIVE](docs/tiktok-live.md).

## Giả lập bình luận, không cần TikTok

Mở **Giả lập bình luận** ở thanh bên hoặc trong Avatar. Có sáu kịch bản soạn sẵn (kịch bản *06 · Buổi thứ hai* mang theo bộ nhớ của một buổi trước, chỉ dùng trong lượt giả lập), danh sách/kho câu theo từng người, mốc thời gian, nhóm comment đồng thời, giãn cách, tốc độ/lặp/seed, giới hạn hàng đợi và lưu nhiều kịch bản JSON để test lại.

Hỗ trợ chạy, tạm dừng, phát từng mốc, gửi comment thủ công, lưu bản sao và nhập/xuất JSON. Xem [hướng dẫn đầy đủ](docs/comment-simulator.md).

## Tương tác quà tặng

Mở **Tương tác quà tặng** để ánh xạ từng Gift ID sang lời cảm ơn mẫu/AI, biểu cảm và VRMA. Combo chỉ xử lý một lần ở tổng cuối; comment “Đã gửi tặng…” không được tính thành quà. Có gửi quà giả lập và test comment giả quà. Xem [hướng dẫn cấu hình quà](docs/gift-interactions.md).

## Bộ nhớ và nhật ký

Hội thoại/bộ nhớ lưu tại `data/conversation.sqlite3`. Nhập `ghi nhớ tôi thích câu trả lời ngắn` để lưu thông tin; `xóa bộ nhớ` chỉ xóa bộ nhớ dài hạn, giữ lịch sử. Có chỉnh/sửa/quên thông tin và duyệt nguồn hội thoại gốc. Đầu vào model dùng cửa sổ ngắn và truy xuất cục bộ có giới hạn ký tự.

Lượt LIVE lưu riêng tại `data/tiktok-live-conversation.sqlite3`; lượt giả lập tại `data/comment-simulation-conversation.sqlite3`. Log hiệu năng nối vào `data/telemetry/responses.jsonl`, không mất khi đổi model hoặc cập nhật code. Không ghi đoạn thoại bị ngắt như thể đã phát xong.

Xem [thiết kế ngữ cảnh](docs/context-design.md), [ngày giờ/lịch sử](docs/context-time.md), [tương tác và bộ nhớ](docs/interaction.md), [log phản hồi](docs/response-log.md).

## Kiểm tra

```powershell
.\env\Scripts\python.exe -m unittest test_startup test_voice test_audio_playback test_tiktok_live test_comment_simulator test_gift_interactions test_live_director test_live_proactive -q
.\env\Scripts\python.exe -m unittest test_live_memory test_session_notes test_long_memory test_consolidation test_memory_tab test_memory_lines -q
.\env\Scripts\python.exe -m unittest test_live_actions test_live_brain test_performance_m10 test_memory_sessions_m11 test_track_log_m12 -q
.\env\Scripts\python.exe tools\track_log.py show --day 2026-11-20      # track log: mọi câu AI đã nói (export → Excel, stats)
```

Kiểm thử dùng model và sự kiện giả; không mua quà hoặc phát LIVE thật. Các bài `test_*_browser.py` chạy riêng bằng Playwright/Edge để kiểm tra giao diện. Phụ thuộc kiểm thử ở `requirements-dev.txt`, tích hợp LIVE ở `requirements-live.txt`, giọng đọc ở `requirements-voice.txt` và lựa chọn GPU ở `requirements-voice-gpu.txt`.
