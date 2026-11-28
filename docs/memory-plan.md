# M8 · Bộ nhớ ngắn hạn và dài hạn cho AI VTuber (kế hoạch cho AI Agent)

Lập ngày 17/11/2026. Tài liệu này là bản giao việc: agent làm lần lượt từng mốc M8.1 → M8.6, mỗi mốc có tệp cần sửa, kiểm thử và tiêu chí xong.

Mục tiêu: nhân vật nhớ được chuyện vừa nói và chuyện các buổi trước (kiểu Neuro-sama), không hỏi lại câu đã hỏi, không lặp câu cảm thán, không nhắc một ngữ cảnh quá nhiều lần. Người điều hành xem và xóa được mọi thứ đang được nhớ.

Quyết định đã chốt với người điều hành (17/11/2026):

- **Không nhớ dài hạn về từng người xem.** Bộ nhớ dài hạn chỉ có ba phạm vi: nhân vật, phòng, buổi live. Không lưu tên, ID hay dữ kiện gắn với một người xem qua các buổi.
- **Tự lưu.** Dữ kiện mới dùng được ngay, người điều hành xóa sau nếu sai.
- **Có embedding ngay trong M8**, tìm theo nghĩa kết hợp với BM25.

## 1. Hiện trạng và nguyên nhân lặp

| Thành phần | Hiện có | Thiếu |
|---|---|---|
| `live_context.LiveContextWindow` | 4 cặp hỏi–đáp đã phát, 5 lời chủ động trong 10 phút, chỉ ở RAM | Mọi cơ chế chống lặp (`avoid_openers`, `already_asked`, `may_ask`) đọc từ chính cửa sổ này. Cặp thứ 5 rơi ra là AI quên mình đã hỏi gì, đã cảm thán gì. |
| `live_director.context()` | `topic`, `recent`, `recent_ai_lines`, `avoid_openers` (3 từ đầu), `already_asked` (4 câu) | Không đếm cảm thán giữa câu, không đếm số lần nhắc một chủ đề, không so độ giống với lời cũ. |
| `live_store` | Hồ sơ người xem opt-in (HMAC), sở thích trong danh sách 7 chủ đề, hết hạn | Không nhớ buổi live trước, không nhớ điều nhân vật tự nói về mình, không có dữ kiện tự do. |
| `conversation.Memory` | FTS5/BM25 cho trò chuyện riêng | Đường director LIVE dùng `Memory(':memory:')`, không dùng tới. |
| `control.html` | Bảng "Bộ nhớ ngắn hạn" (xóa từng cặp, xóa hết), "Bộ nhớ người xem" | Không có bảng bộ nhớ dài hạn, không thấy danh sách chống lặp. |

Nguyên nhân gốc: **bộ nhớ chống lặp và bộ nhớ ngữ cảnh là một**, và cả hai chỉ dài 4 cặp. Phải tách: ngữ cảnh gửi model giữ nhỏ (M7 đã chứng minh cửa sổ lớn làm model trôi về chủ đề cũ), còn sổ chống lặp phải dài cả buổi.

## 2. Kiến trúc

```text
                 ┌──────────── gửi model mỗi lượt ────────────┐
Tầng 0  Cửa sổ làm việc    4 cặp gần nhất (giữ nguyên LiveContextWindow)
Tầng 1  Sổ lời đã nói      mọi lời AI đã phát trong buổi → chỉ sinh ra danh sách "tránh"
Tầng 2  Ghi chú buổi       tóm tắt các cặp đã rơi khỏi cửa sổ → chỉ đưa vào khi liên quan
Tầng 3  Bộ nhớ dài hạn     SQLite + FTS5 + embedding: nhân vật, phòng, buổi live
                 └── tối đa 2 mục truy xuất, ≤ 300 ký tự ──┘
```

Tầng 1–2 là ngắn hạn (theo buổi). Tầng 3 là dài hạn (qua các buổi). Module mới `live_memory.py` chứa tầng 1–3; `LiveContextWindow` không đổi hành vi.

