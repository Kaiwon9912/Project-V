# TikTok LIVE: bình luận và phản hồi bằng giọng nói

1. Mở ứng dụng bằng `Launch.cmd`, chờ các model nạp xong.
2. Bắt đầu phát LIVE trong TikTok LIVE Studio.
3. Trong ứng dụng, bấm **Sân khấu (LIVE Studio/OBS)** và thêm cửa sổ đó vào LIVE Studio cùng nguồn âm thanh của ứng dụng.
4. Bấm **Phòng điều khiển LIVE**, vào tab **Kết nối**, nhập @tài khoản rồi bấm **Kết nối**. Chỉ khi báo **Đang nhận sự kiện** mới là kết nối thành công.
5. Dùng tài khoản khác gửi một bình luận. Bình luận hiện trong tab **Trực tiếp** kèm lý do được chọn hoặc bỏ qua; AI trả lời qua đầu ra âm thanh hiện tại.

LIVE Studio phát hình và tiếng. Ứng dụng này nhận bình luận trực tiếp từ phòng TikTok LIVE theo @tài khoản, không đọc cửa sổ LIVE Studio và không cần plugin overlay khác.

## Mã hóa video và tải GPU (M10)

Model trò chuyện, giọng đọc và avatar dùng chung một GPU, nên phần phát hình cần nhẹ nhất có thể:

- Trang **Sân khấu** vẽ 30 khung/giây ở `pixelRatio` 1, đủ cho LIVE 30 khung. Muốn mượt hơn khi máy rảnh thì mở `stage.html?fps=60&pr=2`.
- Trong LIVE Studio hoặc OBS, chọn bộ mã hóa phần cứng **NVENC** (NVIDIA), độ phân giải 720×1280, 30 khung/giây, bitrate khoảng 3.000–4.000 kbps. Không dùng bộ mã hóa x264 (chạy bằng CPU) cùng lúc với model.
- Ứng dụng giữ model trò chuyện trong VRAM khi đang chạy và gỡ ra khi thoát. Đặt biến `LINH_KEEP_ALIVE=15m` nếu muốn Ollama tự gỡ sau 15 phút không dùng.
- `OLLAMA_NUM_PARALLEL=2` cho hai luồng soạn lời mỗi luồng một slot cache. Đặt biến này trong Windows rồi thoát hẳn và mở lại Ollama.

## Điều khiển

- **AI tự trả lời bình luận mới**: mặc định bật. Tắt và bấm **Lưu cài đặt LIVE** để chọn từng bình luận bằng nút **Trả lời**. Khi tắt, các bình luận tự xếp hàng chưa đọc được bỏ khỏi hàng đợi; các lựa chọn thủ công vẫn giữ.
- **Đọc tên và bình luận trước khi trả lời**: có thể tắt để chỉ nghe câu trả lời.
- **Nghỉ giữa hai phản hồi**: mặc định 10 giây, cho phép 3–120 giây, tính từ lúc hoàn thành lượt trước.
- **Xóa hàng đợi**: bỏ các bình luận đang chờ. **Dừng AI** ngắt lượt đang nói. **Ngắt kết nối** ngừng nhận comment, xóa hàng đợi và hủy lượt LIVE đang xử lý.
- Bấm Dừng AI để ngắt phản hồi. Comment không tự ngắt hội thoại hiện tại.
- Sân khấu không có nút nào. Muốn hiện khung bình luận trên sân khấu, bật *Hiện khung bình luận trên sân khấu* ở tab **Kết nối**.

Chỉ lưu tối đa 60 bình luận gần nhất trong bộ nhớ, hàng đợi tối đa 10 mục. Bình luận chờ quá 90 giây được bỏ qua; tự trả lời nhận tối đa một bình luận mỗi người trong 10 giây và loại sự kiện trùng ID. Khi chat đông, một số comment sẽ được hiển thị là **Đã bỏ qua**. Không cố đọc toàn bộ chat bị dồn.

## Cài đặt và dữ liệu

Thư viện đã cài trong môi trường `env`. Khi dựng môi trường mới:

```powershell
.\env\Scripts\python.exe -m pip install -r requirements-live.txt
```

- Tên tài khoản và lựa chọn được lưu tại `data/tiktok-live-settings.json`; không tự kết nối khi mở ứng dụng.
- Những lượt AI xử lý được lưu vào `data/tiktok-live-conversation.sqlite3` và log phản hồi hiện có. Lịch sử này tách khỏi hội thoại và bộ nhớ cá nhân của chủ máy. Bình luận không chạy lệnh cục bộ hoặc sửa bộ nhớ cá nhân.
- Phản hồi được phát **bằng giọng nói**, không tự gửi tin nhắn văn bản lên TikTok.
- Trong LIVE Studio, thêm cửa sổ Avatar vào cảnh và bật nguồn âm thanh ứng dụng/desktop đang phát ZeroTTS để khán giả nghe được câu trả lời. Ứng dụng chỉ phát âm thanh, không thu âm.

