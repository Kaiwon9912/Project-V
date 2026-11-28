# Ngữ cảnh theo thời gian và quản lý lịch sử

Mở **Cài đặt AI → Ngữ cảnh • Thời gian & lịch sử…**.

## Thời gian và ngân sách

- Mặc định múi giờ `Asia/Ho_Chi_Minh` (UTC+07:00), có thể chọn UTC hoặc Máy tính. Mục Máy tính sử dụng offset hiện tại của hệ điều hành, không phải cơ sở dữ liệu DST lịch sử.
- Mỗi câu hỏi đều có ngày giờ hiện tại và offset trong system prompt, lấy từ đồng hồ máy. Ứng dụng không tự đồng bộ hoặc sửa đồng hồ hệ điều hành.
- Lịch sử cũ/mới dùng SQLite CURRENT_TIMESTAMP là UTC. Khoảng ngày địa phương được đổi sang UTC trước khi truy vấn, rồi mốc từng tin được đổi về múi giờ cài đặt khi gửi AI/hiển thị.
- Điều chỉnh tổng ngân sách ký tự, số tin gần nhất, ngân sách lịch sử gần, số tin tối đa truy xuất theo thời gian. Bấm Lưu, áp dụng từ lượt nói tiếp theo và giữ cho lần mở sau ở `data/context-settings.json`.
- Đây là giới hạn ký tự, không phải token. Câu hiện tại và system prompt không bị cắt nếu riêng chúng đã vượt trần; log vẫn báo over_budget như trước.

## Hỏi lại lịch sử

Ứng dụng tự lọc thời gian trước khi gọi Ollama, không cần thêm một lượt model viết lại truy vấn. Nhận các câu hỏi về lịch sử như:

- “Ngày hôm qua tôi đã hỏi gì?” / “Hôm kia tôi đã nói gì?”
- “Ngày 15 tháng trước tôi đã nói gì?”
- “Ngày 01/10/2026 tôi đã hỏi gì?”
- “Ngày 2026-10-01 lúc 15 giờ tôi đã hỏi gì?” (cả giờ 15:00–16:00)
- “Ngày 01/10/2026 lúc 15:30 tôi đã hỏi gì?” (phút 15:30–15:31)
- “Tháng trước chúng ta đã trao đổi gì?”
- “Trong 3 ngày gần đây tôi đã hỏi gì?”

Ngày theo dạng ngày/tháng không có năm dùng năm hiện tại, được thể hiện ở nhãn khoảng truy xuất. Ngày không hợp lệ yêu cầu hỏi lại. Bộ nhận diện hiện là quy tắc cho các mẫu trên, không phải bộ hiểu mọi cách nói ngày giờ hoặc công cụ SQL tự do cho LLM; cách nói khác có thể chưa kích hoạt bộ lọc. Chưa hỗ trợ khoảng ngày tự do bằng lời nói dạng từ ngày A đến ngày B; dùng màn hình xem lịch sử để lọc khoảng tùy ý.

Câu hỏi “tôi/mình đã hỏi/nói gì” chỉ lấy các tin người dùng; câu hỏi trao đổi chung có thể lấy cả hai vai trò. Không bắt buộc nội dung tin cũ phải trùng từ khóa với câu hỏi về ngày. AI nhận mốc giờ, vai trò, ID, tổng số tin phù hợp và số tin thực được cung cấp. Nếu không có dữ liệu, hướng dẫn nói rõ không có; nếu bị giới hạn, hướng dẫn nói rõ đây là một phần và đề nghị thu hẹp khoảng hoặc tăng giới hạn. Không tự đưa tin ngày khác/bộ nhớ dài hạn vào kết quả lọc theo ngày. Tin dài có thể bị trích đoạn để giữ ngân sách. Lịch sử không lưu trong ứng dụng trước đây hoặc đã xóa không thể được suy ra.

Tab **Lịch sử & xóa** có bộ lọc từ ngày đến hết ngày, định dạng YYYY-MM-DD. Mỗi trang 100 tin, chọn một tin để xem đầy đủ nội dung. Bộ lọc này không gửi dữ liệu cho model.

## Xóa có xác nhận

Chọn một trong ba chế độ:

1. **Trong N giờ/ngày gần nhất**: xóa từ thời điểm hiện tại trừ N đến thời điểm mở hộp xác nhận.
2. **Cũ hơn N giờ/ngày**: xóa các tin trước mốc hiện tại trừ N.
3. **Xóa hết**: toàn bộ tin người dùng và AI trong bảng history.

N mặc định 1 và có thể đổi; đơn vị giờ/ngày và lựa chọn được lưu. Một ngày ở đây là 24 giờ. Bấm Xóa lịch sử để xem số tin và khoảng thời gian thực tế; bấm Không giữ nguyên dữ liệu. Hộp xác nhận mặc định chọn Không. Nếu AI đang xử lý lượt nói, ứng dụng yêu cầu dừng và chờ lượt đó kết thúc trước khi xóa. Không có lệnh LLM nào được phép xóa lịch sử mà bỏ qua xác nhận UI.

Khi xóa, chỉ mục FTS5 được cập nhật cùng transaction; màn hình hội thoại được nạp lại từ dữ liệu còn lại. Cơ chế khóa lượt nói ngăn câu trả lời đang sinh ghi lại lịch sử bị xóa ngay sau đó. Những câu mới bạn nói sau thao tác xóa vẫn được lưu bình thường.

**Không xóa** bộ nhớ dài hạn trong bảng memories, response_metrics, file model/VRMA hoặc file backup cũ (ví dụ conversation.sqlite3.before-fts.bak). Xóa lịch sử không đồng nghĩa xóa những điều đã yêu cầu ghi nhớ; bộ nhớ dài hạn có lệnh xóa riêng. Không có chức năng hoàn tác trong ứng dụng. Chức năng này xóa bản ghi logic, không cam kết xóa dữ liệu ở cấp pháp chứng khỏi SQLite/ổ đĩa.

## Kiểm chứng

37 unit tests đạt. Ca mới bao gồm đổi UTC+7 qua ranh giới ngày, ngày/tháng trước qua năm mới, giờ cụ thể, ngày sai, không có dữ liệu, trích một phần, giới hạn xóa, chỉ mục FTS5 và mô phỏng cả đồng ý/lắc đầu ở hộp xác nhận. GUI ngữ cảnh và lịch sử đã qua smoke test. Các thử nghiệm xóa chỉ dùng SQLite tạm; chưa xóa lịch sử thực của người dùng.

```powershell
.\env\Scripts\python.exe -m unittest test_context_time test_avatar_actions test_avatar test_chat_settings test_voice_settings test_audio_playback test_context test_voice test_recognition -q
```