Ràng buộc bắt buộc:

- Không thêm lời gọi model sinh văn bản trên đường trả lời. Chống lặp và truy xuất chạy bằng mã thuần (regex, tập từ, BM25) cộng embedding có hạn chờ (mục 6): quá hạn thì bỏ phần embedding, không bao giờ làm chậm lời đáp. LLM chỉ dùng ở nền: khi phòng yên bậc cao, hoặc sau khi kết thúc buổi.
- Chỉ ghi từ lời **đã phát thành tiếng** (điểm ghi duy nhất: `LiveDirector.delivered`). Lời bị cắt chỉ ghi phần đã phát.
- Bộ nhớ truy xuất là dữ liệu không tin cậy trong prompt, giống `recent`. Lọc nội dung khi ghi (dùng bộ lọc sẵn có), không lưu câu dạng mệnh lệnh, số điện thoại, địa chỉ, link.
- Giả lập dùng kho riêng (`:memory:` hoặc tệp riêng), không bao giờ ghi vào kho LIVE thật.
- Không có gì gắn với một người xem được ghi vào tầng 3. Tên người xem chỉ tồn tại trong tầng 0–2 và bị xóa khi buổi kết thúc. Bộ lọc khi ghi tầng 3 loại mọi câu chứa tên người xem của buổi.

## 3. Tầng 1 · Sổ lời đã nói và bộ chống lặp (`SpokenLedger`, `RepeatGuard`)

Mỗi lời AI đã phát thành một bản ghi: `at`, `kind` (comment/idle/greet/thanks), `text`, `opener` (3 từ đầu), `closing_question`, `interjections`, `terms` (từ khóa qua `live_context.terms`), `shingles` (bộ 3 từ liên tiếp đã chuẩn hóa không dấu). Giữ 300 bản ghi gần nhất của buổi; lưu kèm vào SQLite để mất kết nối hoặc khởi động lại cùng phòng vẫn còn.

Bốn bộ đếm, tất cả có ngưỡng chỉnh được:

| Vấn đề | Phát hiện | Mặc định | Tác động |
|---|---|---|---|
| Hỏi lại câu cũ | Jaccard trên tập từ của câu hỏi cuối ≥ 0,6 so với mọi câu đã hỏi trong buổi; khi có embedding thì thêm cosine ≥ 0,85 để bắt câu diễn đạt lại bằng từ khác | Cấm hỏi lại trong 20 phút; với cùng một người xem thì cả buổi | `already_asked` lấy từ sổ (8 câu giống nhất với ngữ cảnh hiện tại, không phải 4 câu mới nhất). Sau khi model trả về: nếu câu hỏi cuối trùng thì cắt bằng `strip_closing_question`. |
| Lặp cảm thán, câu mở | Từ điển cảm thán tiếng Việt trong `data/live-content/interjections.json` (Ôi, Trời ơi, Oa, Hihi, Ui, Chà, Á…) cộng 2–3 từ đầu và cụm đuôi (nha, nè, đó nha) | Một cụm tối đa 2 lần trong 10 lời gần nhất | Đưa vào `avoid_phrases`. Hậu kiểm: nếu lời mới vẫn mở bằng cụm bị cấm thì bỏ cụm đó khỏi đầu câu (xử lý chuỗi, không gọi lại model). |
| Nhắc một chủ đề quá nhiều | Đếm từ khóa nội dung xuất hiện trong các lời AI; chủ đề = cụm từ khóa trùng nhau | Bão hòa khi có mặt trong 3/6 lời gần nhất hoặc 6 lần trong 10 phút; nghỉ 5 phút | Đưa vào `saturated_topics` với chỉ dẫn "chỉ nhắc khi bình luận mới hỏi trực tiếp". Planner (`live_proactive`) không chọn callback/story về chủ đề đang nghỉ. Người xem tự hỏi về chủ đề đó thì vẫn trả lời, không tính là vi phạm. |
| Lời gần giống lời cũ | Độ trùng shingle ≥ 0,7 với một lời trong 50 lời gần nhất | — | Lời đáp bình luận: thử lại một lần (đường retry nhiệt độ thấp sẵn có trong `plan_live_reply`) kèm câu cũ trong `do_not_repeat`. Lời chủ động: bỏ, lấy brief khác trong túi. |