## Bộ nhớ của nhân vật

Tab **Bộ nhớ** trong phòng điều khiển cho xem và xóa mọi thứ AI đang nhớ.

- **Trong buổi:** câu AI đã hỏi (không hỏi lại trong 20 phút), câu cảm thán đang bị cấm, chủ đề đang nghỉ, ghi chú buổi và 4 cặp hỏi–đáp gần nhất. Mỗi mục có nút cho dùng lại hoặc xóa. *Xóa toàn bộ ngắn hạn* xóa cả bản lưu trên đĩa.
- **Qua các buổi:** sau mỗi buổi TikTok LIVE (khi bấm **Ngắt kết nối**, đổi tài khoản hoặc đóng ứng dụng), AI lưu một bản tóm tắt buổi và những điều nhân vật đã tự nói về mình, cùng trò đùa và lời hứa chung của phòng. Mỗi điều phải có trong lời AI đã nói. Không lưu gì về từng người xem, và điều nào chứa tên người xem đều bị bỏ. Mục mới có nhãn **mới** để rà nhanh. Chọn *Chờ duyệt* nếu muốn duyệt trước khi AI được dùng.
- **Khi live:** mỗi lượt đáp AI nhận tối đa 2 điều liên quan, và điều vừa nhắc thì nghỉ 10 phút. Khi phòng yên, AI có thể tự kể một điều về mình, nhắc buổi trước, quay lại lời hứa còn dở hoặc dùng lại trò đùa chung. Mỗi kiểu cách nhau ít nhất 5 phút; mỗi điều chỉ được kể một lần mỗi buổi, trò đùa tối đa hai lần.
- **Sửa và xóa:** sửa, ghim (không bị dọn), xóa từng mục, xóa theo phạm vi, xóa toàn bộ (gõ XÓA để xác nhận), xuất JSON, và thêm tay điều nhân vật biết (mục thêm tay tự được ghim). Xóa là xóa thật trong tệp `data/live-memory.sqlite3`. Nhật ký phản hồi `data/telemetry/responses.jsonl` vẫn còn lời cũ cho tới khi bấm *Xóa nhật ký phản hồi*.
- **Tìm theo nghĩa** cần model `bge-m3` trong Ollama (`ollama pull bge-m3`). Tắt *Dùng bộ nhớ dài hạn khi live* thì AI chỉ dùng bộ nhớ trong buổi; kho vẫn xem và xóa được.
- **Thử không cần TikTok:** chạy kịch bản *06 · Buổi thứ hai* trong giả lập. Kịch bản mang bộ nhớ của một buổi trước trong RAM, không đụng bộ nhớ thật.

## Khi chưa nhận được bình luận

Tài khoản phải đang phát LIVE công khai và tên phải là @username, không phải tên hiển thị. Nếu báo chưa tìm được phòng LIVE, kiểm tra tên, bắt đầu LIVE rồi kết nối lại. TikTok có thể hạn chế truy cập ngay cả khi tài khoản tồn tại. App không giả báo kết nối thành công và không yêu cầu mật khẩu TikTok.

Tích hợp dùng [TikTokLive](https://ttl.docs.isaackogan.com/), một thư viện không chính thức. Thay đổi từ TikTok có thể làm kết nối ngừng hoạt động. Lỗi kết nối hiển thị ngay trong bảng LIVE; bấm **Kết nối** để thử lại sau khi xử lý nguyên nhân.

## Chạy thử dài trước buổi live dài

Trước buổi live 6–24 giờ, cho app chạy thử nhiều giờ bằng bình luận giả lập (không phát sóng):

1. Mở app, **không** kết nối TikTok LIVE.
2. Trong phòng điều khiển, chép địa chỉ trên thanh trình duyệt (`http://127.0.0.1:<cổng>/control.html#<mã>`).
3. Chạy:

```powershell
.\env\Scripts\python.exe tools\soak_test.py --url "<địa chỉ>" --hours 8
```

App sẽ nói như đang live (loa và sân khấu vẫn chạy), xen kẽ lúc đông, lúc vừa, lúc vắng. Mỗi phút công cụ ghi RAM, GPU, hàng chờ và độ trễ. Hết giờ, hoặc khi bấm Ctrl+C, xem báo cáo trong `data/soak/soak-<giờ>.md`. Chỉ live dài khi báo cáo ghi ĐẠT. Nếu ghi CẦN XEM thì đọc các dòng ⚠️ trước.
