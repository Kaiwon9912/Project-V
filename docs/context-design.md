# Thiết kế ngữ cảnh local và nguồn tham khảo

Đã khảo sát ngày 2026-11-01. Đây là triển khai SQLite FTS5 có sẵn, áp dụng các mẫu quản lý ngữ cảnh đã được tài liệu hóa; không cài hoặc sao chép mã nguồn Mem0/LangMem.

| Nguồn chính | Ý tưởng liên quan | Quyết định cho ứng dụng này |
|---|---|---|
| [Mem0](https://github.com/mem0ai/mem0) | Lưu và truy xuất thông tin liên quan thay vì đưa toàn bộ hội thoại vào prompt; hệ thống có cả LLM và embedding | Tham khảo mô hình truy xuất; chưa dùng SDK vì ứng dụng cần tránh thêm bước suy luận/embedding trên đường phản hồi |
| [LangMem](https://github.com/langchain-ai/langmem), [core concepts](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/) | Bộ nhớ riêng, hồ sơ, truy xuất và xử lý bộ nhớ nền | Tách dữ liệu lưu đầy đủ khỏi ngữ cảnh gửi model. Chưa chạy bộ trích xuất/tóm tắt bằng LLM nền: có thể tranh GPU với Ollama/ZeroTTS |
| [LangGraph memory](https://docs.langchain.com/oss/python/concepts/memory) | Lịch sử ngắn hạn có giới hạn, lưu bền vững và bộ nhớ dài hạn riêng | Giữ các lượt gần nhất, truy xuất lịch sử cũ theo câu hỏi |
| [SQLite FTS5](https://www.sqlite.org/fts5.html) | Index full-text, xếp hạng BM25, snippet, external-content tables và trigger đồng bộ | Dùng trực tiếp SQLite tích hợp Python, không thêm server hoặc mô hình |
| [Ollama chat](https://docs.ollama.com/api/chat) | keep_alive và số đo prompt_eval_count, prompt_eval_duration | Giữ model 15 phút; ghi số token và thời gian thực vào response_metrics |

## Luồng mới

1. Lưu tin nhắn người dùng hoặc bình luận đang xử lý trong SQLite.
2. Giữ tối đa 6 tin trước đó (3 lượt khi hội thoại xen kẽ), khoảng 2.400 ký tự. Tin dài được đánh dấu trích đoạn. Câu hiện tại được giữ nguyên, không gửi lặp lại.
3. Nạp tối đa 3 ghi nhớ mới nhất để giữ sở thích trong câu hỏi chung; thêm tối đa 4 kết quả bộ nhớ liên quan, khử trùng lặp. Tổng phần bộ nhớ tối đa 1.000 ký tự.
4. FTS5/BM25 tìm tối đa 3 trích đoạn lịch sử nằm ngoài cửa sổ gần đây, tổng khoảng 1.400 ký tự. Có nhãn người nói và thời điểm. Bỏ các từ đệm tiếng Việt phổ biến, hỗ trợ tìm không dấu và biến thể d/đ ở đầu từ.
5. Tổng nội dung messages mặc định tối đa 6.000 ký tự, gồm hướng dẫn hệ thống và câu hiện tại. Không gọi LLM để tóm tắt, viết lại truy vấn hoặc trích xuất bộ nhớ trước khi phản hồi. Nếu riêng câu hiện tại + hướng dẫn vượt trần, vẫn giữ nguyên và báo over_budget trong log.
6. Ngừng tạo phản hồi cho câu đã lỗi thời nếu người dùng đang nói hoặc có câu mới trong hàng đợi.

`recent()` giữ hành vi cũ để giao diện hiển thị lịch sử. `build_context()` là đường duy nhất dựng đầu vào trả lời trong main.py. Toàn bộ hội thoại vẫn lưu, không bị xóa khi rút gọn prompt.

## Lưu trữ và tương thích

- Giữ nguyên bảng history/memories cũ. Tự thêm index FTS5 và trigger; rebuild chỉ lần migration đầu tiên, không quét toàn bộ lịch sử mỗi câu hỏi.
- Trước migration với lịch sử không rỗng, tự backup nhất quán bằng SQLite backup API thành `conversation.sqlite3.before-fts.bak` (một lần).
- Dùng WAL. Connection được sở hữu bởi luồng engine, không chia sẻ connection với Tk.
- Bảng response_metrics lưu context_chars, context_build_ms, first_token_ms, prompt_tokens, prompt_eval_ms, interrupted. Không chép nội dung hội thoại vào bảng đo.
- `first_token_ms` tính từ ngay trước lời gọi chat đến content đầu tiên; không bao gồm STT, tổng hợp hoặc phát âm thanh. Không đồng nghĩa thời gian đến âm thanh đầu tiên.
- `xóa bộ nhớ` xóa bảng ghi nhớ và index liên quan; lịch sử giữ lại nên thông tin cũ vẫn có thể xuất hiện khi tìm lịch sử. Đây không phải lệnh xóa toàn bộ dữ liệu cá nhân.

## Đo lường có thể lặp lại

```powershell
.\env\Scripts\python.exe -m unittest test_context test_voice test_recognition -v
.\env\Scripts\python.exe benchmark_context.py
.\env\Scripts\python.exe benchmark_context.py --ollama
```

Benchmark dùng 10.003 tin nhắn giả lập, 40 ghi nhớ, không gửi hội thoại thật. Baseline tái hiện cách cũ (24 tin, tối đa 16.000 ký tự lịch sử + 4.000 ký tự bộ nhớ). Đo 100 lần dựng ngữ cảnh. Bài thử tìm lại dữ kiện dự án Sao Mai nằm ngoài cửa sổ gần đây. Đây là bài đo kỹ thuật và một ca truy xuất, không phải bộ đánh giá chất lượng ghi nhớ tổng quát.

Đo Ollama gồm warm-up, một lượt baseline rồi một lượt tối ưu, mỗi lượt giới hạn 32 token đầu ra. Cache, thứ tự chạy, độ dài prompt và tải GPU ảnh hưởng kết quả; không dùng hai mẫu này để cam kết độ trễ. Cả hai lượt dùng cùng chế độ reasoning: mặc định tắt khi model báo capability thinking. Với model không có capability này hoặc server không trả capability, giữ mặc định model. Kiểm tra capability chỉ diễn ra một lần khi khởi động app; OLLAMA_THINK=true bật reasoning lại. Tắt reasoning có thể giảm chất lượng với câu hỏi cần suy luận phức tạp.

## Giới hạn và cấu hình

- 6.000 là ký tự, không phải token: tiếng Việt có tỷ lệ ký tự/token khác tiếng Anh; giới hạn context thực của Ollama vẫn áp dụng.
- Truy xuất từ khóa chưa hiểu từ đồng nghĩa hoặc tham chiếu xa không có từ khóa. Chưa có embedding, tự tóm tắt hay trích xuất sở thích tự động.
- Ghi nhớ mâu thuẫn vẫn có thể cùng tồn tại. Phần prompt yêu cầu ưu tiên thông tin mới, chưa có hợp nhất hồ sơ theo trường.
- Các mẩu dài có thể bị rút gọn; dữ liệu gốc vẫn trong SQLite. Không đảm bảo mọi chi tiết cũ đều được truy xuất đúng.
- Giảm ngữ cảnh chủ yếu giảm công việc đọc prompt. STT, tốc độ sinh token, tổng hợp giọng nói và GPU vẫn chi phối độ trễ tổng thể.

```powershell
$env:CONTEXT_MAX_CHARS = '6000' # Tối thiểu 1000; giảm có thể làm mất ngữ cảnh cần thiết
```


## Kết quả đo tại máy, 2026-11-01

Model `gemma4:e4b`, cả baseline và bản tối ưu dùng `think=false`, warm-up trước khi đo; dữ liệu benchmark giả lập như trên.

| Chỉ số | Cách cũ | Cách mới |
|---|---:|---:|
| Ký tự nội dung gửi AI | 17.947 | 4.018 |
| Token prompt do Ollama báo | 3.973 | 1.126 |
| Đến content đầu tiên | 802,8 ms | 288,6 ms |
| Đọc prompt | 754,4 ms | 241,4 ms |

Giảm 77,6% ký tự và 71,7% token trong ca thử này. Dựng context p50 0,34 ms, p95 0,572 ms (100 lần). Dữ kiện cũ về dự án Sao Mai vẫn được truy xuất. Hai số đo Ollama chỉ là một quan sát cho mỗi cách, không chứng minh độ trễ ổn định hay chất lượng trả lời ngoài bài thử. Không bao gồm TTS hoặc phát âm thanh.

Một lượt đo trước đó để model tự dùng reasoning không có content trong giới hạn 32 token, nên không có số TTFT hợp lệ; không dùng lượt đó để kết luận tốc độ.

Bật lại reasoning nếu cần:

```powershell
$env:OLLAMA_THINK = 'true'
```