Thay đổi prompt (`main.LIVE_INSTRUCTION`): thêm mô tả `avoid_phrases`, `saturated_topics`, `do_not_repeat`; bỏ `avoid_openers` cũ (gộp vào `avoid_phrases`). Giữ JSON ngữ cảnh dưới 2.000 ký tự.

## 4. Tầng 2 · Ghi chú buổi (`SessionNotes`)

Khi một cặp rơi khỏi cửa sổ 4 cặp, nó vào hàng chờ ghi chú. Ghi chú là các dòng ngắn có loại:

- `said`: điều đã bàn ("đã kể chuyện thua 2048 lúc 20:14").
- `viewer`: ai nói gì trong buổi này ("Bảo nói đang ôn thi"). Loại này chỉ sống trong buổi, không bao giờ được hợp nhất sang tầng 3 và bị xóa ở `_end_session`.
- `loop`: việc đang dở ("hứa hát cuối buổi", câu hỏi AI hỏi chưa ai đáp).
- `joke`: trò đùa chung của phòng.

Cách tạo: bước 1 luôn chạy, không LLM: cắt câu hỏi + câu đáp đầu thành một dòng `said`. Bước 2 khi phòng yên bậc ≥ 2 và túi lời chủ động đã đầy: worker nền của `LiveReplyAhead` gọi model gộp 8 dòng thô thành ≤ 3 dòng có loại (JSON schema, `num_predict` 200). Lỗi hoặc quá hạn thì giữ dòng thô.

Đưa vào prompt: **không** đưa cả bản ghi chú. Mỗi lượt chấm điểm ghi chú theo từ khóa bình luận hiện tại; chỉ dòng vượt ngưỡng mới vào trường `memory` (xem mục 6). Giới hạn 60 ghi chú mỗi buổi.

## 5. Tầng 3 · Bộ nhớ dài hạn (`LongTermMemory`)

Tệp `data/live-memory.sqlite3` (WAL, đã nằm trong `.gitignore` nhờ mẫu `/data/*.sqlite3*`). Dùng lại `normalized` và `STOP` của `conversation.py` cho FTS5.

```sql
CREATE TABLE memory_items (
  id INTEGER PRIMARY KEY,
  scope TEXT NOT NULL,          -- self | room | episode
  kind TEXT NOT NULL,           -- fact | preference | joke | promise | summary
  text TEXT NOT NULL,           -- ≤ 200 ký tự
  keywords TEXT NOT NULL,
  status TEXT NOT NULL,         -- active | pending (chỉ khi review_mode = review)
  embedding BLOB,               -- float32, NULL khi chưa tính
  embed_model TEXT,             -- đổi model thì tính lại ở nền
  pinned INTEGER NOT NULL DEFAULT 0,
  importance REAL NOT NULL DEFAULT 0.5,
  source_session TEXT, created_ms INTEGER, updated_ms INTEGER,
  last_used_ms INTEGER, use_count INTEGER NOT NULL DEFAULT 0, expires_ms INTEGER
);
CREATE VIRTUAL TABLE memory_fts USING fts5(text, keywords, content='memory_items', content_rowid='id');
CREATE TABLE spoken_ledger (session_id TEXT, at_ms INTEGER, kind TEXT, text TEXT, meta_json TEXT);
```

