# Tương tác khi nhận quà TikTok

## Phân biệt quà và bình luận

Ứng dụng có hai đường nhận riêng:

- **CommentEvent:** luôn là bình luận. Nội dung như `Đã gửi tặng Hoa`, `Tôi đã gửi tặng…` hoặc `sent you a gift` không tạo quà, không tăng bộ đếm quà, không học Gift ID và không chạy quy tắc nhận quà. Những câu nhận diện kiểu này được đánh dấu trong bảng comment và dùng lời đáp kiểm tra riêng, không để AI tự xác nhận đã nhận quà.
- **GiftEvent:** nhận từ bộ kết nối TikTok, có Gift ID, người tặng, metadata quà, số lượng và thông tin combo. Chỉ đường này tạo sự kiện quà từ TikTok. Nếu người nhận trong sự kiện được xác định là chủ phòng khác, ứng dụng bỏ qua để không cảm ơn nhầm quà của phòng khác.

GiftEvent của thư viện là dữ liệu sự kiện do TikTok gửi, không phải đối chiếu thanh toán/doanh thu. Không suy ra tiền người sáng tạo thực nhận từ giá trị metadata.

## Cấu hình

Mở lại ứng dụng rồi chọn **Tương tác quà tặng** ở thanh bên; hoặc trong Avatar, mục TikTok LIVE → **Quà tặng · Cài đặt tương tác ↗**.

1. Bật **Bật tương tác quà**.
2. Chỉnh quy tắc **Mặc định** để áp dụng cho quà chưa có cấu hình riêng.
3. Khi quà xuất hiện, Gift ID và tên sẽ vào danh sách **Quà đã ghi nhận**. Bấm loại quà để thêm quy tắc riêng. Có thể bấm **Thêm loại quà** và nhập Gift ID nếu đã biết.
4. Chọn phản hồi, hành động và biểu cảm, rồi **Lưu toàn bộ tương tác**.

Mỗi Gift ID có một cấu hình riêng. Tên gợi nhớ chỉ để quản lý; việc chọn quy tắc dựa vào ID, không dựa vào tên quà hoặc chữ trong bình luận. Gift ID nhập để test là ID tùy chọn, không có nghĩa đó là mã quà chính thức.

| Cài đặt | Tác dụng |
|---|---|
| Bật quy tắc | Tắt để ghi nhận quà mà không phản ứng |
| Đọc lời cảm ơn mẫu | Đọc đúng lời đã soạn, không gọi model hội thoại |
| AI cảm ơn tự nhiên | AI nhận dữ liệu quà riêng và chỉ dẫn phong cách, trả lời ngắn bằng giọng nói |
| Chỉ biểu cảm / động tác | Không phát lời nói, giữ tương tác 1–30 giây |
| Hành động Avatar | Chọn một VRMA đã thêm và bật trong Hành động nhân vật |
| Biểu cảm | Trung tính, vui, thư giãn, ngạc nhiên, buồn hoặc giận |
| Số lượng tối thiểu | Tổng số quà cuối combo cần đạt |
| Tổng Diamond metadata tối thiểu | `số lượng × diamond_count` theo dữ liệu sự kiện, không phải tiền quy đổi |
| Nghỉ cùng người/cùng quà | Bỏ lượt tương tác mới nếu cùng người tặng cùng quà trong khoảng đã đặt, 0–600 giây |

Lời mẫu hỗ trợ `{viewer}`, `{gift}`, `{count}`, `{gift_id}`, `{diamonds}`. Ví dụ:

```text
Cảm ơn {viewer} vì {count} {gift}! Mình gửi bạn một trái tim nhé.
```

Trong hai chế độ có giọng nói, VRMA/biểu cảm bắt đầu khi âm thanh đầu tiên phát. Với chế độ AI, hành động đã cấu hình cho quà được ưu tiên hơn hành động model tự chọn. Nếu VRMA bị xóa/tắt sau khi lưu quy tắc, ứng dụng báo và chỉ dùng biểu cảm. Nút **Cài đặt hành động VRMA** mở cửa sổ quản lý hành động trong ứng dụng desktop.

## Combo và hàng đợi

Một combo có thể phát cập nhật 1 → 3 → 5, sau đó kết thúc ở 5. Ứng dụng hiển thị tiến độ nhưng chỉ xếp tương tác khi kết thúc, với tổng 5; không cộng 1+3+5. Các thông báo kết thúc trùng được lọc theo combo/người/quà/người nhận hoặc mã tin nhắn. Hai giao dịch khác nhau cùng Gift ID vẫn được giữ riêng. [Tài liệu xử lý combo của TikTokLive](https://ttl.docs.isaackogan.com/guides/gifts/).

Quà có hàng đợi riêng tối đa 30 lượt, quá 120 giây được bỏ qua khi lấy lượt. Quà được ưu tiên trước comment đang chờ và không phụ thuộc bật/tắt tự trả lời comment. Không cắt ngang câu AI đang nói. Nút Dừng AI, ngắt kết nối và dừng giả lập vẫn có thể hủy lượt đang xử lý.

Quy tắc được chụp lại lúc nhận quà: sửa và lưu áp dụng cho sự kiện nhận sau đó; lượt đã xếp hàng vẫn dùng cấu hình cũ. Tắt toàn bộ tương tác sẽ xóa hàng đợi quà chưa xử lý. Bảng quà và Avatar phân biệt **GiftEvent từ TikTok** với **QUÀ GIẢ LẬP**. Avatar hiện thông báo quà gần nhất khoảng 12 giây.

## Thử mà không cần gửi quà thật

Trong **Gửi quà giả lập để test**:

1. Ngắt nguồn TikTok thật trước khi test, lưu quy tắc muốn thử.
2. Điền Gift ID, tên quà, tên người tặng, số lượng và metadata mỗi quà.
3. Bật thử combo để phát chuỗi tăng dần và kết thúc với tổng đã chọn; hoặc gửi một sự kiện đơn.
4. Bấm **Gửi quà giả lập**. AI dùng cùng quy tắc và hành động nhưng nguồn được đánh dấu giả lập.
5. Bấm **Thử comment “Đã gửi tặng…”** để kiểm tra đường bình luận: bộ đếm/lịch sử quà không được tăng thêm, quy tắc quà không chạy.

Không có giao dịch, không mua quà và không gửi bình luận lên TikTok ở các bước thử này. Để kiểm tra giọng nói và chuyển động, ứng dụng cần nạp model xong. Bấm **Dừng giả lập** để hủy thử nghiệm.

## Lưu trữ

Cấu hình lưu tự động sau khi bấm Lưu tại `data/gift-interactions.json`, gồm bật/tắt toàn cục, quy tắc mặc định và tối đa 200 Gift ID. Lịch sử sự kiện gần nhất/tiến độ combo nằm trong bộ nhớ; lời phản hồi được lưu cùng lịch sử TikTok hoặc lịch sử giả lập tương ứng. Log phản hồi có `event_type=gift` để phân biệt với comment. Không cần cài thêm thư viện.
