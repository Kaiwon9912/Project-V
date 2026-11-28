# Tương tác và bộ nhớ


Mở **Tương tác & bộ nhớ** ở thanh bên, hoặc từ **Vai trò & model**. Tất cả tùy chọn được lưu trong `data/interaction-settings.json`.


## AI nhớ gì về bạn

Tab **AI nhớ gì về bạn** hiển thị các thông tin bạn đã yêu cầu ghi nhớ bằng “nhớ rằng …” hoặc thêm bằng giao diện. Chọn dòng để sửa hoặc quên; xóa có xác nhận. Thêm mới dùng nội dung ô nhập, không ghi đè dòng đang chọn. Các thay đổi cập nhật cả chỉ mục tìm kiếm và áp dụng cho lượt tiếp theo.

Không tự suy diễn thành bộ nhớ dài hạn. Sửa bộ nhớ không thay đổi câu đã nói trong lịch sử. Xóa lịch sử riêng ở **Ngữ cảnh & lịch sử**. Để sửa bộ nhớ trong khi AI đang trả lời, bấm Dừng AI và chờ hết lượt.

## Nhắc lại cuộc trò chuyện cũ

Ví dụ: “Hôm qua anh đã hỏi gì?”, “Ngày 15 tháng trước tôi đã nói gì?”. Lịch sử được lọc local theo múi giờ, giới hạn số tin và ngân sách ngữ cảnh hiện tại. AI được yêu cầu nêu ngày giờ nguồn, phân biệt người dùng/AI và không bịa phần bị thiếu.

Bấm **Nguồn lịch sử** trên hội thoại để xem nguyên văn các tin được truy xuất cho phản hồi gần nhất, kèm mã tin và giờ. Nguồn là dữ liệu cung cấp cho model, không bảo đảm model đã sử dụng từng tin. Khi dữ liệu nhiều, dùng bộ lọc ngày và phân trang trong **Ngữ cảnh & lịch sử** để xem đầy đủ. Không có nguồn phù hợp thì AI không nên khẳng định nhớ sự kiện.

## Chủ động vừa đủ

Mặc định **tắt**. Khi bật, AI chỉ hỏi tiếp sau khi bạn đã trò chuyện trong phiên này. Mặc định chờ 120 giây, cách các lần ít nhất 600 giây, không làm phiền từ 22h đến 8h theo múi giờ Ngữ cảnh.

Mỗi lần chủ động chỉ hỏi một lượt rồi chờ bạn trả lời, không lặp vô hạn. Không gọi Llama để kiểm tra im lặng; chỉ gọi khi đủ điều kiện. Không tự hỏi tiếp khi TikTok hoặc giả lập đang hoạt động. Có nút tạm ngừng đến lượt nói tiếp; lệnh “im lặng” và nút Dừng AI cũng ngăn chủ động cho đến khi bạn nhập tin nhắn tiếp. Không tự bật lại sau giờ yên lặng nếu đã hỏi và chưa có trả lời. Giờ bắt đầu bằng giờ kết thúc nghĩa là không đặt khoảng yên lặng.

Lời nhắc nội bộ không được ghi thành lời người dùng; câu AI thực sự đọc được lưu như phản hồi thông thường.

## Phối hợp thoại, biểu cảm, động tác

Llama có thể trả `(Happy, Bắn tim) Em yêu anh. (Relaxed, Neutral) Anh muốn nghe tiếp không?`. Thẻ không đi vào TTS. Cue được phát khi luồng âm thanh đã mở và bắt đầu phát đoạn tương ứng, thay vì lúc model vừa sinh thẻ. Clip đã tải được cache trong Avatar; lần tải clip đầu tiên có thể trễ hơn giọng.

Thẻ mới thay động tác cũ bằng chuyển mềm; hết lượt thoại hoặc ngắt lời sẽ hủy động tác đang chạy/đang tải, xóa hàng đợi và đưa nét mặt về Neutral. Lipsync vẫn theo biên độ audio thực tế. Không ép ZeroTTS đổi voice/seed giữa các biểu cảm; phần này đồng bộ biểu cảm và chuyển động, chưa phải điều khiển ngữ điệu cảm xúc hay lipsync theo âm vị.

## Kiểm tra

Các test dùng mô phỏng để kiểm tra giờ yên lặng/cooldown/chỉ hỏi một lần, lưu cài đặt, sửa/xóa bộ nhớ và chỉ mục, nguồn theo ngày/role và thời điểm cue phát audio. Browser test kiểm tra VRMA, hết thoại và hủy động tác. Cần thử thêm giọng phát thực tế để đánh giá độ tự nhiên.