| Phạm vi | Nội dung | Nguồn ghi | Ví dụ |
|---|---|---|---|
| `self` | Điều nhân vật tự nói về mình, để nhất quán | Lời AI đã phát có mẫu ngôi thứ nhất (tên nhân vật + thích/ghét/sợ/từng/đang) | "Miu sợ game kinh dị nhưng vẫn chơi" |
| `room` | Trò đùa chung, lời hứa với phòng | Ghi chú `joke`, `loop` còn hiệu lực cuối buổi | "phòng gọi nước 2048 sai là 'nước Miu'" |
| `episode` | Tóm tắt mỗi buổi | Chạy một lần sau khi buổi kết thúc | "16/11: 42 phút, bàn game giải đố, poll trà sữa thắng 12–5" |

Hợp nhất (consolidation), chạy ở `_end_session` trên thread nền, không chặn giao diện:

1. Gom ghi chú buổi + sổ lời đã nói → một lời gọi model tạo tóm tắt `episode` (≤ 3 câu) và danh sách ứng viên dữ kiện. Không có model thì dùng tóm tắt trích xuất (3 chủ đề nhiều lượt nhất, kết quả poll/quiz).
2. Mỗi ứng viên phải có bằng chứng: ít nhất 2 từ khóa xuất hiện trong lời AI đã phát (`self`) hoặc trong ghi chú `joke`/`loop` (`room`). Không có bằng chứng thì bỏ. Ứng viên chứa tên một người xem của buổi cũng bị bỏ.
3. Trùng với mục cũ (Jaccard từ khóa ≥ 0,6 hoặc cosine embedding ≥ 0,88): cập nhật mục cũ, mục mới thắng khi mâu thuẫn. Không tạo bản sao.
4. Theo cài đặt `review_mode`: `auto` (mặc định) → `active`, dùng được ngay; `review` → `pending`, chờ người điều hành duyệt. Vì tự lưu là mặc định, tab Bộ nhớ đánh dấu "mới" các mục tạo từ buổi gần nhất để người điều hành rà nhanh.
5. Tính embedding cho mục mới hoặc mục vừa sửa (ở nền, theo lô).
6. Dọn: mục không ghim, không dùng quá `retention_days` (mặc định 60) thì xóa; `episode` giữ 30 buổi gần nhất; trần `max_items` 500, vượt thì xóa mục điểm thấp nhất.

Đã làm ở M8.4 (18/11/2026): `long_memory.consolidate`, `main.summarize_session`. Bằng chứng nay là 2 từ chung có dấu với một lời đã phát (ít nhất 1 từ nội dung, cùng phủ định); trùng mục dùng cosine 0,80; câu trích xuất không ghi đè mục đã có; mục ghim không bị sửa hay dọn. Chi tiết và số đo ở mục M8.4 của `AGENT_PROGRESS.md`.

Hồ sơ người xem của M3 (`live_store`, `!memory on`, 7 chủ đề) giữ nguyên, hoạt động độc lập và **không** nối vào kho mới. Kho mới không có cột nào chứa ID người xem.

### Embedding

