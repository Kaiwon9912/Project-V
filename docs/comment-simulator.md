# Giả lập bình luận để thử livestream

## Bắt đầu nhanh

1. Mở lại ứng dụng bằng `Launch.cmd`, chờ model sẵn sàng nếu muốn nghe AI trả lời.
2. Mở **Giả lập bình luận** ở thanh bên, hoặc **Bình luận giả lập ↗** trong Avatar.
3. Chọn kịch bản mẫu, bấm **Chạy từ đầu**. Không cần @tài khoản, đăng nhập, LIVE Studio hoặc kết nối TikTok.
4. Mở Avatar để thấy bình luận xuất hiện và nhân vật trả lời bằng giọng nói. Tên nguồn hiển thị rõ **BÌNH LUẬN GIẢ LẬP**.

Ứng dụng chỉ nhận tin nhắn gõ, bình luận và quà; không thu âm hoặc nhận dạng giọng nói. Nút Dừng AI hủy phản hồi đang phát. Không tự hỏi tiếp khi nguồn bình luận đang hoạt động.

## Ba kịch bản soạn sẵn

| Kịch bản | Nội dung | Số comment |
|---|---|---:|
| Chào sân & trò chuyện | 5 người, chào hỏi đồng thời, hỏi tiếp, động viên và tạm biệt trong một phút | 9 |
| Đám đông & hàng đợi | 30 comment ở giây 0, 15 ở giây 10 và 10 ở giây 20; hàng đợi 10, bỏ cũ giữ mới | 55 |
| Hội thoại dài & lặp người xem | Cùng người hỏi tiếp, nội dung trùng và ký tự đặc biệt; lặp hai lượt | 16 |

Mẫu được tạo một lần khi khởi tạo thư viện. Xóa mẫu sẽ không tự khôi phục ở lần mở sau. Có thể sửa trực tiếp hoặc bấm **Lưu bản sao** để giữ bản gốc.

## Người xem và nội dung

Tab **Người xem** cho phép thêm tên hiển thị, ID duy nhất và kho bình luận riêng cho từng người. ID gồm chữ, số, `_` hoặc `-`, tối đa 40 ký tự; tên tối đa 60 ký tự. Mỗi dòng trong kho câu là một bình luận. **Đưa lên timeline** tạo mốc cho người đó với kho câu đã nhập, mặc định giãn cách 2 giây. Sau đó có thể đổi mốc, số lượng và giãn cách.

## Mốc bình luận

- **Mốc:** số giây từ đầu mỗi lượt, hoặc nhập `mm:ss` / `hh:mm:ss`. Ví dụ `00:15` là giây 15.
- **Người gửi:** chọn một người cố định hoặc ngẫu nhiên trong danh sách.
- **Nội dung:** một dòng một câu; nhóm nhiều comment dùng các câu lần lượt rồi quay vòng.
- **Số lượng:** số comment tạo từ mốc này, từ 1 đến 100.
- **Giãn cách:** thời gian giữa từng comment trong nhóm. `0` nghĩa là cùng lúc. Ví dụ số lượng `10`, giãn cách `0` tạo 10 comment đồng thời; giãn cách `2` phát ở t, t+2, … t+18.
- Có thể tắt riêng mốc, nhân đôi, xóa hoặc sắp xếp theo thời gian. Nhiều mốc có cùng thời gian cũng được phát cùng đợt.

Biến nội dung: `{name}` là tên người gửi, `{index}` là số thứ tự trong nhóm, `{cycle}` là số lượt lặp. Ví dụ: `Chào bạn, mình là {name}. Đây là comment số {index}.`

## Nhịp chạy và AI

