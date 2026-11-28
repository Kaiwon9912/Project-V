# Log phản hồi và thống kê

App chính có tab **Log phản hồi & thống kê** cạnh **Hội thoại**. Tự cập nhật sau mỗi lượt; chọn dòng để xem input, output sinh ra, phần đã đọc xong và các số đo chi tiết. Bộ lọc: 1 giờ, 24 giờ, 7 ngày hoặc tất cả; so sánh 10/20/50 lượt mới nhất với các lượt cũ trong phạm vi.

## File độc lập

`data/telemetry/responses.jsonl` là file UTF-8, mỗi dòng là một lượt, chỉ nối thêm. Có nút **Mở file log**. File không thuộc cơ sở dữ liệu hội thoại, không tự xóa khi xóa bộ nhớ/lịch sử và không bị tạo lại khi khởi động. Giữ lại thư mục `data/telemetry` khi thay code hoặc chuyển app sang nơi khác. Có thể đọc bằng trình soạn thảo hoặc công cụ JSONL ngay cả khi giao diện app đổi. Không thể bảo toàn nếu chính file/thư mục này bị xóa hoặc bị công cụ triển khai ghi đè.

Mỗi dòng có `schema:1`, ID lượt, ID phiên, thời gian UTC, mã băm bản code, model, thiết bị voice, trạng thái, input/output và số đo. Giao diện hiển thị giờ máy. Mã bản được băm từ các file lõi; dùng để đối chiếu các lần thay code, không phải Git commit hay mã toàn bộ môi trường/model. Dòng lỗi hoặc phiên bản schema chưa hỗ trợ được bỏ qua khi đọc và báo số lượng; ghi tiếp sau đuôi file bị ghi dở không làm mất dòng mới.

Log bắt đầu thu từ bản cập nhật này, không ghép đoán input/output từ các response_metrics cũ. Câu AI chủ động có loại `proactive`; input của nó là lời nhắc nội bộ, không phải câu người dùng nói. Lượt lỗi/ngắt cũng lưu nhưng không dùng trong so sánh trung bình.

## Ý nghĩa thời gian

- `total_ms`: từ lúc bắt đầu xử lý tin nhắn/bình luận đã nhận đến kết thúc lượt, gồm chuẩn bị ngữ cảnh, gọi model, tổng hợp và phát giọng.
- `first_token_ms`: từ lúc bắt đầu gọi chat đến token nội dung đầu, có thể gồm thẻ biểu cảm/hành động, chưa chắc là chữ có thể đọc.
- `first_audio_ms`: từ đầu xử lý text đến khi output stream bắt đầu phát. Chỉ là mốc stream, không phải phép đo âm thanh tại loa; còn độ trễ thiết bị.
- `speech_wall_ms`: tổng thời gian trong các lần tổng hợp + phát âm thanh, gồm đợi buffer và đọc giọng. Không phải thời gian TTS thuần.
- `prompt_eval_ms`, `eval_ms`, `load_ms`, số token prompt/output: do Ollama trả trong sự kiện cuối. Thiếu sự kiện cuối thì để trống, không đoán số liệu. Thời gian sinh trên server khác tổng thời gian stream bên app vì app phát từng câu trong lúc đọc stream.

Output sinh ra giữ nguyên thẻ hành động. Output đã đọc chỉ gồm các đoạn phát hoàn tất; nếu bị ngắt giữa đoạn thì đoạn đó có thể đã nghe một phần nhưng không được tính là đã đọc xong.

## Tổng quan

Thống kê đọc tối đa 5.000 lượt mới nhất trong phạm vi; bảng hiện 300 dòng gần nhất. So sánh chỉ gồm lượt hoàn tất có token đầu, cùng model với lượt hoàn tất mới nhất. Trung bình tổng thời gian dài hơn có thể chỉ do câu trả lời dài hơn. Xu hướng tăng/giảm là hồi quy tuyến tính theo thứ tự các lượt gần nhất, không đảm bảo mọi lượt đều tăng/giảm.

Phần **Nguyên nhân có thể liên quan** đối chiếu token prompt, độ dài output, thời gian giọng, nạp model và thời gian inference do server cung cấp. Đây là tương quan từ các số đo, không khẳng định quan hệ nhân quả. Không có bằng chứng thì báo chưa đủ dữ liệu; không đoán lỗi GPU, CPU hay mạng. Log không làm tăng input cho Llama và không dùng Llama để phân tích thống kê.