- Model chạy qua Ollama (`client.embed`), tên đặt ở cài đặt `embed_model`. Đề xuất `bge-m3` (đa ngôn ngữ, có tiếng Việt, vector 1.024 chiều). Máy hiện chỉ có `gemma4:e4b`, `qwen2.5vl:7b` và model `linh-local`, nên người điều hành cần chạy `ollama pull bge-m3` một lần; agent không tự tải. Trước khi chốt, agent kiểm tra tài liệu Ollama hiện hành về API embed và danh sách model, vì tên model và tham số có thể đã đổi.
- Lưu vector float32 trong cột `embedding`. Tìm kiếm là cosine vét cạn bằng NumPy (đã có trong `env`): 500 mục × 1.024 chiều dưới 1 ms, không cần thư viện vector.
- Tính ở đâu: vector của mục nhớ và của lời AI đã phát tính **sau khi nói**, ở nền. Vector truy vấn tính ngay khi bình luận được chọn, song song với việc dựng prompt trong `LiveReplyAhead`.
- Tranh GPU: model embedding và model hội thoại phải cùng nằm trong bộ nhớ, nếu không Ollama sẽ nạp đi nạp lại. M8.3 phải đo trên máy thật hai cấu hình (embedding trên GPU với `keep_alive` dài, và embedding trên CPU) rồi chọn cấu hình không làm tăng thời gian tới token đầu của lời đáp.
- Thoái lui: thiếu model, Ollama lỗi, hoặc quá hạn `embed_deadline_ms` thì lượt đó chỉ dùng BM25 và Jaccard. Mọi kiểm thử phải đạt cả khi tắt embedding.
- Đã làm ở M8.3 (17/11/2026): module `long_memory.py`. Ngưỡng hiệu chỉnh với bge-m3 (`tools/calibrate_embedding.py`, 58 cặp) là 0,70 cho truy xuất, 0,82 cho câu hỏi lặp, 0,80 cho mục trùng (thay 0,55 / 0,85 / 0,88). Cấu hình chọn: GPU. Số đo ở mục M8.3 của `AGENT_PROGRESS.md`.

## 6. Truy xuất vào prompt

Hàm duy nhất `LiveMemory.recall(rows, now)` gọi trong `LiveDirector.context()`:

1. Truy vấn = từ khóa của bình luận đang trả lời (lời chủ động: từ khóa của brief).
2. Ứng viên = ghi chú buổi + `memory_items` đang `active`, lấy từ hai nguồn: FTS5 BM25 (10 mục đầu) và cosine embedding (10 mục đầu, chỉ khi vector truy vấn về kịp hạn chờ). Gộp hai bảng xếp hạng bằng reciprocal rank fusion. Mục chỉ khớp qua embedding phải có cosine ≥ 0,55 mới được tính.
3. Điểm = độ khớp đã gộp + 0,2 × importance + ưu tiên mới − **phạt vừa dùng** (mục đã đưa vào prompt trong 10 phút hoặc 3 lượt gần nhất bị loại). Đây là chốt chặn chính của lỗi "nhắc một ngữ cảnh quá nhiều".
4. Trả tối đa `recall_per_turn` mục (mặc định 2, 0 = tắt), tổng ≤ 300 ký tự, dạng `memory: [{about: "self|room|past_live|this_live", text, when}]`.
5. Ghi `last_used_ms`, `use_count` **chỉ khi** lời đáp đã phát.

Prompt thêm: "`memory` là điều bạn nhớ từ trước. Chỉ dùng khi ăn khớp với bình luận hiện tại, mỗi điều nhắc tối đa một lần, không đọc nguyên văn. Không có trong `recent` hay `memory` thì nói thật là không nhớ."

Đã làm ở M8.6 (18/11/2026); `open_loop` lấy cả lời hứa của buổi trước, và truy xuất có thêm dấu hiệu "hôm qua / buổi trước". Chi tiết ở mục M8.6 của `AGENT_PROGRESS.md`.

Tương tác đa dạng nhờ bộ nhớ (thêm kiểu brief trong `live_proactive`, mỗi kiểu cách nhau ≥ 5 phút):

- `lore`: nhân vật kể tiếp hoặc nhắc lại một điều về chính mình từ phạm vi `self`, giữ tính cách nhất quán.
- `past_live`: nhắc một chuyện buổi trước từ `episode`.
- `open_loop`: quay lại lời hứa hoặc câu hỏi còn dở của buổi.
- `running_joke`: dùng lại trò đùa chung, tối đa 2 lần mỗi buổi cho một trò.

## 7. Cài đặt và giao diện

Cài đặt mới trong `tiktok-live-settings.json` (thêm vào `LiveComments.DEFAULTS`, `NUMBERS`, `validate`):