| Cài đặt | Khoảng | Ý nghĩa |
|---|---|---|
| Tốc độ | 0,1–10× | Chỉ tăng/giảm tốc độ lịch xuất hiện, không đổi tốc độ giọng nói |
| Chờ trước khi phát | 0–300 giây | Độ trễ trước lượt đầu |
| Số lượt chạy | 1–100 | Số lần lặp toàn bộ timeline |
| Nghỉ giữa lượt | 0–600 giây | Khoảng nghỉ sau mốc cuối của lượt |
| Dao động mốc | ±0–30 giây | Lệch ngẫu nhiên quanh mốc, không phát trước đầu lượt |
| Seed | 0–2147483647 | Cùng kịch bản và seed tạo cùng người ngẫu nhiên và mốc dao động |
| AI tự trả lời | Bật/tắt | Tắt để chỉ xem comment hoặc chọn từng comment bằng nút Trả lời |
| Đọc tên/comment trước | Bật/tắt | Tắt để chỉ phát câu AI trả lời |
| Nghỉ sau mỗi phản hồi | 0–120 giây thật | Tính từ khi AI hoàn thành lượt trước |
| Sức chứa hàng đợi | 1–200 | Số comment chờ AI |
| Hạn chờ | 5–3600 giây thật | Bỏ comment quá cũ khi lấy lượt trả lời; thời gian này vẫn tính trong lúc tạm dừng |
| Giới hạn mỗi người | 0–120 giây thật | `0` cho phép một người gửi nhiều comment cùng lúc |
| Khi đầy | Bỏ cũ / bỏ mới | Giữ comment mới nhất hoặc giữ hàng đợi hiện có |

Giới hạn: tối đa 100 người, 500 mốc, 5.000 comment mỗi lượt và 20.000 comment kể cả lặp; một lượt dài tối đa 4 giờ. Các giới hạn này giúp tránh vô tình tạo hàng đợi vô tận.

## Điều khiển và gửi thủ công

- **Chạy từ đầu:** dùng bản hiện trên biểu mẫu, không cần lưu. Bản đang chạy là ảnh chụp cấu hình lúc bắt đầu; sửa biểu mẫu không đổi lượt đang chạy.
- **Tạm dừng:** đóng băng thời gian phát và ngừng lấy comment mới để trả lời; câu AI đang nói được nói hết.
- **Tiếp tục:** tiếp tục từ thời gian đã tạm dừng.
- **Phát mốc tiếp:** khi đang tạm dừng, phát cả nhóm ở thời điểm kế tiếp. Nếu còn mốc, hàng đợi vẫn tạm dừng; bấm Tiếp tục để AI xử lý. Khi đã phát mốc cuối, hàng đợi được tiếp tục xử lý.
- **Dừng:** hủy lịch, xóa hàng đợi và hủy lượt phản hồi giả lập đang chạy. Các comment đã hiện vẫn giữ trạng thái để quan sát.
- **Xóa hàng đợi AI:** chỉ bỏ các mục chưa xử lý, không dừng lịch phát.
- **Gửi thử ngay:** nhập tên, nội dung và số lượng cùng lúc, không cần kịch bản. Dùng được khi đang chạy kịch bản để chèn tình huống đột xuất.

Không chạy giả lập và TikTok thật cùng lúc. Nếu nguồn thật đang kết nối, ngắt trong Avatar trước. Giả lập không gửi bất kỳ bình luận nào lên TikTok.

## Lưu nhiều kịch bản và JSON

- **Lưu kịch bản:** tạo bản mới hoặc cập nhật bản đang mở.
- **Lưu bản sao:** tạo ID/file mới, giữ bản trước.
- **Xuất JSON:** tải một file về máy; JSON chứa đầy đủ người xem, kho câu, timeline và thông số.
- **Nhập JSON:** kiểm tra rồi đưa vào biểu mẫu như một bản mới. Bấm Lưu để thêm vào thư viện.
- Tab **JSON** cho phép chỉnh nội dung trực tiếp; bấm **Áp JSON vào biểu mẫu** trước khi lưu/chạy.

Thư viện lưu tại `data/comment-scenarios/<id>.json`. Các lượt AI xử lý bình luận giả lập lưu tại `data/comment-simulation-conversation.sqlite3`, tách khỏi hội thoại cá nhân và TikTok thật. Nhật ký phản hồi có loại `simulation`. Không cần thêm thư viện mới.

Ví dụ một nhóm ba comment ở giây 5:

```json
{
  "version": 1,
  "name": "Ba bình luận đồng thời",
  "description": "Thử AI đọc comment của cùng một người",
  "users": [{"id": "an", "name": "Minh An", "comments": ["Xin chào!"]}],
  "options": {"auto_reply": true, "read_comment": true, "reply_interval": 3, "user_cooldown": 0},
  "events": [{"at": 5, "user": "an", "comments": ["Chào bạn!", "Bạn giới thiệu bản thân nhé.", "Mình là {name}."], "count": 3, "spacing": 0, "enabled": true}]
}
```