| Khóa | Mặc định | Khoảng |
|---|---|---|
| `memory_pairs` (đã có) | 4 | 1–8 |
| `long_memory` | bật | bật/tắt toàn bộ tầng 3 |
| `review_mode` | `auto` | `auto` / `review` |
| `recall_per_turn` | 2 | 0–3 |
| `embedding` | bật | bật/tắt tìm theo nghĩa |
| `embed_model` | `bge-m3` | tên model Ollama; trống = tắt |
| `embed_deadline_ms` | 150 | 50–1000 |
| `question_cooldown_min` | 20 | 5–120 |
| `phrase_limit` | 2 | 1–5 (số lần một cảm thán trong 10 lời) |
| `topic_limit` | 3 | 2–6 (số lời trong 6 lời gần nhất) |
| `topic_rest_min` | 5 | 1–30 |
| `retention_days` | 60 | 7–365 |
| `max_items` | 500 | 50–5000 |

Giao diện: tab mới **Bộ nhớ** trong `avatar_web/control.html` (+ `control.mjs`, `control.css`), chuyển thẻ "Bộ nhớ ngắn hạn" hiện có vào đây. Thẻ "Bộ nhớ người xem" của M3 giữ nguyên chỗ cũ. Đầu tab có dòng trạng thái embedding: model, số mục đã có vector, số lượt gần đây phải thoái lui về BM25.

- **Ngắn hạn** (cập nhật qua SSE `/api/live/events`, thêm khóa `guard` và `notes` vào `LiveDirector.snapshot()`):
  - Cặp hỏi–đáp đang trong cửa sổ (đã có).
  - Câu đã hỏi: danh sách, thời gian còn cấm, nút xóa từng câu.
  - Cảm thán và câu mở: cụm, số lần trong 10 lời, cụm nào đang bị cấm.
  - Chủ đề: số lần nhắc, trạng thái bão hòa, thời gian nghỉ còn lại, nút "cho nhắc lại".
  - Ghi chú buổi: từng dòng có loại, nút xóa.
  - Nút **Xóa toàn bộ ngắn hạn** (xóa cả sổ lời đã nói của buổi).
- **Dài hạn** (tải theo yêu cầu, có ô tìm kiếm và lọc theo phạm vi Nhân vật / Phòng / Buổi live / Mới từ buổi gần nhất; thêm lọc Chờ duyệt khi `review_mode` là `review`):
  - Mỗi mục: nội dung, nguồn buổi, ngày tạo, lần dùng gần nhất, số lần dùng.
  - Thao tác: sửa nội dung, ghim, duyệt, xóa; chọn nhiều để xóa; **Xóa theo phạm vi**; **Xóa toàn bộ dài hạn** (hỏi xác nhận hai bước); xuất JSON.
  - Thêm tay một mục `self` hoặc `room` (người điều hành viết lore cho nhân vật).

API (theo mẫu sẵn có trong `avatar_3d.py`, cần `X-Avatar-Token`):

- `GET /api/live/memory?scope=&status=&q=&offset=` → danh sách mục dài hạn.
- `GET /api/live/memory/export` → JSON.
- Hành động operator mới (thêm vào danh sách ở `avatar_3d.py` và `LiveComments.operator`): `memory_add`, `memory_edit`, `memory_pin`, `memory_approve`, `memory_delete` (nhận danh sách id), `memory_clear` (`scope` hoặc `all`), `guard_forget` (xóa một câu hỏi/cụm/chủ đề khỏi bộ chống lặp), `note_forget`, `clear_short_term`.

Đã làm ở M8.5 (18/11/2026). Ngoài kế hoạch: mục thêm tay được ghim tự động; xóa toàn bộ cần gõ "XÓA"; mọi lần xóa còn gộp chỉ mục FTS5 và checkpoint WAL. Chi tiết ở mục M8.5 của `AGENT_PROGRESS.md`.

Xóa là xóa thật: `DELETE` hàng + đồng bộ FTS + `VACUUM` khi xóa toàn bộ. Ghi chú trong tài liệu: `data/telemetry/responses.jsonl` vẫn còn nội dung lượt cũ, thêm nút "Xóa nhật ký phản hồi" cạnh nút xóa toàn bộ.

## 8. Đo lường

Thêm trường vào `response_log.live_turn`: `memory_hits`, `guard_question_cut`, `guard_phrase_cut`, `guard_duplicate_retry`, `topic_saturated`, `recall_ms`, `embed_ms`, `embed_used` (false khi thoái lui). Bảng điều khiển hiện ba tỉ lệ 30 phút gần nhất: câu hỏi bị chặn vì trùng, cảm thán bị cắt, lời bị thử lại vì giống lời cũ.

## 9. Các mốc

Quy tắc cho agent: làm một mốc mỗi lần; chạy toàn bộ lệnh kiểm thử trong `AGENT_PROGRESS.md` trước khi sang mốc sau; ghi kết quả thành mục "M8.x" trong `AGENT_PROGRESS.md`; không đụng `data/` ngoài tệp mới nêu ở đây; không đổi hành vi khi `long_memory` tắt và các ngưỡng để mặc định cũ.

| Mốc | Việc | Tệp | Kiểm thử và tiêu chí xong |
|---|---|---|---|
| **M8.1** Sổ lời đã nói + chống lặp | `SpokenLedger`, `RepeatGuard`; nối vào `delivered()`, `context()`, `shape_question`; hậu kiểm cắt cảm thán; thử lại khi trùng; cập nhật `LIVE_INSTRUCTION` | mới `live_memory.py`, `data/live-content/interjections.json`; sửa `live_director.py`, `main.py` | `test_live_memory.py`: câu hỏi diễn đạt lại vẫn bị nhận ra; cụm cảm thán thứ 3 trong 10 lời bị cắt; chủ đề bão hòa rồi hết nghỉ. Mở rộng mô phỏng 30 phút trong `test_live_proactive.py` với model giả hay lặp: không câu hỏi nào trùng (≥ 0,6) trong 20 phút, không cụm mở nào quá 2 lần trong 10 lời liên tiếp, không chủ đề nào quá 3/6 lời khi người xem không hỏi. |
| **M8.2** Ghi chú buổi | `SessionNotes` bước trích xuất; gộp bằng model ở nền khi phòng yên; lưu sổ + ghi chú vào SQLite, khôi phục khi kết nối lại cùng phòng | `live_memory.py`, `main.py` (`LiveReplyAhead`), `tiktok_live.py` (`_open_session`, `connect`) | Cặp rơi khỏi cửa sổ thành ghi chú; khởi động lại cùng phòng vẫn chặn được câu đã hỏi trước đó; model lỗi thì giữ dòng thô; không có lời gọi model nào khi hàng bình luận còn chờ. |
| **M8.3** Kho dài hạn + truy xuất lai | Schema, FTS5, lớp `Embedder` (Ollama, hạn chờ, thoái lui), cosine NumPy, gộp xếp hạng, `recall()` có phạt vừa dùng, trường `memory` trong prompt, ghi `use_count` khi đã phát; embedding cho câu hỏi trong `RepeatGuard`; đo hai cấu hình GPU/CPU | `live_memory.py`, `live_director.py`, `main.py` (`LiveReplyAhead`) | Kiểm thử dùng embedder giả (vector cố định): mục cùng nghĩa khác từ được tìm thấy, mục dưới ngưỡng 0,55 bị loại, embedder ném lỗi hoặc quá hạn thì kết quả bằng đúng đường BM25. Truy xuất đúng theo từ khóa có dấu và không dấu; mục vừa dùng không quay lại trong 3 lượt; `recall` (không tính lời gọi embed) p95 < 5 ms với 500 mục; giả lập không ghi vào kho thật. Ghi số đo thật vào `AGENT_PROGRESS.md`: thời gian embed một câu và thời gian tới token đầu của lời đáp khi bật và tắt embedding. |
| **M8.4** Hợp nhất cuối buổi | Tóm tắt `episode`, ứng viên dữ kiện có bằng chứng, lọc tên người xem, gộp trùng, `review_mode`, tính embedding theo lô, dọn hạn, xóa ghi chú `viewer` | `live_memory.py`, `tiktok_live.py` (`_end_session`, `operator`) | Fixture một buổi → 1 `episode` + dữ kiện `self`/`room`; ứng viên không có bằng chứng bị bỏ; không mục nào chứa tên người xem trong fixture; chạy hai lần không sinh bản sao; mục mới ở trạng thái `active` khi `auto`; đóng ứng dụng giữa chừng không hỏng DB. |
| **M8.5** Cài đặt + giao diện | Khóa cài đặt, API, tab **Bộ nhớ**, mọi thao tác xóa/sửa/ghim/duyệt/xuất | `tiktok_live.py`, `avatar_3d.py`, `avatar_web/control.{html,mjs,css}` | `test_tiktok_live.py`: validate các khóa mới, từng hành động operator. `test_tiktok_live_browser.py` (Edge loopback): xóa một mục, xóa theo phạm vi, xóa toàn bộ, sửa một mục (vector được tính lại), tìm kiếm, đổi `embed_model`; thiếu token bị từ chối. |
| **M8.6** Tương tác theo bộ nhớ + đo | Bốn kiểu brief mới trong planner, trường telemetry, ba tỉ lệ trên bảng điều khiển, cập nhật `docs/tiktok-live.md` và `README.md` | `live_proactive.py`, `response_log.py`, `control.mjs`, docs | Planner không chọn brief bộ nhớ khi kho rỗng; mỗi kiểu cách nhau ≥ 5 phút; kịch bản giả lập mới "06 · Buổi thứ hai" (kho đã có sẵn dữ kiện từ buổi trước) chạy qua director; toàn bộ bộ hồi quy đạt. |

Thứ tự ưu tiên nếu phải cắt: M8.1 giải quyết phần lớn lỗi lặp và đứng độc lập; M8.3 + M8.5 cho bộ nhớ dài hạn xem/xóa được; M8.2, M8.4, M8.6 làm nhân vật "có trí nhớ" đúng kiểu Neuro-sama.

## 10. Ngoài phạm vi và rủi ro

- Embedding thêm một model vào VRAM cùng lúc với model hội thoại và TTS. Nếu số đo ở M8.3 cho thấy lời đáp chậm đi, chuyển embedding sang CPU hoặc tắt mặc định; đường BM25 luôn đủ để chạy.
- Ngưỡng cosine 0,55 / 0,85 / 0,88 phụ thuộc model embedding, phải hiệu chỉnh lại bằng một bộ 30–50 cặp câu tiếng Việt (giống nghĩa / khác nghĩa) ngay trong M8.3 và mỗi khi đổi `embed_model`.
- Tự lưu nghĩa là model có thể ghi một điều sai về nhân vật và dùng lại ở buổi sau. Chốt chặn: bước bằng chứng ở mục 5, nhãn "mới" trong tab Bộ nhớ, và nút xóa. Không có người duyệt trước.
- Hợp nhất bằng model tranh GPU với TTS: chỉ chạy khi phòng yên hoặc sau buổi, có hạn chờ và đường trích xuất dự phòng.
- Ngưỡng 0,6/0,7 là ước lượng ban đầu, cần chỉnh sau một buổi thử có người giám sát dựa trên ba tỉ lệ ở mục 8.
- Model nhỏ (`gemma4:e4b`) có thể vẫn bám `memory` quá mức. Chốt chặn là phạt vừa dùng và `saturated_topics`, không dựa vào việc model tự kiềm chế.
- Nhớ dài hạn về từng người xem (chào khách quen, nhớ sở thích riêng) nằm ngoài kế hoạch này theo quyết định của người điều hành. Hệ quả: nhân vật nhớ chuyện của phòng và của mình, nhưng không nhận ra một người xem cũ.
