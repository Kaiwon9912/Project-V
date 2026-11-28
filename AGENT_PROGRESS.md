# Nâng cấp AI VTuber TikTok LIVE

Đọc [INTEGRATION_NOTES.md](INTEGRATION_NOTES.md) để xem bản đồ mã trước khi tích hợp. Bản nâng cấp dùng launcher Windows, máy chủ Avatar loopback, Ollama và luồng TTS hiện có. Chế độ điều phối mặc định bật cho TikTok thật. Có thể tắt **Ưu tiên chủ đề và cân bằng lượt trả lời** khi đã ngắt kết nối để dùng hàng đợi cũ. Giả lập bình luận trong giao diện vẫn dùng thiết lập từng kịch bản.

## Chạy và vận hành

1. Chạy `Launch.cmd`, mở **TikTok LIVE · Bình luận**. Chờ ứng dụng báo sẵn sàng, sau đó kết nối kênh bằng giao diện. Xem **Điều phối LIVE** để đặt chủ đề, chọn bình luận, xem lý do, tắt tiếng, dừng lời hoặc tạm dừng cả AI LIVE và 2048.
2. Bật **Chủ động nói khi LIVE yên lặng** nếu muốn tự mở chủ đề. Thời gian giữa hai lượt chủ động tối thiểu 60 giây. Đổi **Tên AI VTuber** (mặc định Miu) ngay trong thiết lập LIVE và chỉnh vai trò hoặc cách trò chuyện trong **Cài đặt AI**.
3. Bấm **Bắt đầu 2048**. Ván tự chơi, mở lượt bình chọn định kỳ và có thể mở phiếu bằng nút. Chat dùng `U`, `D`, `L`, `R` hoặc tên hướng tiếng Việt khi cửa sổ phiếu mở. Phiếu từ cùng một ID tài khoản thay thế phiếu trước. Nút điều khiển kiểm tra phiên bản bàn cờ.
4. Trong OBS, thêm **Browser Source** với URL trong **Điều phối LIVE**. Overlay hiển thị nhãn AI VTuber, bàn 2048 và phụ đề khi audio bắt đầu. OBS lấy âm thanh qua nguồn capture ứng dụng đã cấu hình. Đặt `VTUBER_AVATAR_PORT` thành một cổng localhost còn trống trước khi khởi động nếu cần URL cố định.

### Bộ nhớ tự nguyện

Cấu hình một bí mật ngẫu nhiên ổn định qua biến môi trường `VIEWER_ID_HMAC_SECRET` trước khi chạy ứng dụng. Nếu thiếu biến này hoặc sự kiện không có ID TikTok dạng số, hồ sơ bộ nhớ không được tạo. Người xem dùng `!memory on`, sau đó `!remember game kinh dị` hoặc một chủ đề thuộc danh sách: game giải đố, game phiêu lưu, phim hoạt hình, nhạc không lời, vẽ tranh, đọc sách, nấu ăn. `!forgetme` hoặc `!memory off` xóa liên kết và sở thích. Operator có thể xóa từ **Bộ nhớ người xem**. Lệnh và kết quả hiển thị ở nhật ký chọn lượt.

### OBS và VTube Studio tùy chọn

- OBS WebSocket 5 dùng `OBS_WS_PORT` (mặc định 4455), `OBS_WS_PASSWORD` và `OBS_SCENES` (mảng JSON tên cảnh, ví dụ `["Just Chatting","2048"]`). Nút chuyển cảnh chỉ gửi tên trong danh sách do operator cấu hình.
- VTube Studio dùng `VTS_WS_PORT` (mặc định 8001) và `VTS_EXPRESSIONS` (JSON từ tên cảm xúc sang tên tệp, ví dụ `{"happy":"smile.exp3.json"}`). Bật API trong VTube Studio, chạy `.\env\Scripts\python.exe -m live_outputs --authorize-vts` và chấp nhận trong VTube Studio. Token được lưu bằng Windows DPAPI. Có thể cấp `VTS_AUTH_TOKEN` qua môi trường.
- Cả hai adapter chỉ kết nối loopback. Cảnh OBS do operator chọn. Biểu cảm VTube Studio đi qua ánh xạ cấu hình. Overlay VRM hiện có chạy độc lập.

## Các mốc đã tích hợp

| Mốc | Thay đổi đã triển khai |
|---|---|
| M0 | Kiểm kê repo, tái sử dụng UI/HTTP loopback và thiết lập hiện có, thêm health và lệnh replay không dùng mạng. |
| M1 | `live_store.py` chuẩn hóa comment/join/gift vào SQLite WAL. Khóa theo ID nguồn và phạm vi phòng. Combo đang chạy chỉ cập nhật tiến độ. Bộ xử lý quà cũ vẫn sở hữu lời cảm ơn. |
| M2 | `live_director.py` chấm điểm theo chủ đề và lượt nói gần đây, gom tối đa 3 bình luận trong cửa sổ 3 giây, loại phản hồi hết hạn và lưu ngữ cảnh đã nói trong phiên. |
| M3 | Hồ sơ pseudonym theo HMAC và opt-in, chỉ lưu sở thích thuộc danh sách chủ đề, xóa liên kết theo lệnh hoặc giao diện. |
| M4 | JSON có schema và xác thực trước TTS, kiểm tra phiên khi dừng, tạm dừng và tắt tiếng, thử kết nối lại, đồng bộ phụ đề theo vòng đời audio, OBS/VTube Studio tùy chọn. |
| M5 | `live_game.py` triển khai 2048 theo seed, kiểm tra phiên bản, bộ đếm giờ độc lập với TTS, phiếu theo ID, lưu nước đi ván gần nhất và overlay chỉ đọc. |

## Replay và kiểm thử

```powershell
.\env\Scripts\python.exe -m tools.replay_live_director --game
.\env\Scripts\python.exe -m tools.replay_live_store --fixture tests/fixtures/live_replay.jsonl
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log -q
.\env\Scripts\python.exe -m unittest test_desktop_loading -q
```

Fixture replay gom hai bình luận, xác nhận một combo gồm 3 quà, nối lại chủ đề sau cảm ơn, rồi áp dụng một nước 2048 hợp lệ từ bình chọn. Replay chạy bộ điều phối thật với văn bản nói mô phỏng. Kiểm thử giao diện loopback bằng Edge kiểm tra pause/resume, đổi chủ đề, 2048, phụ đề và xóa phụ đề khi dừng.

Kết quả hồi quy: 77 bài kiểm thử tích hợp và 6 bài kiểm thử Tk đạt khi chạy ở hai tiến trình riêng. Kiểm tra cú pháp hai module JavaScript và hai lệnh replay đều đạt.

## Phạm vi xác minh

- SQLite ghi đồng bộ theo từng sự kiện với thời gian đợi khóa ngắn. Callback dùng worker thread và xử lý tuần tự. Chưa có spool hoặc writer batching khi mất ổ đĩa. Một biên nhận đã ghi trước khi ứng dụng thoát đột ngột có thể chỉ hiện trong ledger, dù lời cảm ơn chưa kịp phát.
- Phục hồi chủ đề sau khởi động lại chỉ lưu nhãn trong danh sách an toàn của cùng phòng đang mở. Các chủ đề tự do, lượt nói và bình luận chỉ ở RAM. Dữ liệu lịch sử cũ và nhật ký phản hồi cũ thuộc đường xử lý trước bản nâng cấp, không được chuyển sang hồ sơ mới. Định danh không có ID nguồn tin cậy được ghi với độ tin cậy thấp.
- Bộ lọc nội dung là quy tắc từ khóa cộng xác thực cấu trúc và prompt. Chưa kiểm định đủ các tình huống an toàn, khả năng bám chủ đề hoặc độ trễ trên model/thiết bị thật. Dừng phát không hủy ngay HTTP Ollama đang chờ, nhưng kết quả cũ bị loại trước khi phát.
- M0–M5 dùng kiến trúc hiện có thay cho việc đổi sang FastAPI, thêm Redis, hoặc tạo repo mới. Chưa có dashboard xuất hồ sơ, chu kỳ chương trình BRB/POLL/ENDING đầy đủ, hoặc mốc M6. Bản làm việc không có Git checkout để tách commit.
- Chưa chạy 30 phút replay có audio, TikTok LIVE thật, OBS thật hoặc VTube Studio thật. Cần một lượt thử có operator giám sát để kiểm tra model, giọng và đồng bộ audio trên máy phát.

## M6 · Không im lặng, bộ nhớ ngắn hạn, hai cửa sổ (16/11/2026)

Triển khai theo tài liệu "Kế hoạch nâng cấp AI Streamer TikTok".

| Phần | Thay đổi |
|---|---|
| Đo lường | Lượt director ghi vào `data/telemetry/responses.jsonl` qua `response_log.live_turn`: `turn_kind`, `silence_gap_ms`, `tempo`, `pocket_hit`, `source` (llm, fallback, content, deflect, template), `filler`, `move`. |
| Không im lặng | `live_director.py`: bỏ `NO_SPEECH`, chủ động sau `silence_after` (mặc định 4 giây), bậc yên 1–4, chế độ OPENING/QUIET/BUSY/SEGMENT/BRB/ENDING/RECOVERY. `main.py`: túi lời chủ động sinh trước, câu đệm có audio cache (`CachingVoice`), hạn chờ model, thử lại JSON một lần, câu dự phòng, phát theo từng câu để lời chủ động nhường bình luận. |
| Nội dung | `live_proactive.py` (12 kiểu, RoomStats, PollWindow, QuizWindow, TopicPolicy), `live_content.py` và `data/live-content/*.json`. |
| Bộ nhớ | `live_context.py`: chỉ gồm cặp đã phát (từ M7: 4 cặp gần nhất, không theo thời gian); `num_ctx` 8.192 (đổi bằng `OLLAMA_NUM_CTX`). Giả lập đi qua director. |
| Sự kiện | Follow, Share, SubNotify, Like (mốc tim), RoomUserSeq (người xem), LiveEnd. Chào và cảm ơn gom nhóm. Đếm vi phạm, chặn trong phiên, khử trùng nội dung. |
| Giao diện | `stage.html` (route trong `avatar_3d.py`), `control.html`/`control.mjs`/`control.css`, SSE `/api/live/events`, `/api/open-dialog`. `index.html` chỉ còn chỉnh nhân vật. |
| Kịch bản | Giả lập thêm "04 · Phòng yên 30 phút" và "05 · Bốn nhịp phòng". |

Kiểm thử: `test_live_proactive.py` (14 bài, gồm mô phỏng phòng yên 30 phút với đồng hồ giả: khoảng im dài nhất không quá 8 giây) và các bài đã cập nhật trong `test_live_director.py`. Chưa đo trên TikTok thật, model và giọng thật; cần một buổi thử có người giám sát.

## M7 · Bớt hỏi dồn, ưu tiên bình luận mới, bong bóng đúng lời nói (17/11/2026)

| Phần | Thay đổi |
|---|---|
| Bộ nhớ ngắn hạn | `LiveContextWindow` giữ 4 cặp hỏi–đáp đã phát gần nhất (`memory_pairs`, 1–8, thay `memory_minutes`); bỏ ba tầng và tóm tắt cũ. Cặp chỉ bị quên khi có cặp mới. Lời chủ động của AI vẫn nhớ 10 phút nhưng chỉ để chống lặp. |
| Ưu tiên bình luận mới | `pick()`: điểm tươi (+14 trong 10 giây đầu), trừ 0,6 điểm mỗi giây tuổi, chỉ +6 nếu cùng chủ đề cũ. Chủ đề cũ hết hiệu lực sau 150 giây (`TOPIC_TTL`) hoặc khi bình luận mới nói chuyện khác: không đưa `topic` vào prompt. Chủ đề do người điều hành đặt vẫn giữ. |
| Bớt câu hỏi | Prompt có trường `ending` (`question_ok`/`statement`), `allowed_moves` và `already_asked`. Một câu hỏi chỉ được khép lượt khi 3 lời gần nhất không kết thúc bằng `?` và phòng không BUSY. `shape_question` cắt câu hỏi cuối nếu vi phạm. Lời chủ động dạng mời trả lời cũng dừng khi không được hỏi (`may_ask`), cách nhau tối thiểu 75 giây và không hai lần liền. Planner xoay vòng story/persona thay vì lặp một kiểu khi mọi kiểu đang nghỉ. |
| Bong bóng bình luận | Chỉ hiện khi bắt đầu phát lời đáp thật của bình luận đó. Câu đệm "Hừm…", lời chủ động, chào, cảm ơn và câu né (bình luận bị lọc) không hiện bong bóng. |

## M8.1 · Sổ lời đã nói và bộ chống lặp (17/11/2026)

Theo [docs/memory-plan.md](docs/memory-plan.md), mục 3.

| Phần | Thay đổi |
|---|---|
| Sổ lời đã nói | `live_memory.py`: `SpokenLedger` giữ 300 lời AI đã phát trong buổi (chỉ RAM; lưu SQLite là M8.2). Ghi tại một điểm duy nhất `LiveDirector.delivered`; lời bị cắt chỉ ghi phần đã phát. Lời chào, cảm ơn, game là mẫu cố định: có trong sổ nhưng không tính chống lặp. `reset(keep_memory=True)` khi nối lại cùng phòng giữ sổ, `reset()` xóa. |
| Câu hỏi | `RepeatGuard.repeated_question`: Jaccard ≥ 0,6 trên từ nội dung của câu hỏi cuối (bỏ hư từ và cách gọi phòng như "mọi người", "cả nhà"). Cấm 20 phút với cả phòng, cả buổi với cùng người xem. `already_asked` lấy 6 câu từ cả buổi, câu gần nghĩa với bình luận hiện tại trước. Câu hỏi trùng bị cắt khỏi lời trước khi phát (lời đáp bình luận và lời chủ động). |
| Cảm thán, câu mở | Từ điển `interjections` trong `live_content` (ghi ra `data/live-content/interjections.json`, sửa được, `reload_content` nạp lại). Đếm cảm thán, 2 từ đầu và 2 từ cuối trong 10 lời gần nhất; dùng 2 lần thì vào `avoid_phrases` (thay `avoid_openers`). Cảm thán mở đầu bị cấm thì bị cắt khỏi đầu câu; câu mở thường ("Câu này…") chỉ được liệt kê, không cắt để không gãy câu. |
| Chủ đề | Chủ đề là cặp từ nội dung liền nhau (hoặc số). Có mặt trong 3/6 lời gần nhất hoặc 6 lần trong 10 phút thì nghỉ 5 phút: vào `saturated_topics`, không đưa vào planner (`thread_extend`, `stream_status`, `callback`). Chủ đề có trong bình luận đang trả lời không bị tính và không bị cấm. |
| Lời gần giống | Trùng bộ 3 từ ≥ 0,7 với một trong 50 lời gần nhất: lời đáp bình luận được lập lại một lần với `do_not_repeat`; lời chủ động bị bỏ một lần rồi planner chọn kiểu khác. Lặp lần thứ hai liền thì dùng câu dự phòng của brief, nếu vẫn trùng thì phát luôn: không bao giờ im lặng vì chống lặp. Lời do người điều hành nhập (`say`) không bị sửa. |
| Prompt, telemetry, giao diện | `LIVE_INSTRUCTION` mô tả `avoid_phrases`, `saturated_topics`, `do_not_repeat`. Trace thêm `guard_duplicate`, `guard_duplicate_retry`, `guard_question_cut`, `guard_phrase_cut`, `topic_saturated`. `LiveDirector.snapshot()` có khóa `guard` (câu đã hỏi, cụm, chủ đề nghỉ) cho tab Bộ nhớ ở M8.5. `RepeatGuard.forget` sẵn cho thao tác "cho dùng lại" của người điều hành (chưa có nút). |

Kiểm thử: `test_live_memory.py` (15 bài). Mô phỏng 30 phút có bình luận với model giả cố tình lặp (luôn mở "Ôi trời", luôn hỏi cùng một câu, cứ 7 lượt trả nguyên văn lời trước, chỉ nghe `saturated_topics` và `do_not_repeat`): không câu hỏi nào trùng trong 20 phút, không câu mở nào quá 2 lần trong 10 lời liền, chủ đề quen không quá 3/6 lời, không lời nào lặp nguyên văn trong 50 lời. Kiểm tra ngược: tắt từng phần (cắt câu, chủ đề nghỉ, phát hiện trùng) thì mô phỏng thất bại đúng điều kiện tương ứng. Một bài riêng: model kẹt một câu duy nhất vẫn không để phòng im quá 15 giây. `test_live_director.py` chỉ đổi fixture để tách lượt lập lại khỏi danh sách ngữ cảnh.

Hồi quy: 129 bài (bộ lệnh ở trên cộng `test_live_memory`, `test_context`) và 6 bài Tk đạt ở hai tiến trình. Hai lệnh replay đạt; `tools/replay_live_director.py` sửa lỗi có từ M7 (đọc `context['topic']` trong khi từ M7 trường này có thể vắng).

Đo trên máy với sổ đầy 300 lời: dựng ngữ cảnh p50 3,7 ms, p95 5,3 ms; cắt câu và kiểm tra trùng dưới 0,1 ms; bản sao xem trước 0,3 ms. Không có lời gọi model mới trên đường trả lời, trừ một lần lập lại khi lời đáp bình luận trùng.

Giới hạn: kế hoạch ghi "JSON ngữ cảnh dưới 2.000 ký tự" là không đúng với ngữ cảnh hiện có (riêng `recent` có thể tới khoảng 2.500 ký tự); M8.1 chỉ giới hạn ba trường mới ở mức 900 ký tự. Ngưỡng 0,6 / 0,7 và danh sách hư từ là ước lượng, chưa đo với model thật: Jaccard theo từ không bắt được câu hỏi đổi hẳn từ ngữ (phần này dành cho embedding ở M8.3). Các ngưỡng chưa có trong cài đặt (M8.5). Chưa chạy với TikTok LIVE, Ollama hay giọng thật.

## M8.2 · Ghi chú buổi và lưu bộ nhớ ngắn hạn xuống đĩa (17/11/2026)

Theo [docs/memory-plan.md](docs/memory-plan.md), mục 4 và mốc M8.2.

| Phần | Thay đổi |
|---|---|
| Ghi chú buổi | `live_memory.SessionNotes`. Cặp bị đẩy khỏi cửa sổ 4 cặp (`LiveContextWindow.fallen`, cửa sổ không đổi hành vi) thành ngay một dòng thô `said`: tên người xem, câu hỏi (60 ký tự), câu đầu của lời đáp (80 ký tự). Bỏ qua cặp bị né (`_deflect`) hoặc có nội dung bị chặn. Tối đa 60 ghi chú; vượt thì bỏ dòng thô cũ nhất trước. Thao tác người điều hành xóa cặp (`forget_pair`, `clear_memory`) không tạo ghi chú. |
| Gộp bằng model ở nền | `main.merge_session_notes` trên worker riêng `gemma-live-notes` (`LiveReplyAhead.merge_notes`), chỉ khi túi lời chủ động đã đầy, phòng yên bậc ≥ 2 và có ≥ 4 dòng thô. Gộp tối đa 8 dòng thành ≤ 3 ghi chú có loại `said`/`viewer`/`loop`/`joke` (JSON schema, `num_predict` 200, `stream=True`). Có bình luận, quà, lời chào hay lệnh người điều hành đang chờ thì không gọi model; đang sinh mà có người chờ thì đóng luồng ngay (Ollama dừng sinh) và giữ dòng thô để thử lại sau. Lỗi, quá 20 giây hoặc kết quả không dùng được (sai loại, bị chặn, ít hơn 2 từ trùng với dòng thô, không tính tên nhân vật) thì giữ dòng thô và không thử lại lô đó. |
| Đưa vào prompt | Trường mới `memory: [{about: "this_live", kind, text, when}]`, tối đa 2 ghi chú và 300 ký tự, chỉ ghi chú chung ≥ 2 điểm nội dung với bình luận đang trả lời (một cặp từ chung tính 2 điểm; tên nhân vật không tính). Ghi chú đã đưa vào một lời đã phát thì nghỉ 10 phút và 3 lượt. Lời chủ động không nhận ghi chú về chủ đề đang nghỉ. `LIVE_INSTRUCTION` thêm cách dùng `memory`. Đây là phần truy xuất cho ghi chú buổi; kho dài hạn, BM25 và embedding vẫn là M8.3. |
| Lưu xuống đĩa | `live_memory.MemoryJournal`: `data/live-memory.sqlite3` (WAL, `secure_delete`), bảng `channels`, `spoken_ledger`, `session_notes`. Mỗi lời đã phát ghi một hàng (giữ 300 hàng mỗi kênh), ghi chú ghi lại khi đổi. Khi kết nối TikTok (`_open_session`), sổ lời và ghi chú của cùng kênh được nạp lại; trạng thái nghỉ của chủ đề dựng lại bằng cách phát lại các lời theo thứ tự. Bản xem trước của director (`deepcopy`) không có quyền ghi. Giả lập không đọc, không ghi. File hỏng hoặc không mở được thì buổi chạy bằng RAM như trước (`memory_saved` = false trong snapshot). |
| Quyền riêng tư | ID người xem chỉ lưu dạng băm `viewer_key` (cả trong RAM). Mọi hàng của một kênh bị xóa 2 giờ sau lời cuối (`RESUME_GAP_S`), kiểm tra khi mở file và khi nạp. `director.reset()` (ví dụ người xem gõ `!forgetme`) và thao tác `clear_short_term` xóa luôn bản trên đĩa. |
| Người điều hành | Thao tác mới (backend và danh sách cho phép trong `avatar_3d.py`): `clear_short_term`, `note_forget` (`note_id`), `guard_forget` (`kind` question/phrase/topic, `text`). Nút "Xóa bộ nhớ ngắn hạn" hiện có giờ gọi `clear_short_term` (cặp hỏi–đáp, sổ lời, ghi chú, cả bản trên đĩa). `LiveDirector.snapshot()` thêm `notes` (từng dòng, loại, thô hay đã gộp, số lần gộp đạt/lỗi/bị ngắt) và `memory_saved`. Danh sách ghi chú và nút xóa từng dòng trong giao diện để M8.5. |

Khác với kế hoạch: bộ nhớ được lưu theo **kênh** (tài khoản TikTok trong cài đặt) chứ không theo `room_id`. TikTok đổi `room_id` mỗi lần mở live, nên lưu theo phòng sẽ quên sạch khi người điều hành tắt rồi mở lại live sau vài phút. Cách này khớp với quy tắc có sẵn: nối lại cùng tài khoản thì giữ bộ nhớ. "Một buổi" trên đĩa là chuỗi lời không cách nhau quá 2 giờ.

Kiểm thử: `test_session_notes.py` (19 bài).
- Cặp rơi khỏi cửa sổ thành ghi chú; cặp bị né thì không.
- Chỉ ghi chú liên quan mới được nhắc lại, và không nhắc lại sớm.
- Lời chủ động không nhận ghi chú về chủ đề đang nghỉ.
- Gộp thay dòng thô, loại ghi chú bịa và ghi chú không an toàn; lô cũ không áp dụng sau khi xóa.
- Ghi chú có trần 60.
- Khởi động lại cùng kênh vẫn chặn câu đã hỏi (kể cả câu diễn đạt lại), giữ chủ đề đang nghỉ và ghi chú.
- Kênh khác bắt đầu trống; giả lập không ghi.
- Trên đĩa không có ID người xem; bản xem trước không ghi.
- `clear_short_term` và `reset()` xóa hàng trên đĩa; `note_forget` xóa đúng một ghi chú.
- Hàng hết hạn sau 2 giờ.
- File hỏng vẫn chạy bằng RAM.
- Model lỗi hoặc trả JSON hỏng thì giữ dòng thô.
- Không gọi model khi có bình luận chờ; bình luận đến giữa chừng thì luồng bị đóng.
- Phòng sôi động hoặc ít dòng thô thì không gộp; gộp chạy trên worker riêng.

Kiểm tra ngược: tắt từng phần (nạp lại, kiểm tra hàng chờ, kiểm tra giữa luồng, ghi chú từ cặp rơi, phạt vừa dùng) thì bài tương ứng thất bại.

Hồi quy: 148 bài (129 bài của M8.1 cộng `test_session_notes`) và 6 bài Tk đạt ở hai tiến trình. Hai lệnh replay đạt.

Đo trên máy với sổ đầy 300 lời và 60 ghi chú: `delivered` kèm ghi đĩa p50 0,5 ms, p95 0,6 ms; dựng ngữ cảnh p50 3,9 ms, p95 4,2 ms; nạp 300 lời + 60 ghi chú 1,3 ms, dựng lại 25 ms (một lần mỗi lần kết nối).

Giới hạn:
- Chưa chạy gộp với Ollama thật: chưa biết `gemma4:e4b` gộp tốt tới đâu, mất bao lâu, và có làm chậm lời đáp kế tiếp không. Nếu Ollama xử lý từng yêu cầu một, lời đáp có thể phải chờ tới khi luồng gộp đóng; độ trễ này chưa đo.
- Ngưỡng liên quan (2 điểm) và thời gian nghỉ 10 phút là ước lượng.
- Dấu "cho dùng lại" (`guard_forget`) không được lưu, nên mất khi khởi động lại.
- Cửa sổ 4 cặp gần nhất (`recent`) vẫn chỉ ở RAM: sau khi khởi động lại, AI còn sổ lời và ghi chú nhưng mất 4 cặp vừa nói.
- Ghi chú `viewer` có tên người xem: chỉ sống trong buổi và hết hạn cùng kênh. Việc chặn chúng đi vào bộ nhớ dài hạn thuộc M8.4.

## M8.3 · Kho dài hạn, embedding và truy xuất lai (17/11/2026)

Theo [docs/memory-plan.md](docs/memory-plan.md), mục 5–6 và mốc M8.3. Module mới `long_memory.py` (kế hoạch ghi `live_memory.py`; tách riêng vì tệp đó đã hơn 700 dòng).

| Phần | Thay đổi |
|---|---|
| Kho dài hạn | `LongTermMemory`: bảng `memory_items` đúng schema kế hoạch, cùng tệp `data/live-memory.sqlite3`, kèm FTS5 `memory_fts` (unicode61, bỏ dấu, trigger đồng bộ khi thêm, sửa, xóa). Cột `keywords` lưu từ không dấu với đ → d, vì FTS5 tự bỏ dấu nhưng giữ đ khác d. Không có cột nào cho người xem. Mục được giữ trong RAM để truy xuất nhanh; vector float32 lưu trong cột `embedding` kèm `embed_model`. Đổi model thì mục cũ không được dùng để tìm theo nghĩa cho tới khi `fill_vectors` (chạy nền khi mở phiên) tính lại. |
| Embedding | `Embedder` qua Ollama `client.embed` (`ollama` 0.6.2, Ollama 0.40.16, `bge-m3` 1.024 chiều). Bình luận được embed ngay khi vào hàng chờ (`receive`), nên lúc dựng prompt vector thường đã sẵn. Vector truy vấn chỉ được chờ tới `embed_deadline_ms` (150 ms) tính từ lúc yêu cầu; trễ hoặc lỗi thì lượt đó chỉ dùng từ khóa. Kết quả có vector hay không của một câu được giữ cố định 60 giây, nên cùng bình luận luôn cho cùng prompt và `LiveReplyAhead` vẫn dùng lại được lời đã chuẩn bị. Ollama lỗi thì 30 giây không gọi lại. Hai worker riêng: truy vấn không bao giờ phải xếp sau việc nền. Khi mở phiên, embedder được làm nóng ở nền. |
| Truy xuất lai | `long_memory.recall` (gọi từ `LiveDirector.recall`): ứng viên là ghi chú buổi và mục `active`. Ba bảng xếp hạng: ghi chú theo điểm từ chung (như M8.2), mục dài hạn theo FTS5 BM25 (10 mục đầu), cả hai theo cosine (10 mục đầu, chỉ khi có vector). Gộp bằng reciprocal rank fusion (k = 2), cộng 0,2 × importance và 0,1 × độ mới. Khớp theo từ vẫn phải đạt 2 điểm nội dung (tên nhân vật không tính); khớp chỉ theo nghĩa phải có cosine ≥ 0,70. Mục đã đưa vào một lời đã phát thì nghỉ 10 phút (theo giờ thật, lưu `last_used_ms`) và 3 lời kế tiếp. `use_count` và `last_used_ms` chỉ được ghi trong `delivered`; bản xem trước (`deepcopy`) đọc được kho nhưng không ghi. Trường `memory` giờ có `about` = `this_live` / `past_live` / `self` / `room`; `LIVE_INSTRUCTION` mô tả bốn nguồn này. |
| Chống hỏi lại | `RepeatGuard`: ngoài Jaccard ≥ 0,6, câu hỏi có cosine ≥ 0,82 với một câu đã hỏi cũng bị cắt. Vector câu đã hỏi được tính ở nền sau khi nói; vector câu mới được chờ ngoài khóa LIVE (`prepare_polish` trong `_directed_turn`), tối đa tới hạn chờ. |
| Cài đặt (backend) | Thêm vào `LiveComments.DEFAULTS` và `validate`: `long_memory` (bật), `embedding` (bật), `embed_model` (`bge-m3`), `embed_deadline_ms` (150, khoảng 50–1000), `recall_per_turn` (2, khoảng 0–3). Đổi khi đang live thì có hiệu lực ngay. Giao diện để M8.5. `main.py` gắn `embedder_factory`; thiếu factory (các bài kiểm thử) thì không có embedding. `snapshot()['director']` thêm `long_memory` (số mục, số mục có vector) và `embedding` (model, sẵn sàng, số lượt dùng vector / thoái lui, lỗi, thời gian lần embed cuối) cho dòng trạng thái của tab Bộ nhớ. |

Hiệu chỉnh ngưỡng: `tools/calibrate_embedding.py` với 58 cặp câu tiếng Việt chia ba nhóm. Chạy lại lệnh này mỗi khi đổi `embed_model`.

| Dùng cho | Kế hoạch | Đo với bge-m3 | Chọn |
|---|---|---|---|
| Truy xuất (bình luận ↔ mục nhớ) | 0,55: đúng 79%, cặp khác nghĩa lên tới 0,69 vì câu nào cũng có "Miu" | cặp cùng nghĩa 0,51–0,93, khác nghĩa 0,36–0,69 | **0,70**: không cặp khác nghĩa nào lọt, bỏ sót 4/12 cặp liên quan |
| Hỏi lại (câu hỏi ↔ câu đã hỏi) | 0,85: chỉ bắt 3/10 câu diễn đạt lại | cùng nghĩa 0,76–0,97, khác nghĩa 0,65–0,86 | **0,82**: bắt 8/10, bắt nhầm 1/10 (cùng chủ đề game kinh dị) |
| Trùng mục (M8.4) | 0,88: bỏ sót 3/7 | cùng nghĩa 0,81–0,98, khác nghĩa 0,67–0,76 | **0,80** (`SAME_COSINE`): tách đúng cả 14 cặp |

Đo trên máy (RTX 5060 Ti 16 GB, `gemma4:e4b`, lời đáp LIVE stream có JSON schema, 8 lượt mỗi cấu hình, đo hai vòng; embed truy vấn chạy cùng lúc với lời đáp, tức trường hợp xấu nhất):

| Cấu hình | Token đầu p50 (vòng 1 / vòng 2) | Embed một câu riêng | Embed trong lúc đang sinh lời đáp |
|---|---|---|---|
| Tắt embedding | 96 / 79 ms | — | — |
| bge-m3 trên GPU | 94 / 87 ms | p50 14 ms, p95 16 ms | p50 48 / 24 ms; một lần 2,6 s ngay sau khi model nạp lại |
| bge-m3 trên CPU (`num_gpu` 0) | 111 / 109 ms | p50 36 ms, p95 39–81 ms | p50 49 / 51 ms |

Chọn GPU (mặc định, `keep_alive` 30 phút). Token đầu trên GPU thay đổi trong khoảng −2 đến +8 ms, còn trên CPU tăng 15–30 ms. Thời gian sinh trọn lời đáp dao động ±100 ms giữa các vòng ở cả ba cấu hình, nên không thấy khác biệt. bge-m3 chiếm 0,64 GiB VRAM. Đổi qua lại hai cấu hình làm Ollama nạp lại model mất 2–3 giây, nên chỉ dùng một cấu hình cố định. Lúc đo TTS không chạy.

Chạy thật với bge-m3 qua director (kho tạm 8 mục, 12 câu, không đụng `data/`):
- Tắt embedding: tìm đúng 3 câu (trà sữa ×2, điểm 2048).
- Bật embedding: thêm 3 câu khác chữ: "ghê mấy trò ma" ra "sợ game kinh dị", "thích màu gì" ra "tím pastel", "học môn nào giỏi" ra "dốt toán thích văn".
- Vẫn sót "nuôi thú cưng" (mèo ảo) và "hát đi" (lời hứa hát): tìm được 6/8 câu liên quan.
- 4 câu không liên quan (chào, mệt, ăn cơm, điện thoại lag) không kéo ra mục nào.
- Khi model đã nạp: 12/12 vector về kịp, dựng ngữ cảnh p50 0,5 ms.
- Ngay sau khi model vừa nạp lại, một lượt chạy có 8/12 vector trễ quá 150 ms (lượt đó chỉ dùng từ khóa). Vì vậy đã thêm bước làm nóng khi mở phiên.

Kiểm thử: `test_long_memory.py` (18 bài, embedder giả với vector cố định).
- Mục cùng nghĩa khác chữ chỉ tìm thấy khi có embedding.
- Mục chỉ khớp theo nghĩa phải đạt ngưỡng: cosine 0,75 lọt, 0,60 bị loại.
- Embedder lỗi hoặc trễ: kết quả bằng đúng đường chỉ dùng từ khóa, và không chờ quá hạn.
- Prompt không đổi khi vector đến muộn.
- Từ khóa có dấu, không dấu và chữ đ đều tìm được.
- Mục vừa dùng nghỉ 3 lời kế tiếp và 10 phút.
- `use_count` chỉ ghi khi đã phát; bản xem trước không ghi.
- `recall` p95 < 5 ms với 500 mục vector 1.024 chiều và 60 ghi chú.
- Xóa mục xóa luôn chỉ mục FTS; không có cột tên người xem.
- Vector được tính ở nền, lưu trên đĩa, và tính lại khi đổi model.
- Câu hỏi diễn đạt lại bị cắt chỉ khi có embedding.
- Ollama lỗi thì không gọi lại ngay.
- Phiên TikTok gắn kho và embedder; bình luận được embed khi vào hàng chờ.
- `long_memory` tắt thì director giống M8.2; giả lập không đọc, không ghi kho và không gọi embed.
- Kiểm tra giá trị cài đặt.

Kiểm tra ngược: tắt lần lượt 11 phần, mỗi lần đúng bài tương ứng thất bại. Các phần gồm: ngưỡng cosine, giữ cố định kết quả, nghỉ theo lời, nghỉ theo giờ, chặn ghi ở bản xem trước, hạn chờ, cosine câu hỏi, tạm dừng khi lỗi, embed khi vào hàng chờ, cài đặt `long_memory`, cột từ khóa không dấu.

Hồi quy: 166 bài (148 bài của M8.2 cộng `test_long_memory`) và 6 bài Tk đạt. Hai lệnh replay chạy được. Lệnh đầy đủ:

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory -q
```

Đo đường trả lời với kho đầy (500 mục, 60 ghi chú, sổ 300 lời, vector truy vấn đã sẵn): dựng ngữ cảnh p50 2,5 ms, p95 4,3 ms (M8.2: p95 4,4 ms); `delivered` kèm ghi `use_count` p50 0,9 ms, p95 1,2 ms.

Khác với kế hoạch:
- **Ngưỡng:** ba ngưỡng đổi theo số đo ở bảng trên.
- **`long_memory` tắt thì tắt cả embedding:** thỏa yêu cầu "không đổi hành vi khi `long_memory` tắt". Hệ quả: muốn bắt câu hỏi diễn đạt lại thì phải bật `long_memory`.
- **Sửa lệch một của M8.2:** ghi chú vừa dùng trước đây chỉ nghỉ 2 lời kế tiếp; giờ nghỉ 3 lời như kế hoạch ghi.
- **Giả lập không có kho dài hạn và embedder:** giả lập chưa thử được phần tìm theo nghĩa. Kịch bản "Buổi thứ hai" có kho dựng sẵn thuộc M8.6.
- **Telemetry để M8.6:** các trường `recall_ms`, `embed_ms`, `embed_used` theo mục 8 của kế hoạch chưa có trong nhật ký lượt.

Giới hạn:
- Trong LIVE thật, kho dài hạn còn trống cho tới M8.4 (hợp nhất cuối buổi) hoặc M8.5 (người điều hành thêm tay). Hiện M8.3 chỉ đổi ba điều: ghi chú buổi được tìm cả theo nghĩa, câu hỏi diễn đạt lại bị cắt, và bình luận được embed khi vào hàng chờ.
- Ngưỡng 0,70 ưu tiên không nhắc sai hơn là nhớ đủ: bỏ sót 4/12 cặp liên quan khi hiệu chỉnh và 2/8 câu liên quan khi chạy thật. Bộ 58 cặp còn nhỏ, cần chỉnh lại sau buổi thử có người giám sát.
- Chưa đo khi TTS GPU, model hội thoại và bge-m3 chạy cùng lúc trong một buổi live thật.
- Chưa thử với TikTok LIVE thật.
- **Bài mô phỏng 30 phút của M8.1 (`test_thirty_minutes_without_repeats`) thất bại chập chờn**, có từ M8.1, không do M8.3:
  - **Nguyên nhân:** `ContentBank.random` không cố định seed. Khi một trò đố vui hoặc bình chọn đóng đúng lúc model giả trả lại nguyên văn lời trước, lời công bố kết quả (brief không có `id`) đi qua `main._directed_turn` mà không qua nhánh chống trùng nào, nên lời trùng được phát. Kết quả là chủ đề lọt vào 4/6 lời liền.
  - **Tỉ lệ:** cố định seed 0–15 thì 5/16 seed thất bại.
  - **Không liên quan tới M8.3:** các seed thất bại giống hệt nhau khi bật hay tắt `long_memory`, và cả khi khôi phục cách nghỉ ghi chú cũ của M8.2.
  - **Đã sửa ngày 18/11/2026** (xem mục kế tiếp).

### Sửa sau M8.3 · Chống trùng cho lời công bố kết quả (18/11/2026)

- **`main._directed_turn`:** lời công bố kết quả đố vui hoặc bình chọn (brief không có `id`) không được bỏ qua, vì kết quả phải được đọc. Nếu lời model trùng nguyên văn hoặc gần trùng một lời đã nói, giờ dùng câu soạn sẵn của brief, vì câu này chứa đáp án hoặc số phiếu. Nếu câu soạn sẵn cũng trùng thì giữ lời model. Lượt đó ghi `guard_duplicate` vào nhật ký.
- **`test_live_memory`:**
  - Bài 30 phút cố định seed 6 của kho nội dung. Đây là một seed từng thất bại, nên bài không còn chập chờn.
  - Thêm bài `test_a_result_announcement_that_repeats_the_last_line_uses_its_prepared_line`.
- **Kiểm tra:**
  - Seed 0–15, bật và tắt `long_memory`: 32/32 lần chạy đạt (trước là 22/32).
  - Kiểm tra ngược: bỏ bản sửa trong `main.py` thì cả bài mới và bài 30 phút đều thất bại.
  - Hồi quy: 167 bài và 6 bài Tk đạt.

## M8.4 · Hợp nhất cuối buổi (18/11/2026)

Theo [docs/memory-plan.md](docs/memory-plan.md), mục 5 (hợp nhất) và mốc M8.4. Logic nằm trong `long_memory.consolidate`; lời gọi model là `main.summarize_session`; nối vào `tiktok_live._end_session`.

| Phần | Thay đổi |
|---|---|
| Khi nào chạy | `_end_session` của một phiên TikTok có `long_memory` bật và đã có lời AI phát ra: ngắt kết nối, đổi phòng, kết nối tài khoản khác, đóng ứng dụng. Mất mạng giữa buổi không tính (không gọi `_end_session`). Việc gom dữ liệu (`LiveDirector.digest`) chạy trong khóa LIVE và mất 0,1 ms; phần còn lại chạy trên một worker nền riêng, nên hai buổi không bao giờ hợp nhất cùng lúc. |
| Dữ liệu vào | Lời AI đã phát trong sổ lời (tối đa 300), ghi chú buổi trừ loại `viewer`, kết quả bình chọn và đố vui (không có tên người thắng), 3 chủ đề nhắc nhiều nhất, độ dài buổi, và mọi tên người xem đã thấy (bình luận, vào phòng, quà, theo dõi/chia sẻ). |
| Model | Một lời gọi model hội thoại, stream, có JSON schema: `summary` (≤ 3 câu) và tối đa 6 `facts` có `scope` `self` hoặc `room`. Tên người xem được thay bằng "một bạn" trước khi gửi. Model dừng ngay khi phiên mới có bình luận chờ hoặc ứng dụng đang đóng; quá 60 giây thì bỏ. Không có model, lỗi hoặc bị dừng thì dùng đường trích xuất. |
| Trích xuất (không model) | Tóm tắt: ngày, số phút, 3 chủ đề, kết quả trò chơi. Dữ kiện `self`: câu AI tự nói về mình (tên nhân vật + thích, ghét, sợ, mê, từng, yêu…), tối đa 3. Dữ kiện `room`: ghi chú `joke` và `loop`, tối đa 3. |
| Bằng chứng | Dữ kiện `self` phải có ít nhất 2 từ chung với **một** lời AI đã phát, trong đó có ít nhất 1 từ nội dung, và phải khớp phủ định ("Miu không thích ăn cay" không làm bằng chứng cho "Miu thích ăn cay"). Dữ kiện `room` phải có bằng chứng tương tự trong một ghi chú `joke`/`loop`. Từ được so có dấu, vì không dấu thì "ma" trùng với từ dừng "mà". Tóm tắt của model phải có ít nhất nửa số từ nội dung xuất hiện trong buổi, và phải kết thúc bằng dấu câu: một lần trong 9 lần chạy, model local trả câu cụt. Thiếu bằng chứng thì bỏ (tóm tắt thì thay bằng bản trích xuất). |
| Lọc | Bỏ mọi dữ kiện hoặc tóm tắt chứa tên người xem: trùng nguyên tên, hoặc một chữ viết hoa của tên nhiều chữ. Bỏ câu không an toàn (`safe_text`: link, số điện thoại, lệnh chèn prompt) và câu dạng mệnh lệnh (hãy, đừng, phải…). Tên của nhân vật không tính là tên người xem. |
| Gộp trùng | Dữ kiện khớp một mục cùng phạm vi (Jaccard từ khóa ≥ 0,6 hoặc cosine bge-m3 ≥ 0,80) thì sửa mục cũ, cách viết mới thắng, không tạo bản sao. Mục ghim không bị sửa. Câu trích xuất không bao giờ ghi đè mục đã có, và chỉ cần liên quan (cosine ≥ 0,70 hoặc ≥ 75% từ chung) là coi như đã biết. Mỗi buổi chỉ có một `episode` (khóa `source_session` = `live-<lúc bắt đầu>`). Buổi nối lại trong 2 giờ thì cập nhật đúng `episode` đó; nếu không có model, chỉ cập nhật khi buổi đã dài hơn. |
| `review_mode` | `auto` (mặc định): mục mới `active`, dùng ngay. `review`: mục mới `pending`, mục đã duyệt không bị sửa (cách viết mới chờ duyệt thành mục `pending` riêng). |
| Dọn | Mục không ghim: xóa khi hết hạn `expires_ms`, hoặc không dùng và không sửa quá `retention_days` (60). `episode` giữ 30 buổi mới nhất. Vượt `max_items` (500) thì xóa mục điểm thấp nhất (importance, số lần dùng, độ mới). |
| Ghi | Mọi thay đổi trong **một transaction** (`LongTermMemory.apply`): lỗi hay chết giữa chừng thì kho giữ nguyên. Vector cho mục mới và mục vừa sửa được tính ngay trong cùng lượt (bge-m3, theo lô); lỗi thì `fill_vectors` tính lại khi mở phiên sau. |
| Ghi chú `viewer` | Bị xóa khỏi director và khỏi `session_notes` trên đĩa khi buổi kết thúc. |
| Đóng ứng dụng | `close()` dừng lời gọi model đang chạy; lượt hợp nhất cuối chạy không model (khoảng 60 ms) và `close()` chờ tối đa 5 giây trước khi đóng DB. |
| Cài đặt (backend) | `review_mode` (`auto`/`review`), `retention_days` (60, khoảng 7–365), `max_items` (500, khoảng 50–5000). Từ nay số không nhận `true`/`false`. `snapshot()['director']['consolidation']` cho biết lần hợp nhất gần nhất: nguồn, `episode`, mục thêm/sửa, mục bị bỏ và lý do, số mục bị dọn, lỗi. Giao diện để M8.5. |
| `MemoryJournal` | Thêm bảng `session_names` (tên người xem của buổi, để bộ lọc vẫn chạy sau khi khởi động lại) và cột `channels.started_ms` (ALTER khi mở DB cũ). Cả hai bị xóa cùng phiên, sau 2 giờ như sổ lời và ghi chú. |

Chạy thật với model hội thoại đã cấu hình (`linh-local-7a594633cd66fca5`, GGUF 8,1 GB) và bge-m3, trên một buổi 20 lời, 33 phút, 4 người xem có tên, ghi vào kho tạm (không đụng `data/`):
- **Thời gian:** lời gọi model 6–14 giây khi model đã nạp, 35–40 giây khi phải nạp model. Phần không gọi model mất 60–80 ms với kho 500 mục.
- **Tóm tắt:** cả 9 lần đều đúng nội dung ("thử game kinh dị Phòng Số 9, qua màn 2, hứa hát, biệt danh 'mèo hét'"). Có 1 lần bị cắt cụt, trước khi thêm chốt kiểm tra câu cụt.
- **Dữ kiện:** 6 mỗi lần: 4 `self` (sợ ma nhưng vẫn chơi game kinh dị, chưa nuôi mèo thật nhưng có mèo ảo Bánh Bao, thích màu tím, thích tiếng mưa) và 2 `room` (biệt danh "mèo hét", lời hứa hát).
- **Không lưu điều không nên lưu:** không mục nào chứa tên người xem. Chuyện riêng của người xem ("Tuấn mai thi toán") không được lưu.
- **Lỗi đã sửa nhờ chạy thật:**
  - Trước khi sửa prompt, model có ghi việc nhất thời ("chưa ăn tối, sẽ nấu mì") và gộp hai ý vào một dữ kiện. Prompt nay yêu cầu mỗi dữ kiện một ý và không ghi việc nhất thời.
  - Trước khi sửa, một lượt trích xuất chạy sau lượt có model đã ghi đè 5 dữ kiện hoặc thêm 3 bản gần trùng. Sau khi sửa, lượt đó không đổi gì (5 mục được coi là đã biết).
- **Không sinh bản sao:** 3 lần thử, mỗi lần 3 lượt có model liên tiếp trên cùng kho (cùng buổi, rồi buổi khác nói lại y như vậy): luôn đúng 6 dữ kiện, cách viết mới thay cách viết cũ.
- **Đường trích xuất (không model):** tóm tắt có chủ đề và kết quả trò chơi, cùng 3 dữ kiện `self` và 2 dữ kiện `room` đúng, mất 4 ms.

Kiểm thử: `test_consolidation.py` (30 bài; model, embedder và Ollama đều giả).
- Một buổi mẫu cho ra 1 `episode` có ngày và số phút, đúng 2 dữ kiện `self` và 2 dữ kiện `room`, tất cả `active`.
- Ứng viên không có bằng chứng bị bỏ đúng lý do: bịa, nêu tên người xem, câu mệnh lệnh, `room` không có ghi chú làm bằng chứng. Dữ kiện ngắn cần từ chung, một từ nội dung và cùng phủ định.
- Không mục nào chứa tên người xem: có model, model nêu tên trong tóm tắt, model lỗi, không model.
- Tóm tắt không có cơ sở hoặc bị cắt cụt thì được thay bằng bản trích xuất.
- Chạy hai lần không sinh bản sao; buổi khác nói lại y như vậy chỉ thêm `episode`; lượt trích xuất không ghi đè dữ kiện của model.
- Chế độ `review`: mục mới là `pending`.
- Cách viết lại sửa mục cũ; mục ghim giữ nguyên; cùng nghĩa khác chữ được nhận ra nhờ vector; câu trích xuất chỉ cần liên quan.
- Dọn theo hạn, giữ 30 `episode`, cắt theo `max_items`; mục ghim và mục vừa dùng được giữ.
- Lỗi ở câu lệnh thứ 4 thì không ghi gì. Một tiến trình con chết (`os._exit`) giữa transaction: `PRAGMA integrity_check` = ok, kho giữ nguyên.
- Phiên TikTok: hợp nhất ở nền, vector có ngay, ghi chú `viewer` bị xóa cả trên đĩa. Buổi nối lại chỉ có 1 `episode`. Tên người xem còn sau khi khởi động lại.
- `long_memory` tắt và giả lập: không hợp nhất, không lời gọi model.
- Đóng ứng dụng giữa lời gọi model: `close()` xong trong dưới 5 giây, DB nguyên vẹn, có `episode` trích xuất. Đóng ứng dụng thì không gọi model.
- `summarize_session`: model không thấy tên người xem; phòng bận thì dừng và đóng stream.
- `MemoryJournal.begin`: buổi nối lại giữ lúc bắt đầu, quá 2 giờ thì là buổi mới.

Kiểm tra ngược: tắt lần lượt 32 phần, mỗi lần có bài thất bại. Các tệp được khôi phục byte-by-byte (kiểm tra bằng hash).
- Bằng chứng: bằng chứng của dữ kiện, của tóm tắt, câu cụt, cùng phủ định, cần một từ nội dung, so có dấu.
- Lọc: lọc tên, lọc mệnh lệnh.
- Gộp trùng: trùng theo từ, theo vector, câu trích xuất không ghi đè, câu trích xuất so theo tỉ lệ từ chung, câu trích xuất so theo cosine 0,70, một `episode` mỗi buổi, `episode` trích xuất chỉ cập nhật khi buổi dài hơn.
- Chế độ và dọn: `review`, giữ mục ghim, hạn giữ, giữ 30 `episode`, `max_items`.
- Ghi: vector trong cùng lượt, một transaction, đường trích xuất.
- Phiên: xóa ghi chú `viewer`, khôi phục tên, lưu tên, lấy tên từ bình luận, giữ lúc bắt đầu buổi.
- Đóng ứng dụng và model: không gọi model khi đóng, `close()` chờ, che tên trước khi gửi model, dừng khi bận.

Hồi quy: 197 bài (167 bài trước cộng `test_consolidation`) và 6 bài Tk đạt. Hai lệnh replay chạy được. `test_session_notes` sửa một bài vì `MemoryJournal.load` trả thêm `names`. Lệnh đầy đủ:

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory test_consolidation -q
```

Khác với kế hoạch:
- **Bằng chứng chặt hơn "2 từ khóa":** "2 từ khóa" theo `note_terms` của M8.2 bỏ cả "thích", "sợ", "game". Khi đó dữ kiện ngắn như "Miu thích mèo" không bao giờ qua, còn "Miu ghét mèo" chỉ bị chặn nhờ may mắn. Quy tắc nay là 2 từ chung có dấu, ít nhất 1 từ nội dung, và cùng phủ định.
- **Trùng mục dùng cosine 0,80**, theo hiệu chỉnh ở M8.3, thay vì 0,88 trong kế hoạch.
- **Câu trích xuất không ghi đè** mục đã có: kế hoạch ghi "mục mới thắng". Điều này chỉ còn đúng với dữ kiện do model viết.
- **Mục ghim không bị sửa hay dọn.**
- **Ghi chú `viewer` bị xóa khi buổi kết thúc** cả khi `long_memory` tắt (đây là quy tắc của tầng 2, mục 4 kế hoạch). Ngoài điểm này, `long_memory` tắt vẫn giữ nguyên hành vi M8.3.
- **Tên người xem được lưu trong `session_names`** của sổ phiên (cùng tệp, xóa sau 2 giờ như ghi chú vốn đã chứa tên). Mục đích duy nhất là lọc sau khi khởi động lại.

Giới hạn:
- **Bộ lọc tên thiên về bỏ nhầm:** người xem tên "Trà Sữa" sẽ làm mọi dữ kiện về trà sữa của buổi đó bị bỏ. Tên lạ được viết khác đi (viết tắt, bỏ dấu) có thể lọt.
- **Câu đố, bình chọn và tên người xem chỉ nằm trong RAM của buổi:** tên có lưu trên đĩa nên còn sau khởi động lại. Kết quả trò chơi thì không, nên mất nếu ứng dụng khởi động lại giữa buổi.
- **Model đôi khi gán `kind` là `fact` cho cả sở thích.** Chưa ảnh hưởng truy xuất.
- **Chưa đo khi hợp nhất chạy cùng lúc TTS.** Hợp nhất chạy sau buổi và dừng khi phiên mới có bình luận, nên ít khi trùng với TTS.
- **Chưa thử với TikTok LIVE thật.** Các mục `active` chưa có giao diện xem/xóa cho tới M8.5. Trong lúc chờ, mục sai chỉ xóa được bằng SQLite. (Đã có giao diện từ M8.5.)

## M8.5 · Tab Bộ nhớ, cài đặt và xóa (18/11/2026)

Theo [docs/memory-plan.md](docs/memory-plan.md), mục 7 và mốc M8.5.

| Phần | Thay đổi |
|---|---|
| Tab **Bộ nhớ** (`control.html`, `control.mjs`, `control.css`) | Tab mới giữa "Tương tác" và "Quà tặng". Thẻ "Bộ nhớ ngắn hạn" (cặp hỏi–đáp) chuyển từ tab Trực tiếp sang đây. Mọi nội dung được dựng bằng `textContent`, nên chữ trong bộ nhớ không thể chèn HTML. |
| Trạng thái | Bộ nhớ dài hạn bật hay tắt, đang dùng trong buổi live hay không, số mục (đang dùng, chờ duyệt, ghim), model embedding, số mục có vector của model hiện tại, số lượt dùng vector và số lượt chỉ dùng từ khóa, lỗi embedding. Dòng hợp nhất gần nhất: nguồn (model hay trích xuất), số mục thêm, sửa, đã biết, dọn, và từng mục bị bỏ kèm lý do. Nút "Làm mới" và "Tính vector còn thiếu". |
| Ngắn hạn (qua SSE) | Câu AI đã hỏi (thời gian còn cấm, nút "Cho hỏi lại"). Cảm thán và câu mở (số lần trong 10 lời, cụm đang cấm, nút "Cho dùng lại"; chỉ hiện cụm từ 2 lần trở lên). Chủ đề (số lần nhắc trong 10 lời gần nhất, chủ đề đang nghỉ và thời gian còn lại, nút "Cho nhắc lại"). Ghi chú buổi (loại, tuổi, đã nhắc hay chưa, nút "Xóa"). Nút "Xóa toàn bộ ngắn hạn". `RepeatGuard.snapshot` thêm `mentions` cho phần chủ đề. |
| Dài hạn (tải khi mở tab) | Tìm kiếm FTS5 theo tiền tố, không dấu, đ gõ thành d. Lọc theo Nhân vật / Phòng / Buổi live / Mới từ buổi gần nhất. Bộ lọc "Chờ duyệt" và nút duyệt hàng loạt chỉ hiện khi `review_mode` = `review` hoặc còn mục chờ duyệt. Mỗi mục có nội dung, phạm vi, loại, các nhãn "mới", "ghim", "chờ duyệt", "chưa có vector", buổi nguồn, ngày tạo, số lần dùng và lần dùng gần nhất. Mỗi trang 50 mục, có nút "Tải thêm". Danh sách tự tải lại khi một buổi vừa được hợp nhất. |
| Thao tác | Sửa tại chỗ (vector được tính lại ở nền). Ghim / bỏ ghim. Duyệt. Xóa một mục hoặc các mục đã chọn. Xóa theo phạm vi (hỏi xác nhận). Xóa toàn bộ dài hạn (hai bước: hộp xác nhận, rồi gõ "XÓA"; máy chủ cũng từ chối nếu thiếu chữ này). Xuất JSON. Thêm tay một mục Nhân vật hoặc Phòng. Xóa nhật ký phản hồi. |
| Cài đặt | Ba thẻ, áp dụng ngay khi đổi: bộ nhớ dài hạn (`long_memory`, `review_mode`, `recall_per_turn`, `retention_days`, `max_items`), tìm theo nghĩa (`embedding`, `embed_model`, `embed_deadline_ms`), chống lặp (`question_cooldown_min`, `phrase_limit`, `topic_limit`, `topic_rest_min`, khóa mới, mặc định bằng `RepeatGuard.DEFAULTS`, nên không đổi hành vi). |
| API (`avatar_3d.py`, cần `X-Avatar-Token`) | `GET /api/live/memory?scope=&status=&q=&latest=&offset=` trả danh sách và trạng thái. `GET /api/live/memory/export` trả tệp `live-memory.json`. `POST /api/live` nhận thêm `memory_add`, `memory_edit`, `memory_pin`, `memory_approve`, `memory_delete` (danh sách id), `memory_clear` (`scope` hoặc `all` kèm `confirm` = "XÓA"), `memory_reindex`, `clear_response_log`; các thao tác POST vẫn cần đúng `Origin`. Các thao tác đã có từ M8.1–M8.2 (`guard_forget`, `note_forget`, `clear_short_term`) giờ có nút. |
| Kho (`long_memory.py`) | `query`, `search`, `latest_session`, `change`, `clear`, `export`. `apply` sửa được `pinned`. |
| Xóa thật | Sau mọi lần xóa (kể cả bước dọn khi hợp nhất): gộp chỉ mục FTS5 (`optimize`, để từ khóa của mục đã xóa không còn trong các đoạn chỉ mục cũ), rồi `wal_checkpoint(TRUNCATE)`. Cùng với `secure_delete`, chữ của mục đã xóa không còn trong tệp DB hay tệp WAL. Xóa toàn bộ thì thêm `VACUUM`. `response_log.clear()` cắt rỗng `data/telemetry/responses.jsonl`. |
| Mở kho theo yêu cầu | `LiveComments.memory_store()` mở kho cả khi không live và cả khi `long_memory` tắt, để vẫn xem và xóa được (khi đó kho không được đưa vào prompt). Vector cho mục sửa hoặc thêm chỉ được tính khi `long_memory` và embedding đều bật; khi đó embedder được tạo theo yêu cầu, và đổi model thì embedder cũ được thay. |

Kiểm thử:
- `test_memory_tab.py` (14 bài): cài đặt chống lặp được kiểm tra và áp dụng ngay; thêm tay (ghim, có vector, từ chối phạm vi Buổi live hoặc nội dung rỗng hay quá 200 ký tự); sửa (vector mới khác vector cũ, chỉ mục tìm kiếm theo nội dung mới); ghim và duyệt; xóa thật (từ khóa riêng không còn trong `live-memory.sqlite3*`); id phải là số nguyên (`True` không xóa nhầm mục số 1); xóa theo phạm vi và xóa toàn bộ (cần "XÓA"); lọc, tìm không dấu, tìm theo tiền tố, trang 50 mục, "mới từ buổi gần nhất"; trạng thái và xuất (không có vector); `long_memory` tắt thì vẫn sửa được nhưng không gọi Ollama; đổi `embed_model` thì vector cũ không tính, tính lại theo model mới; xóa nhật ký phản hồi; đếm chủ đề. API: thiếu token bị từ chối (403) cho cả GET và xuất; POST thiếu token hoặc `Origin` bị từ chối; xóa toàn bộ qua API thiếu "XÓA" bị từ chối (400).
- `test_tiktok_live_browser.py memory [thư mục ảnh]` (Edge headless, loopback, kho trong thư mục tạm; ảnh chụp không ghi vào `docs/`): tìm "dom dom", xóa một mục, sửa một mục (vector tính lại), thêm tay (có nhãn ghim), xóa theo phạm vi, xóa toàn bộ (gõ sai bị từ chối, đúng thì xóa), đổi `embed_model`, đổi thời gian cấm hỏi lại, "Cho hỏi lại", ba API thiếu token trả 403, chữ có thẻ `<img>` hiện dưới dạng chữ, khổ 390 px không cuộn ngang, không lỗi JavaScript. Bài cũ `test_tiktok_live_browser.py` (không đối số) vẫn đạt; tôi đã sao lưu và khôi phục `docs/control-room-preview.png` mà bài đó ghi đè.
- Soát ảnh chụp đã giúp sửa 5 lỗi bố cục: thẻ cặp hỏi–đáp trống bị ép vào cột 70 px (lỗi có từ trước), checkbox "Chọn cả trang" rộng 120 px, ô chọn chiếm cả hàng, cụm cảm thán mới dùng 1 lần cũng được liệt kê, và khóa buổi không phải mốc thời gian bị hiện thành ngày 1970.

Kiểm tra ngược: tắt lần lượt 18 phần, mỗi lần có bài thất bại (2 phần chỉ bị bắt sau khi bổ sung bài):
- **Xóa thật:** gộp chỉ mục FTS5, checkpoint WAL, `secure_delete`, cắt nhật ký phản hồi.
- **Xác nhận và quyền:** chữ "XÓA" ở máy chủ, chữ người dùng gõ được gửi đi (JS), token cho API GET, id phải là số nguyên.
- **Hành vi:** mục thêm tay được ghim, vector sau khi sửa, không gọi Ollama khi `long_memory` tắt, áp dụng cài đặt chống lặp, tìm theo tiền tố, lọc buổi gần nhất, cờ vector theo model hiện tại, số vector theo model hiện tại, đếm chủ đề.
- **Hiển thị:** nội dung mục hiện dưới dạng chữ (JS; thay bằng `innerHTML` thì bài trình duyệt thất bại).

Trong một lần chạy, Windows khóa `tiktok_live.py` vài giây và script không khôi phục được tệp sau bản sửa tạm. Tôi đã khôi phục bằng tay. Sau đó tôi kiểm tra cả 6 tệp: mẫu gốc của từng bản sửa tạm còn đúng một lần, `tiktok_live.py` vẫn chỉ dùng LF, và các bài đều đạt.

Hồi quy: 211 bài (197 bài trước cộng `test_memory_tab`) và 6 bài Tk đạt. Hai lệnh replay và hai bài trình duyệt đều đạt. Lệnh đầy đủ:

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory test_consolidation test_memory_tab -q
.\env\Scripts\python.exe test_tiktok_live_browser.py memory
```

Khác với kế hoạch:
- **Kiểm thử backend ở tệp riêng** (`test_memory_tab.py`) thay vì `test_tiktok_live.py`. Kiểm thử trình duyệt là hàm `run_memory` trong `test_tiktok_live_browser.py`, chạy bằng đối số `memory`, để không ghi đè ảnh trong `docs/`.
- **Mục thêm tay được ghim tự động**, để lore của người điều hành không bị dọn sau 60 ngày và không bị buổi sau ghi đè. Bỏ ghim được.
- **Xóa toàn bộ là hai bước** (hộp xác nhận rồi gõ "XÓA"), và máy chủ cũng kiểm tra chữ "XÓA".
- **Đổi `embed_model` không tự tính lại vector** khi không live: mục được đánh dấu "chưa có vector" cho tới khi bấm "Tính vector còn thiếu" hoặc mở phiên live kế tiếp (`fill_vectors`).
- **"Mới từ buổi gần nhất"** là các mục của buổi được hợp nhất gần nhất (theo `source_session`), không phải nhãn lưu riêng.

Giới hạn:
- Chưa thử với TikTok LIVE thật, và chưa xem tab trong cửa sổ ứng dụng thật (chỉ trong Edge headless).
- Xuất JSON không kèm vector. Chưa có nhập lại từ JSON (kế hoạch không yêu cầu).
- Tìm kiếm dùng FTS5 theo từ (tiền tố), chưa tìm theo nghĩa.
- Ba tỉ lệ chống lặp trên bảng điều khiển và các trường telemetry thuộc M8.6. (Đã làm ở M8.6.)

## M8.6 · Lời chủ động từ bộ nhớ, telemetry và kịch bản "Buổi thứ hai" (18/11/2026)

Theo [docs/memory-plan.md](docs/memory-plan.md), mục 6 (tương tác theo bộ nhớ), mục 8 (đo lường) và mốc M8.6.

| Phần | Thay đổi |
|---|---|
| Bốn kiểu lời mới (`live_proactive.py`) | `lore` (kể điều nhân vật từng nói về mình, phạm vi `self`), `past_live` (nhắc buổi trước, `episode`, mời trả lời), `open_loop` (lời hứa còn dở: ghi chú `loop` của buổi, hoặc lời hứa `room` từ buổi trước), `running_joke` (trò đùa chung: mục `room` loại `joke` hoặc ghi chú `joke`). Mỗi kiểu nghỉ 300 giây. Trọng số 1–2 ở các bậc yên (`past_live` và `running_joke` từ bậc 2). Brief mang theo đúng điều cần kể (`data.memory`), có câu dự phòng không cần model. |
| Ứng viên (`LiveDirector.memory_candidates`) | Chỉ khi kho dài hạn được gắn (`long_memory` bật), nên kho rỗng hoặc `long_memory` tắt thì planner không bao giờ chọn bốn kiểu này. Bỏ mục đã nhắc trong 10 phút, mục về chủ đề đang nghỉ, và tóm tắt của chính buổi đang live. Mỗi điều được kể tối đa một lần mỗi buổi, trò đùa tối đa hai lần (`JOKE_LIMIT`). Khi lời đã phát, mục được đánh dấu đã dùng (`use_count`, `last_used_ms`, hoặc ghi chú `used_at`). Prompt của lời bộ nhớ không kèm thêm trường `memory`, để một điều không bị nhắc hai lần. |
| Câu hỏi về buổi trước (`long_memory.recall`) | Bình luận có "hôm qua", "buổi trước", "lần trước"… thì tóm tắt buổi gần nhất được coi như khớp hạng nhất. Trước đây "Hôm qua Miu chơi game gì?" không có từ nội dung nào chung với bản tóm tắt nên không kéo ra gì khi không có embedding. |
| Telemetry (`main._directed_turn`) | Mỗi lượt trong `data/telemetry/responses.jsonl` thêm `memory_hits`, `recall_ms`, `embed_ms`, `embed_used` (null khi không có embedder). Các trường `guard_*` và `topic_saturated` đã có từ M8.1. |
| Ba tỉ lệ 30 phút | `LiveDirector.count_guard` đếm mọi lời model đi qua bộ chống lặp; `snapshot()['guard_rates']` cho số lượt, số câu hỏi bị cắt, cảm thán bị cắt, lời trùng (phải thử lại hoặc thay). Thẻ **Sức khỏe** ở tab Trực tiếp hiện ba tỉ lệ dạng "x% (a/n)". |
| Kịch bản "06 · Buổi thứ hai" (`comment_simulator.py`) | Kịch bản có thể mang danh sách `memory` (tối đa 50 mục, có `days_ago`, được kiểm tra). Khi chạy, `LiveComments` dựng một kho trong RAM riêng cho lượt giả lập, đồng hồ theo đồng hồ LIVE, không embedding, đóng khi ngắt giả lập hoặc kết nối TikTok. Kho thật không bao giờ được mở cho giả lập. `long_memory` tắt thì bỏ qua bộ nhớ của kịch bản. Kịch bản 06: 5 bình luận hỏi lại chuyện hôm qua, 12 phút phòng yên, rồi đòi lời hứa hát. Lần mở ứng dụng kế tiếp tự thêm kịch bản này vào `data/comment-scenarios` một lần (dấu `.examples-v3`), không đụng kịch bản đã lưu. |
| Tài liệu | `README.md`: 10 tab, 16 kiểu lời chủ động, mục "Bộ nhớ của nhân vật", 6 kịch bản, lệnh kiểm thử bộ nhớ. `docs/tiktok-live.md`: mục "Bộ nhớ của nhân vật" cho người điều hành. |

Chạy kịch bản 06 qua director (model giả, 15 phút):
- **Lời chủ động:** 109 lời, trong đó 6 lời bộ nhớ đủ cả bốn kiểu, mỗi kiểu cách nhau ≥ 300 giây.
- **Nhắc trong prompt:** trường `memory` có mặt trong 5/120 prompt, không bị nhắc quá nhiều.
- **Câu hỏi về buổi trước:** bình luận đầu tiên có "hôm qua" nhận tóm tắt buổi trước, bình luận thứ hai không nhận (đang nghỉ 10 phút).
- **Giới hạn chỉ tìm theo từ:** không có embedding thì "Bánh Bao của Miu khỏe không?" không tìm ra mục mèo ảo Bánh Bao, vì không dấu "bao" là từ dừng (như "bao nhiêu"). Có bge-m3 thì mục này được tìm theo nghĩa.

Chạy thật với model hội thoại (`linh-local-…`, kho giả lập trong RAM, không đụng `data/`, 3 vòng × 4 kiểu cùng câu "Hôm qua Miu chơi game gì vậy?"):
- **Thời gian:** 2–3,5 giây mỗi lời (lần đầu 30 giây vì nạp model).
- **Bám điều đã nhớ:** lời bám đúng điều đã nhớ: kể đúng "qua màn 2", tỉ số 14–6, "mèo hét", không bịa chuyện mới. Bình luận "Hôm qua…" được trả lời đúng game.
- **Một lần thêm thắt:** một lời `running_joke` tự thêm tình huống "lại có người vào xem". Tôi đã thêm vào chỉ dẫn "không bịa chuyện vừa xảy ra trong phòng"; ba lần chạy lại không còn.
- **Câu hỏi tu từ:** `open_loop` và `running_joke` (không mời trả lời) vẫn thường kết thúc bằng câu hỏi tu từ ("…nhỉ?") dù đã dặn "không đặt câu hỏi". Xem phần giới hạn.

Kiểm thử: `test_memory_lines.py` (11 bài).
- **Planner và ứng viên:**
  - Không có lời bộ nhớ khi không gắn kho hoặc kho rỗng (30 phút).
  - Với kho có dữ liệu (60 phút): đủ bốn kiểu; mỗi kiểu cách nhau ≥ 300 giây; mỗi điều một lần, trò đùa đúng hai lần; `use_count` của mỗi mục bằng đúng số lần được kể.
  - Brief mang điều nhớ, có câu dự phòng, và prompt không lặp lại điều đó.
  - Lời bị bỏ (trùng) không bị tính là đã dùng.
  - Ứng viên bỏ tóm tắt của chính buổi, bỏ chủ đề đang nghỉ và mục vừa dùng.
  - Ghi chú `loop` và `joke` của buổi cũng thành ứng viên.
- **Telemetry:** ba lượt bình luận qua `_directed_turn` ghi đủ `memory_hits`, `recall_ms`, `embed_used`; cảm thán dùng lần thứ ba bị cắt và được đếm; tỉ lệ hết hạn sau 30 phút.
- **Kịch bản 06:**
  - Qua director: tóm tắt buổi trước tới đúng bình luận, có ít nhất ba kiểu lời bộ nhớ, đúng giãn cách, kho thật không được tạo, kho giả lập đóng khi ngắt.
  - `long_memory` tắt: không có bộ nhớ nào ngoài buổi.
  - Kiểm tra `memory` của kịch bản.
- `test_comment_simulator`: số kịch bản mẫu 5 → 6.

Kiểm tra ngược: tắt lần lượt 18 phần, mỗi lần có bài thất bại; các tệp được khôi phục byte-by-byte, có kiểm tra bằng hash.
- **Planner:** cần ứng viên, giãn cách 5 phút, một lần mỗi buổi, trò đùa hai lần, planner đếm điều đã kể.
- **Director:** đánh dấu đã dùng khi phát, không truy xuất cho lời bộ nhớ, bỏ tóm tắt của chính buổi, bỏ chủ đề đang nghỉ.
- **Truy xuất:** "hôm qua" tìm buổi gần nhất.
- **Giả lập:** kho giả lập theo đồng hồ LIVE, chỉ khi `long_memory` bật, đóng khi ngắt; kịch bản truyền `memory`; kiểm tra `memory`.
- **Telemetry và tỉ lệ:** đếm tỉ lệ, ghi telemetry, cửa sổ 30 phút.

Hai lần kiểm tra ngược đầu bỏ sót:
- Giới hạn "một lần mỗi buổi" được kiểm tra ở cả planner lẫn director, nên tắt một chỗ thì chỗ kia vẫn chặn. Tôi bỏ bản trùng trong planner.
- Bài planner để truy xuất của các lời khác cũng đánh dấu mục, nên không thấy được tác dụng của bước đánh dấu khi phát. Bài giờ tắt truy xuất (`recall_per_turn = 0`) và so chính xác `use_count`.

Hồi quy: 222 bài (211 bài trước cộng `test_memory_lines`) và 6 bài Tk đạt. Hai lệnh replay và hai bài trình duyệt đạt; `docs/control-room-preview.png` được sao lưu và khôi phục. `data/live-memory.sqlite3` vẫn chưa được tạo trong suốt M8. Lệnh đầy đủ:

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory test_consolidation test_memory_tab test_memory_lines -q
.\env\Scripts\python.exe test_tiktok_live_browser.py memory
```

Khác với kế hoạch:
- **`open_loop` lấy cả lời hứa của buổi trước** (mục `room` loại `promise`), không chỉ việc dở của buổi đang live: lời hứa trong kho dài hạn chỉ dùng được qua kiểu này.
- **Thêm dấu hiệu "hôm qua / buổi trước"** trong truy xuất, vốn không có trong kế hoạch.
- **Ba tỉ lệ được tính từ bộ đếm trong RAM** của director, không đọc lại `responses.jsonl`, nên mất khi khởi động lại.
- **Giả lập vẫn không có embedding.** Kịch bản 06 thử đường tìm theo từ.

Giới hạn:
- **Câu hỏi tu từ:** model local hay kết thúc lời không mời trả lời bằng câu hỏi tu từ. Muốn cắt cưỡng bức thì phải đổi hành vi mọi lời chủ động (cả `persona_bit`, `story` có từ trước), nên để lại.
- **Từ dừng không dấu:** khi không có embedding, các từ bị coi là từ dừng sau khi bỏ dấu ("bao", "ma") làm sót vài câu hỏi ngắn.
- **Ba tỉ lệ:** chưa có ngưỡng cảnh báo; cần một buổi thử có người giám sát để chỉnh các ngưỡng 0,6 / 0,7 theo mục 10 của kế hoạch.
- **Chưa thử với TikTok LIVE thật**, cả bộ M8.

## M9 · AI Brain: động tác đa dạng và lọc bình luận bằng model quyết định d3 (18/11/2026)

Trước đây mọi lời LIVE (trả lời bình luận, lời chủ động, công bố kết quả) đều dùng một cue chung `Phản hồi LIVE`. Giờ mỗi lời chọn một động tác trong danh sách **Hành động AI → VRMA** (`data/avatar-actions`), và bình luận spam/icon/emoji bị bỏ qua trước khi director chọn.

- **Model quyết định `d3`** (Ollama, qwen3.5 4,8B, khả năng `decision`): không nhận `chat`/`generate`, chỉ nhận `POST /v1/systemone` với `questions` kiểu `choice` (chấm điểm nhãn theo `criteria`) hoặc `noul` (xác suất có/không). Khoảng 0,1 giây mỗi lần khi đã nạp; lần nạp đầu khoảng 20 giây, nên `main._setup_decider` làm nóng ở luồng nền. Đổi model bằng biến môi trường `LIVE_DECIDER_MODEL` (để trống thì tắt). Model chưa cài: chỉ dùng quy tắc.
- **`live_actions.py`:**
  - `Decider`: client cho `/v1/systemone`. Lỗi ba lần liên tiếp thì nghỉ 60 giây.
  - `ActionChooser`:
    - Chỉ chọn hàng `enabled` có file VRMA còn tồn tại; động tác bị tắt hay bị xóa không bao giờ được chọn.
    - Bỏ các động tác của 3 lời gần nhất (cửa sổ tự thu hẹp khi thiếu), không bao giờ lặp liền kề khi còn động tác khác.
    - `d3` xếp hạng theo lời nói, cảm xúc, loại lượt và `move`. Động tác được gắn đúng cảm xúc của lời được cộng điểm. "Đứng yên" chỉ được chọn khi xác suất ≥ 0,5 và không hai lần liền; khi đó dùng cue chung.
    - Không có model, hoặc model trả lời chậm/lỗi: quy tắc chọn theo thứ tự cùng cảm xúc → động tác gắn `neutral` → dùng ít nhất. Danh sách rỗng: cue chung `Phản hồi LIVE` như cũ.
  - **Không làm chậm lời nói:** `start()` gửi `d3` ở luồng nền ngay khi có lời. Cue là `PendingCue` có thể gọi; `speak` chỉ gọi nó ở `on_start` (lúc audio bắt đầu, sau khi TTS đã tổng hợp). Lúc đó nếu `d3` chưa xong thì chờ thêm tối đa 80 ms, rồi dùng lựa chọn của quy tắc. Trên đường trả lời không có lời gọi model sinh chữ nào mới.
  - `noise_reason`: bỏ bình luận chỉ có icon/emoji/dấu, chỉ có số (sau bình chọn 2048/poll/quiz nên phiếu "1", "2" vẫn được tính), một ký tự lặp ("aaaa", "kkkkk"), và xin follow/tương tác chéo ("follow mình đi", "tương tác chéo", "ib em"). Không bắt "mình mới follow chị nè".
  - `CommentScreen`: hỏi `d3` hai câu `noul` (spam? đáng trả lời?) ở luồng nền cho mỗi bình luận vào hàng đợi.
- **`tiktok_live.py`:**
  - `receive` loại bình luận nhiễu theo quy tắc (audit `noise_<lý do>`).
  - `_screened` bỏ khỏi hàng đợi những bình luận có spam ≥ 0,85 mà điểm đáng trả lời < 0,5 (audit `spam_model`). Bình luận do operator chọn tay thì không bị bỏ.
  - Bình luận đang được sàng lọc chờ tối đa 1,5 giây (`SCREEN_WAIT`); sàng lọc lỗi hoặc chậm thì bình luận vẫn được trả lời.
  - Bình luận né (`_deflect`, ví dụ `off_platform`) và bình luận nhận quà (`gift_claim`) giữ đường xử lý cũ.
- **`live_director.pick`:** cộng `16 × (worth − 0,5)` vào điểm, nên bình luận có nội dung được ưu tiên hơn câu vu vơ.
- **`main.py`:**
  - `_directed_turn` dùng `_live_cue(text, emotion, kind, move)`; lời chào người mới và lời cảm ơn nhóm cũng vậy.
  - Telemetry thêm `action`, `action_id`, `action_source` (`model`/`rule`/`generic`).
  - Quà tặng giữ nguyên `gift_cue` và động tác cấu hình trong `gift_interactions`; chat riêng giữ thẻ `(cảm xúc, hành động)`.
- **Thử với `d3` thật và 19 động tác thật của bạn:**
  - Chào → Wave; ngạc nhiên → Bất ngờ; tiếc → Cúi người; khen → Happy dance; rủ chơi → Háo hức.
  - Khoảng 3/10 câu trung tính đứng yên. Cue sẵn sàng ngay khi audio bắt đầu.
  - Sàng lọc: "chị ơi hôm nay chơi game gì?" spam 0,04 / đáng trả lời 0,95; "chị xinh quá" và "hi" được giữ. Quảng cáo bán hàng có spam ≈ 0,87 nên bị bỏ; "tim tim ❤️" (0,74) được giữ.
- **Test `test_live_actions.py` (15 bài):**
  - Bộ chọn: khớp cảm xúc, không lặp liền kề, xoay vòng trong cửa sổ, rỗng thì dùng cue chung, bỏ hàng tắt hoặc mất file.
  - Model được dùng nhưng không lặp; đứng yên không hai lần.
  - Model chậm hoặc lỗi không làm chậm cue; nghỉ sau ba lỗi; `installed`.
  - Quy tắc nhiễu; sàng lọc bỏ spam và xếp theo điểm đáng trả lời; sàng lọc lỗi giữ bình luận; ngưỡng.
  - Ba bài qua `answer_live_comment`: sáu lời có ít nhất 3 động tác khác nhau, không lặp liền kề và được ghi vào telemetry; `d3` giả quyết định đúng động tác; danh sách rỗng dùng cue chung.
  - Kiểm tra ngược: bỏ điểm `worth` khỏi `pick` thì bài xếp hạng thất bại.

Hồi quy: 237 bài (222 bài trước cộng 15 bài `test_live_actions`) và 6 bài Tk đạt. Lệnh đầy đủ:

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory test_consolidation test_memory_tab test_memory_lines test_live_actions -q
.\env\Scripts\python.exe -m unittest test_desktop_loading -q
```

Giới hạn:
- Chưa thử với TikTok LIVE thật và chưa xem động tác trên avatar.
- `d3` và model trò chuyện cùng chạy trên GPU; nếu thiếu VRAM, `d3` có thể bị đẩy ra và nạp lại chậm. Khi đó quy tắc thay thế, không làm chậm lời nói.
- Các động tác đều đang gắn cảm xúc `neutral`, nên cộng điểm theo cảm xúc chưa có tác dụng. Gắn cảm xúc trong tab VRMA để quy tắc dự phòng khớp hơn.
- Các ngưỡng 0,85 / 0,5 / 1,5 giây cần chỉnh lại sau một buổi thử có người giám sát.

## M9.1 · Đung đưa khi nói, có công tắc và cài đặt (18/11/2026)

Kiểu VTuber như Neuro-sama: thân nghiêng qua lại, đầu nghiêng ngược pha và gật theo giọng. Đây là chuyển động tính bằng code, không phải clip VRMA.

- **`avatar_web/sway.mjs` (`Sway`):**
  - Sóng nghiêng khoảng 0,4 Hz, ghép hai tần số nên không đều; thêm sóng xoay nhẹ và cú gật theo độ mở miệng.
  - Tác động lên `spine`, `chest`, `neck`, `head`; không đụng `hips` để chân không trượt.
  - Trọng số chuyển mượt (khoảng 0,25 giây): đang nói thì 1; lúc nghỉ thì bằng mức "Đung đưa lúc nghỉ"; khi có động tác VRMA (đang tải, đang chờ hay đang chạy) hoặc idle VRMA thì 0. Tắt hẳn ở chế độ giảm chuyển động.
- **`avatar_web/app.mjs`:**
  - Đung đưa được cộng sau `mixer.update` và gỡ ra trước lần cập nhật mixer kế tiếp (`restoreSway`). Nhờ vậy các xương mà clip không có track không bị cộng dồn.
  - Câu "neutral" (cue `id=None`, gồm câu d3 chọn đứng yên) đung đưa suốt câu. Câu có hành động thì VRMA giữ nguyên; xong động tác mà vẫn còn nói thì đung đưa quay lại.
  - `avatarDiagnostics()` thêm `sway`, `swayEnabled`, `swayRoll`.
- **Cài đặt (Studio → Chuyển động → "Đung đưa khi nói"):**
  - Công tắc, Cường độ (0–200%), Nhịp (×0,5–×2), Đung đưa lúc nghỉ (0–100%). Có dòng hiện giá trị; khi tắt thì các thanh bị khóa.
  - Chỉnh thanh là thấy ngay; nút "Lưu cài đặt animation" lưu vào `data/avatar-preferences.json`, nên trang Sân khấu/OBS cũng dùng sau khi tải lại.
- **`avatar_3d.py`:**
  - `SWAY_DEFAULTS` (bật, 1, 1, 0,3) và `sway_preferences` kiểm tra kiểu và khoảng giá trị.
  - Client cũ gửi thiếu trường thì giữ giá trị đã lưu; giá trị sai trả 400 và không ghi gì.
- **Test:**
  - `test_avatar_sway.py` (5 bài): mặc định, giữ giá trị, từ chối giá trị sai, lưu và đọc lại qua HTTP thật, client cũ.
  - `test_avatar_sway_browser.py` (Edge headless, model mẫu):
    - lúc nghỉ ở mức 30%;
    - câu neutral đung đưa đủ, thân nghiêng cả hai phía;
    - VRMA chạy thì đung đưa về 0 và quay lại sau đó;
    - cường độ đổi ngay khi chỉnh;
    - công tắc tắt được, lưu lại và vẫn tắt sau khi tải lại.

Hồi quy:
- 242 bài unit (237 cộng 5 bài `test_avatar_sway`) và 6 bài Tk đạt; `test_avatar_sway_browser.py` đạt.
- Kiểm tra ngược: bỏ điều kiện "VRMA đang chạy thì về 0" trong `sway.mjs` thì bài trình duyệt thất bại đúng chỗ.
- Hai bài trình duyệt cũ hỏng từ trước, không do M9.1:
  - `test_avatar_interaction_browser.py` gọi phase `reminder`, phase này không có trong `INTERACTION_PHASES`;
  - `test_avatar_browser.py` điền `#idleInterval` khi bảng cài đặt đang ẩn (mặc định bị ẩn).

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory test_consolidation test_memory_tab test_memory_lines test_live_actions test_avatar_sway -q
.\env\Scripts\python.exe -m unittest test_desktop_loading -q
.\env\Scripts\python.exe test_avatar_sway_browser.py
```

Giới hạn:
- Biên độ được chỉnh trên model mẫu; mỗi VRM có tỉ lệ xương khác nhau, nên cần xem trên model thật và chỉnh Cường độ.
- Nếu có VRMA "Lúc nói", đung đưa cộng chồng lên clip đó; giảm Cường độ nếu thấy quá nhiều.
- Trang Sân khấu đang mở chỉ nhận cài đặt mới sau khi tải lại.

## M9.2 · Công tắc model quyết định d3 để giảm tải máy (19/11/2026)

Thêm cài đặt LIVE `decider` (bật/tắt) và `decider_model` (mặc định `d3`), trong **Phòng điều khiển → AI và tính cách → Model quyết định (d3)**. Cài đặt áp dụng ngay, kể cả khi đang live; biến môi trường `LIVE_DECIDER_MODEL` của M9 bị bỏ.

- **Tắt:** model được gỡ khỏi Ollama (`/api/generate` với `keep_alive: 0`, giải phóng khoảng 6,3 GB VRAM) và không còn lời gọi `d3` nào.
  - Chỉ gỡ khi model có trong `ollama ps`, để không bao giờ nạp model chỉ để gỡ.
  - Lúc khởi động mà công tắc tắt: model không được nạp.
- **Bật:** model được nạp và làm nóng ở luồng nền (khoảng 3 giây nếu đã có sẵn trên đĩa, lần đầu khoảng 20 giây).
  - Chỉ gắn vào bộ chọn động tác và bộ sàng lọc bình luận sau khi đã nạp xong; trong lúc nạp vẫn dùng quy tắc.
  - Đổi tên model thì gỡ model cũ.
  - Model chưa cài → trạng thái "Chưa cài"; nạp lỗi → "Không nạp được". Cả hai đều dùng quy tắc, có thông báo, và thử lại ở lần lưu sau.
- **Thay thế khi tắt (cũng dùng khi d3 trả lời chậm):**
  - **Động tác:** `intents_of` / `intent_rows` / `ActionChooser.keyword_pick`.
    - Từ khóa trong lời nói (có dấu, vì đó là lời của model) cho ra ý định: chào, cảm ơn, ngạc nhiên, cười, háo hức, buồn, suy nghĩ, ngại, mệt, oẳn tù tì, ngầu, bắn.
    - Ý định được đối chiếu với tên động tác đã bỏ dấu ("Vẩy tay" → `vay`). Không có từ khóa thì dùng loại lượt (chào người mới → chào), rồi cảm xúc của lời.
    - Không khớp gì thì dùng quy tắc M9 (cùng cảm xúc, ít dùng nhất). Vẫn xoay vòng và không lặp liền kề.
    - Telemetry `action_source` có thêm giá trị `keyword`.
  - **Bình luận:** bộ lọc nhiễu M9 vẫn chạy (icon/emoji, số, ký tự lặp, xin follow).
    - `rule_worth` chấm điểm "đáng trả lời" (0..1) cho mỗi bình luận vào hàng đợi khi không có bộ sàng lọc d3: câu hỏi gõ không có "?", có nội dung, lời chào, nhiều icon.
    - Hàm này chỉ cộng những gì `LiveDirector.pick` chưa tính: dấu "?", tên nhân vật và độ mới đã có điểm riêng. Bản đầu cộng hai lần nên làm hỏng bài "bình luận mới thắng bình luận cũ đúng chủ đề"; đã sửa.
- **Mã:**
  - `live_actions.Brain` làm việc bật/tắt ở luồng nền, theo thứ tự, theo thế hệ (đổi nhanh hai lần thì chỉ lần cuối có hiệu lực). `Decider.unload`.
  - `LiveComments.attach_screen`: tắt sàng lọc thì bỏ cờ `_screening` để bình luận không phải chờ.
  - `snapshot()['brain']` gồm trạng thái, số lần gọi và thời gian lần cuối.
  - `main._setup_decider` tạo `Brain` từ cài đặt LIVE.
  - Phòng điều khiển: thẻ có công tắc, ô tên model và dòng trạng thái. Lý do bỏ qua `noise_*`/`spam_model` có nhãn tiếng Việt.
- **Thử với Ollama thật:** bật thì `d3` vào `ollama ps` sau 3,3 giây và bộ sàng lọc được gắn; tắt thì `d3` rời `ollama ps` ngay và bộ sàng lọc được gỡ.
- **Test:**
  - `test_live_brain.py` (11 bài):
    - từ khóa với đúng 19 tên động tác thật ("bạn" không bị hiểu thành "bắn");
    - xoay vòng giữa bốn động tác vẫy tay;
    - thứ tự điểm `rule_worth`;
    - `Brain` bật/tắt/gỡ, không nạp chỉ để gỡ, model chưa cài, nạp lỗi rồi thử lại, đổi model;
    - kiểm tra cài đặt và áp dụng khi đang kết nối;
    - điểm theo quy tắc khi không có d3, nhả bình luận đang chờ sàng lọc.
  - `test_live_brain_browser.py` (Edge headless): thẻ hiện "Đang chạy"; tắt thì gỡ model và bỏ bộ sàng lọc; bật lại thì gắn lại; đổi sang model chưa cài thì báo "Chưa cài".
  - `test_live_actions.py`: nguồn của lời "Chào!" khi model chậm giờ là `keyword` (Vẫy tay).
- Hồi quy: 253 bài unit (242 cộng 11 bài `test_live_brain`) và 6 bài Tk đạt; `test_live_brain_browser.py` đạt.

```powershell
.\env\Scripts\python.exe -m unittest test_live_director test_live_store test_live_game test_live_outputs test_startup test_voice_settings test_audio_playback test_tiktok_live test_gift_interactions test_comment_simulator test_avatar test_response_log test_live_memory test_context test_session_notes test_live_proactive test_long_memory test_consolidation test_memory_tab test_memory_lines test_live_actions test_avatar_sway test_live_brain -q
.\env\Scripts\python.exe -m unittest test_desktop_loading -q
.\env\Scripts\python.exe test_live_brain_browser.py
```

Giới hạn:
- Từ khóa chỉ nhận ra các ý định đã liệt kê trong `INTENTS`. Động tác đặt tên lạ (ví dụ "Gaow") chỉ được chọn qua quy tắc xoay vòng.
- Điểm theo quy tắc không nhận ra spam có câu chữ bình thường; khi tắt d3, những bình luận đó vẫn có thể được trả lời. Bộ lọc né chủ đề cũ (`off_platform`…) vẫn chạy.
- Model chính và `bge-m3` không bị ảnh hưởng; công tắc này chỉ gỡ model quyết định.

## M9.3 · Khi tắt d3, model trò chuyện tự chọn động tác (19/11/2026)

Khi d3 tắt hoặc chưa nạp xong, model trò chuyện (không phải d3) chọn động tác cùng với biểu cảm, trong chính JSON trả lời LIVE. Biểu cảm vẫn do model này chọn như trước.

- **Định dạng:** thêm trường tùy chọn `motion` vào JSON có schema của lời LIVE, là enum gồm `Neutral` và tên các động tác đang bật. Mình dùng trường JSON thay cho thẻ `(biểu cảm, hành động) lời` vì đường LIVE đã trả JSON được ép schema; ép bằng schema chắc hơn là đọc thẻ trong chữ, và thẻ không thể bịa tên động tác. Đường chat riêng vẫn dùng thẻ như cũ.
- **`live_director.py`:** `output_schema(ids, motions)`, `validate_plan(..., motions=)` và lớp `Plan`, vẫn là `(lời, biểu cảm, move)` nên mọi chỗ unpack cũ không đổi, thêm thuộc tính `.motion`. Tên động tác lạ chỉ bị bỏ qua, không làm hỏng lời.
- **`main.py`:** `_model_motions()` chỉ bật khi d3 không quyết định; prompt thêm `MOTION_INSTRUCTION` (chọn đúng tên trong danh sách, `Neutral` khi không cần, đổi động tác giữa các lượt). Lời chủ động nạp sẵn và lời thử lại do trùng cũng mang `motion`.
- **`live_actions.py`:** `ActionChooser.start(..., motion=)` ưu tiên lựa chọn của model: tên khớp (không phân biệt dấu/hoa), động tác phải đang bật, không lặp lại động tác vừa phát, còn `Neutral` thì dùng cue chung. Không hợp lệ thì rơi xuống từ khóa rồi quy tắc. Telemetry `action_source` có thêm `llm`.
- **Khi d3 bật:** model trò chuyện không được hỏi `motion`, d3 vẫn quyết định như M9.
- **Test (263 bài + 6 Tk đạt):** schema/validate, chooser theo model, hai bài qua `answer_live_comment` (d3 tắt: model chọn Vẫy tay → Bất ngờ → Neutral; d3 bật: không có trường `motion`).
- **Chưa thử với model thật:** Ollama không chạy lúc kiểm tra, nên chưa biết model trò chuyện chọn động tác tốt tới đâu.

## M10 · Tốc độ và tài nguyên: mục 3, 4, 7, 8, 9 của báo cáo (19/11/2026)

- **Mục 9 · Đo đúng chỗ.** Lời LIVE thường được sinh trên luồng phụ (trả lời trước, túi lời chủ động), nên trước đây telemetry không có số đo của Ollama. Ngoài ra code cũ chỉ đọc số đo khi phản hồi là `dict`, trong khi client ollama trả về object. Giờ `ollama_metrics()` đọc được cả hai dạng. `Plan.metrics` mang số đo theo lời đáp và lượt ghi chúng vào `responses.jsonl`: `prompt_tokens`, `prompt_eval_ms`, `output_tokens`, `eval_ms`, `load_ms`, `llm_server_ms`, `eval_tok_s`, `prompt_tok_s`, `llm_ms` (thời gian thực), `llm_attempts`, `plan_background`, `system_chars`, `context_chars`; lần thử lại do trùng ghi `retry_llm_ms`.
- **Mục 4 · Prefix cache.**
  - `KEEP_ALIVE` mặc định -1 cho mọi lời gọi model trò chuyện (lời LIVE, ghi chú, tóm tắt buổi, chat, nạp lúc khởi động) để không phải nạp lại model sau lúc phòng vắng. Khi thoát, ứng dụng gỡ model (`keep_alive=0`). Đặt biến `LINH_KEEP_ALIVE` (ví dụ `15m`) nếu muốn khác.
  - Persona trong `data/chat-settings.json` rút từ 4.751 xuống 1.602 ký tự; bản gốc ở `data/chat-settings.before-m10.json`.
  - Đặt `OLLAMA_NUM_PARALLEL=2` (biến môi trường người dùng) để mỗi worker giữ slot cache riêng. Phải khởi động lại Ollama mới có hiệu lực.
  - Phần cố định (luật LIVE và persona) vốn đã nằm ở đầu system prompt; phần thay đổi nằm trong tin nhắn user.
- **Mục 7 · TTS.**
  - `cfg_scale` hạ từ 1,35 xuống 1,1.
  - `CachingVoice` lưu âm thanh câu mẫu xuống `data/tts-cache/<chữ ký giọng>/`. Chữ ký là hash của các cài đặt làm đổi giọng; khóa ElevenLabs không đi vào hash. Đổi giọng hoặc thông số thì bắt đầu cache mới.
  - Câu mẫu gồm câu đệm, câu né (`deflect.json`), câu dự phòng khi model chậm, câu trả lời "quà được xác nhận riêng" và lời cảm ơn quà không có `{viewer}`.
  - Mỗi lần mở ứng dụng tổng hợp tối đa 12 câu mới; các câu còn lại được lưu lần đầu chúng được nói trọn. Câu bị ngắt giữa chừng không được lưu.
- **Mục 8 · Avatar.**
  - Trang Sân khấu vẽ 30 FPS với `pixelRatio` 1; Studio giữ nguyên. Có thể đổi bằng `stage.html?fps=60&pr=2`.
  - `avatarDiagnostics()` có thêm `frameCap`, `pixelRatio` và `framesDrawn`.
  - Đo trên Edge headless với GPU thật: Sân khấu 29,9 FPS, canvas 540×960; Studio 56 FPS, canvas 810×1440.
  - Hướng dẫn NVENC nằm ở `docs/tiktok-live.md`.
- **Mục 3 · Thay d3.**
  - `decider` mặc định tắt. Động tác do model trò chuyện chọn (M9.3). Bình luận được chấm bằng `live_actions.EmbedScreen`: vector bge-m3 đã có sẵn từ lúc bình luận vào hàng (prefetch cho truy xuất), cộng hai hồi quy logistic trong `data/comment-screen.json`.
  - `Embedder.wait()` chờ vector mà không ghi nhận kết quả, nên một lần trễ ở đây không làm hỏng truy xuất sau đó.
  - Huấn luyện bằng `tools/train_comment_screen.py`: d3 gán nhãn mọi bình luận đã thấy (lưu cache ở `data/comment-screen-labels.jsonl`), cộng nhãn tay trong `tools/comment_screen_seed.jsonl`.
  - Kết quả với 675 bình luận, kiểm tra chéo 5 phần:
    - "đáng trả lời": tương quan 0,62 với d3, đúng 75,6% ở ngưỡng 0,5;
    - "spam": đúng 81%;
    - quyết định bỏ bình luận (spam ≥ 0,85 và worth < 0,5) chỉ trùng với d3 ở 14 trên 38 trường hợp.
  - Vì kết quả bỏ bình luận chưa đáng tin, bộ lọc vector chỉ chấm điểm `_worth`/`_spam` cho `pick` và **không bao giờ bỏ bình luận** (`drops = False`). `noise_reason` vẫn bỏ bình luận chỉ có icon, chỉ có số, ký tự lặp và xin follow.
  - Không có vector hoặc chưa có model đã huấn luyện thì dùng `rule_worth` như M9.2. Trạng thái `brain.screen` cho biết đang dùng `d3`, `embed` hay `rule`.
  - Đo thật: tạo vector 10–14 ms, phân loại dưới 0,1 ms. Không dùng thêm VRAM; tắt d3 giải phóng khoảng 6,3 GB.
- **Test:**
  - `test_performance_m10.py` (13 bài): số đo Ollama, `keep_alive`, cache giọng trên đĩa (qua lần khởi động mới, đổi cài đặt, giới hạn, câu bị ngắt), câu mẫu, `Embedder.wait`, bộ lọc vector (không bỏ bình luận, rơi về quy tắc).
  - `test_live_brain.py`: cập nhật vì mặc định mới.
  - `test_startup.py`: nạp với `KEEP_ALIVE` và gỡ model khi thoát.
  - Hồi quy: 315 bài unit đạt.

```powershell
.\env\Scripts\python.exe -m unittest test_performance_m10 test_live_brain test_live_actions test_startup -q
.\env\Scripts\python.exe tools\train_comment_screen.py
```

Giới hạn:
- Chưa đo trên một buổi LIVE thật. Telemetry mới sẽ cho biết lời đáp chậm do prefill hay do sinh token, và `OLLAMA_NUM_PARALLEL=2` có thực sự giúp không.
- Persona rút gọn chưa được nghe thử trên live; muốn quay lại thì chép bản `before-m10`.
- Bộ lọc vector học từ nhãn của d3 (vốn cũng có nhiễu) trên khoảng 600 bình luận. Nên chạy lại công cụ huấn luyện sau vài buổi live để có thêm dữ liệu; bật lại d3 một lúc để gán nhãn bình luận mới.

## M11 · Xem và xóa toàn bộ bộ nhớ theo phiên (20/11/2026)

Yêu cầu: thấy toàn bộ bộ nhớ của AI (ngắn hạn, dài hạn), xóa từng mục, xóa theo phiên (mỗi lần bấm Kết nối là một phiên), reset toàn bộ. Đặt trong tab **Bộ nhớ** của bảng điều khiển web.

| Phần | Thay đổi |
|---|---|
| Phiên | `LiveStore.sessions` (một hàng mỗi lần Kết nối) có thêm cột `memory_session` ('live-<ms>' của bộ nhớ ngắn và dài hạn), ghi khi kết nối. Phiên trước M11 được nối với mục dài hạn có `source_session` bắt đầu trong khoảng 2 giây trước đến 15 giây sau lúc phiên mở. Khoảng thời gian của phiên là từ lúc mở tới lúc ngắt + 30 giây, không chồng lên phiên sau. |
| Xem | `GET /api/live/memory/sessions`: mỗi phiên kèm số sự kiện theo loại, lượt trong nhật ký phản hồi, lời và ghi chú ngắn hạn còn trên đĩa, số mục dài hạn. `GET /api/live/memory/session?id=`: nội dung chữ (mục dài hạn, lời đã nói, ghi chú, bình luận và lời đáp trong nhật ký, cặp hỏi–đáp nếu đang kết nối). `GET /api/chat/memory`: các điều "AI nhớ gì về bạn" của chat riêng và số tin nhắn lịch sử. |
| Xóa một phiên | `memory_session_delete`: cặp hỏi–đáp, sổ lời, ghi chú trong RAM (`LiveDirector.forget_between`) và trên đĩa (`MemoryJournal.forget_between`), mục dài hạn có cùng `memory_session`, sự kiện, biên nhận quà, điều đã biết về người xem từ sự kiện của phiên và người xem chỉ thấy trong phiên (`LiveStore.delete_session`), lượt LIVE trong `responses.jsonl` (`response_log.remove_between`), lịch sử của chế độ cũ trong `tiktok-live-conversation.sqlite3` và `comment-simulation-conversation.sqlite3`. Phiên đang kết nối giữ lại hàng phiên, chỉ xóa nội dung. Từ chối khi đang hợp nhất bộ nhớ dài hạn của phiên vừa ngắt. |
| Xóa từng mục | Có sẵn: cặp hỏi–đáp, ghi chú, mục chống lặp, mục dài hạn. Mới: mục dài hạn ngay trong chi tiết phiên, từng điều "AI nhớ gì về bạn" (`chat_memory_delete`). |
| Reset | `memory_reset` (gõ XÓA): bộ nhớ ngắn hạn trong RAM và trên đĩa, toàn bộ dài hạn, mọi phiên, sự kiện, hồ sơ người xem, nhật ký phản hồi, lịch sử hai chế độ LIVE cũ, lịch sử chat riêng và các điều đã nhớ (`memory_admin.reset_chat`, có VACUUM). Giữ cài đặt và danh sách người xem đã từ chối ghi nhớ. Chỉ chạy khi đã ngắt kết nối và không có lượt chat đang chạy (`history_gate`). |
| Giao diện | Thẻ "Các phiên LIVE" (Xem/Ẩn chi tiết, Xóa phiên), "Chat riêng · AI nhớ gì về bạn", "Reset toàn bộ bộ nhớ" trong `control.html`, `control.mjs`, `control.css`. |

Test:
- `test_memory_sessions_m11.py` (8 bài): xóa phiên trong `LiveStore` (giữ phiên khác và danh sách từ chối), khoảng thời gian trong sổ lời, xóa lượt nhật ký theo khoảng, `forget_between` của director, liệt kê, chi tiết, xóa một phiên và reset qua `LiveComments`, chờ hợp nhất, bộ nhớ chat riêng.
- `test_memory_sessions_browser.py` (chạy tay, Edge headless, dữ liệu tạm): liệt kê 2 phiên, xem chi tiết, xóa phiên, xóa một điều đã nhớ, reset.
- Hồi quy: 323 bài unit đạt.

```powershell
.\env\Scripts\python.exe -m unittest test_memory_sessions_m11 -q
.\env\Scripts\python.exe test_memory_sessions_browser.py
```

Giới hạn:
- Sổ lời và ghi chú ngắn hạn trên đĩa tự xóa 2 giờ sau lời cuối của kênh, nên phiên cũ chỉ còn mục dài hạn, sự kiện (giữ 7 ngày) và nhật ký phản hồi.
- Phiên nối lại trong 2 giờ dùng chung bản tóm tắt dài hạn với phiên trước nó: xóa một phiên sẽ xóa cả bản tóm tắt chung đó.
- Không xóa: `data/conversation.sqlite3.before-fts.bak` (bản sao lịch sử chat cũ), `data/comment-screen-labels.jsonl` (nhãn huấn luyện có chữ bình luận), `notes.sqlite3` và `reminders.sqlite3`.

## M12 · Track log: mọi câu AI đã nói (20/11/2026)

Yêu cầu: ghi lại toàn bộ hỏi đáp và lời AI, gồm cả câu chờ, tự nói khi phòng yên, lời chào; chọn cách lưu gọn và dễ truy xuất.

Chọn **SQLite** (`data/track-log.sqlite3`, `track_log.py`), không phải JSON hay Excel:
- Ghi một câu là một lệnh INSERT nhỏ. JSON phải ghi thêm vào một tệp ngày càng lớn và không có chỉ mục; Excel phải ghi lại cả tệp mỗi lần.
- Một tệp, khoảng 200–300 byte mỗi câu (100.000 câu ≈ 25 MB), không lưu thừa.
- Chỉ mục theo thời gian; lọc theo ngày, chế độ, loại câu, người xem, chữ cần tìm bằng SQL. Không dùng FTS để giữ tệp nhỏ; `LIKE` trên vài chục nghìn dòng vẫn chỉ mất vài ms.
- Khi cần đọc bằng Excel thì xuất ra (`tools/track_log.py export`).

| Phần | Nội dung |
|---|---|
| Bảng `lines` | `at_ms` (lúc bắt đầu nói), `mode` (chat, live, simulation), `kind` (reply, proactive, comment, gift, join, thanks, follow, share, idle, filler, game, read, system), `detail` (tiết mục của lời tự nói: story, quiz…), `viewer`, `input` (câu hỏi hoặc các bình luận, dạng `Tên: nội dung \| …` khi gom nhiều người), `output` (lời AI), `done` (nghe hết hay bị ngắt), `ms` (thời gian nói), `turn` (gom các câu của một lượt). |
| Ghi ở đâu | Một chỗ duy nhất: `main.speak()`, sau khi câu thật sự bắt đầu phát (câu bị hủy trước khi phát không được ghi). Các câu của cùng một lời đáp được nối vào một dòng; câu chờ trong lượt đó là một dòng riêng cùng `turn`. Ngữ cảnh lấy từ `reply_cancel.track` (`main.live_track(row)`, mỗi sự kiện LIVE) hoặc từ trace của telemetry (chat riêng). Lời tự hỏi (proactive) không ghi prompt nội bộ làm câu hỏi. Nghe thử giọng không được ghi (`track=False`). |
| Bật/tắt | `track_log.start()` trong `main()`, `track_log.close()` khi tắt app. Ngoài app (test, công cụ) `record()` không ghi gì. Lỗi ghi chỉ được log cảnh báo, không bao giờ làm ngắt lời nói. |
| CLI | `tools/track_log.py show` (lọc `--day`, `--since`, `--until`, `--kind`, `--mode`, `--viewer`, `--search`, `--limit`), `export` (`--format xlsx` mặc định hoặc `csv`, cùng bộ lọc, ra `data/exports/`), `stats` (số dòng theo chế độ và loại, khoảng thời gian, dung lượng). Tệp Excel tự dựng bằng `zipfile` (không cần `openpyxl`): dòng tiêu đề in đậm và cố định, bộ lọc, độ rộng cột, xuống dòng. CSV có BOM để Excel đọc đúng dấu. |

Test:
- `test_track_log_m12.py` (9 bài): nối câu theo lượt và loại, câu chờ là dòng riêng, số lượt tiếp tục sau khi mở lại, chỉ ghi sau `start()`, bộ lọc và thoát ký tự `%`/`_` trong `LIKE`, thống kê; ngữ cảnh trong `main` (chat riêng, proactive, LIVE gom nhiều người, chào, câu chờ, tự nói trong giả lập, quà); `speak()` chỉ ghi câu đã phát; xuất Excel là workbook hợp lệ (chữ có `<`, `&`, dấu nháy), CSV, `show`, `stats`, ngày sai.
- `test_tiktok_live.py`: `speak` giả nhận thêm tham số (`kind='read'`).
- Hồi quy: 338 bài unit đạt.

```powershell
.\env\Scripts\python.exe -m unittest test_track_log_m12 -q
.\env\Scripts\python.exe tools\track_log.py show --day 2026-11-20 --kind comment
.\env\Scripts\python.exe tools\track_log.py export --day 2026-11-20
.\env\Scripts\python.exe tools\track_log.py stats
```

Giới hạn:
- Bắt đầu ghi từ lần mở app sau bản cập nhật này; lời trước đó chỉ có trong `data/telemetry/responses.jsonl`.
- Reset bộ nhớ (M11) và xóa phiên **không** xóa track log: đây là bản ghi để xem lại, AI không đọc nó. Muốn xóa thì tắt app rồi xóa `data/track-log.sqlite3`. Thẻ Reset trong tab Bộ nhớ có ghi chú điều này.
- Không có giới hạn thời gian lưu; tệp lớn dần khoảng 25 MB mỗi 100.000 câu.
- Chưa có giao diện xem trong bảng điều khiển; dùng CLI hoặc tệp Excel xuất ra.
- Bình luận không được AI đáp (bị bỏ qua, bị lọc) không có trong track log.

## Công cụ chạy thử dài trước live 24 giờ (20/11/2026)

Buổi live thật dài nhất mới 45 phút (22 phiên, tổng 154 phút). `tools/soak_test.py` cho app chạy nhiều giờ trên bình luận giả lập để tìm rò rỉ bộ nhớ, chậm dần, đứng và lỗi trước khi live dài.

| Phần | Cách làm |
|---|---|
| Lưu lượng | Bơm bình luận qua `POST /api/simulator` `inject`, nên cả buổi là **một phiên liên tục** (chạy lại kịch bản sẽ reset bộ nhớ ngắn hạn). Vòng 60 phút: đông 17% (2–6 giây/bình luận, đôi khi dồn 2–4), vừa 33%, vắng 25% (AI tự nói), vừa 25%. Quà thử qua `/api/gifts` `test` khoảng 8 phút một lần. 45% bình luận từ 8 người xem quen. Câu lấy từ kịch bản, `tools/comment_screen_seed.jsonl` (có cả spam) và danh sách sẵn. |
| Đo | Mỗi 60 giây. PID app tìm từ cổng (`netstat`). RAM (working set, private), handle, luồng của app; RAM cửa sổ sân khấu (Edge dùng `stage-browser-profile`) và Ollama qua PowerShell (máy không có `psutil`); VRAM, nhiệt độ, tải, công suất GPU qua `nvidia-smi`; model đang nạp qua `/api/ps`; trạng thái và hàng chờ qua `/api/live`; lượt nói mới trong `responses.jsonl` (`kind = simulation`: độ trễ tới câu đầu, bị ngắt, lỗi, tự nói, câu chờ). |
| Kết quả | `data/soak/soak-<giờ>.csv` (một dòng mỗi lần đo) và `soak-<giờ>.md`: bảng theo giờ và kết luận ĐẠT / CẦN XEM / KHÔNG ĐẠT. Ngưỡng: RAM app tăng > 30 MB/giờ (sau 30 phút đầu) cần xem, > 100 không đạt; RAM sân khấu 50/150; GPU 100/300; handle 300/1500 mỗi giờ; luồng 5/30; lỗi > 1%/5%; bị ngắt > 20%/40%; trung vị độ trễ cuối buổi tăng > 1 s/3 s so với đầu buổi; 90% lượt trễ > 6 s/10 s; đứng (có bình luận chờ mà không nói) > 3/5 phút; app không phản hồi; GPU > 80/87°C; không có lượt nói nào thì không đạt. |
| An toàn | Từ chối chạy khi app đang kết nối TikTok LIVE thật, và tự dừng nếu có người kết nối giữa chừng. Cuối buổi (kể cả Ctrl+C) dừng giả lập và vẫn ghi báo cáo. Không ghi vào bộ nhớ LIVE thật. |

Test: `test_soak_tool.py` (6 bài): đọc địa chỉ, PID, GPU; đọc nối tiếp log (dòng đang ghi dở, log bị xóa); thống kê lượt; vòng lưu lượng; xu hướng và ngưỡng; một lần chạy ngắn với đồng hồ giả trên máy chủ thử. Đã chạy 1,5 phút với số đo thật trên máy chủ thử: các số đo đều đọc được; kết luận "không có lượt nói" đúng vì máy chủ thử không có phần nói.

```powershell
.\env\Scripts\python.exe tools\soak_test.py --url "http://127.0.0.1:<cổng>/control.html#<mã>" --hours 8
.\env\Scripts\python.exe -m unittest test_soak_tool -q
```

Giới hạn: không đo FPS sân khấu, không thử lời chào người vào phòng (giả lập không có sự kiện join), không thử mất kết nối TikTok. Lượt giả lập dùng đúng đường trả lời, TTS và sân khấu như live thật, nhưng bộ nhớ dài hạn chỉ nằm trong RAM.

## M13 · Quà bài hát: kiếm tiền từ livestream (21/11/2026)

Bốn quà đặc biệt hiện trên đầu nhân vật ở Sân khấu (hình quà, tên bài hát bên dưới, giá xu ở góc). Khi nhận đúng quà, AI tạm dừng trả lời, đọc lời cảm ơn, phát MP3 và lặp động tác VRMA tới hết bài.

- **Mặc định** (vừa túi người xem kênh mới, không rẻ tới mức spam): Rosa 10 xu · Perfume 20 xu · Doughnut 30 xu · Hand Heart 100 xu (khoảng 2.500đ–25.000đ). Khớp theo tên quà TikTok gửi trong GiftEvent (không dấu, không phân biệt hoa thường); đặt Gift ID (chọn từ "Quà đã ghi nhận") để khớp chính xác. Hình mặc định là SVG tự vẽ trong `avatar_web/song-gifts/`; đổi bằng PNG/JPG/GIF/WEBP.
- **`song_gifts.py` (`SongGifts`)**: cài đặt `data/song-gifts/settings.json`, tệp tải lên cùng thư mục. Bật/tắt, hiện trên sân khấu, nhép miệng theo nhạc, số bài chờ tối đa (mặc định 3; quá thì quà xử lý như quà thường), lời cảm ơn có biến `{viewer}` `{gift}` `{song}` `{count}`. Mỗi ô: tên bài, tên quà khi cảm ơn, tên quà TikTok, Gift ID, giá hiển thị, động tác VRMA (trống = tự chọn động tác có tên dance/nhảy/múa/hát), âm lượng, giới hạn thời lượng (cắt có fade). Tên tệp không bao giờ lấy từ trình duyệt. Ô chưa có MP3 không kích hoạt.
- **Hàng đợi** (`gift_interactions.py`): quà khớp ô có nhạc vào hàng với cờ `_song`, bỏ qua điều kiện/cooldown của quy tắc quà, không gộp, chờ tối đa 15 phút thay vì 30–120 giây.
- **Lượt hát** (`main.song_gift_turn`): cảm ơn → `audio_playback.play_file` (stereo, cùng loa với giọng AI nên OBS bắt được; mức âm gửi cho khẩu hình × 0,6) → cue VRMA có `loop` bằng độ dài bài → `speech_finished` dừng động tác. Bài chỉ dừng khi bấm Dừng AI, tạm dừng/tắt tiếng AI, ngắt kết nối (`LiveComments.song_valid`); đổi chủ đề hay thao tác khác của người điều hành không cắt bài. Bình luận đến trong lúc hát hết hạn như bình thường (35 giây).
- **Avatar** (`app.mjs`): sự kiện có `loop` > 0 chạy clip `LoopRepeat` trong số giây đó (tối đa 20 phút).
- **Hiển thị**: `song-strip.mjs/.css` dùng chung cho `stage.html` và `live-overlay.html`; thẻ đang hát sáng lên, có thanh tiến độ và dòng "Đang hát tặng …". Thẻ khảo sát/quà/2048 trên sân khấu dịch xuống dưới dải quà. `/api/live/overlay` thêm `songs`; ảnh công khai qua `/song-gift-image/<ô>` (CSP sandbox, nosniff).
- **Cài đặt**: mục "🎵 Quà bài hát đặc biệt" đầu trang Tương tác quà tặng (`song-settings.mjs`): đổi hình, chọn/xóa MP3 (tải lên ngay), sửa tên, lưu, "Thử ô này" gửi quà giả lập. API `GET/POST /api/song-gifts`, `POST /api/song-gifts/file`.

Test: `test_song_gifts.py` (10 bài: mặc định, kiểm tra cài đặt, tệp và khớp quà, chọn động tác, hàng đợi và giới hạn, không bị cắt khi đổi revision nhưng dừng khi pause, lượt hát đúng thứ tự, `play_file` âm lượng/giới hạn/fade/ngắt, HTTP). `test_song_gifts_browser.py` (Edge): tải MP3, đổi tên, lưu, dải quà trên sân khấu và overlay OBS, thẻ đang hát. Hồi quy 273 bài unit và `test_gifts_browser.py` đạt.

```powershell
.\env\Scripts\python.exe -m unittest test_song_gifts -q
.\env\Scripts\python.exe test_song_gifts_browser.py
```

Giới hạn:
- Chưa thử với quà TikTok thật: tên quà trong GiftEvent có thể khác theo vùng hoặc đổi theo thời gian; nếu quà không kích hoạt, chọn đúng quà trong "Quà đã ghi nhận" để lấy Gift ID. Giá xu chỉ là nhãn hiển thị.
- Khẩu hình theo âm lượng cả bài (gồm nhạc nền), không tách giọng hát. Có thể tắt "Nhép miệng theo nhạc".
- Dải quà nằm cố định ở 13% chiều cao màn hình; ở góc nhìn cận cảnh nó che phần tóc.
- Quyền phát nhạc trên TikTok LIVE là trách nhiệm của chủ kênh.

### M13.1 · VRMA riêng cho từng ô, nạp bộ bài từ `D:\AGift` (21/11/2026)

- Mỗi ô có tệp VRMA riêng (`motion`, nút "Chọn VRMA" / "Bỏ VRMA riêng"), lưu cạnh MP3 trong `data/song-gifts` và phục vụ qua `/song-gift-motion/<ô>.vrma`. Điệu nhảy không vào danh sách Hành động AI nên lời trả lời thường không bao giờ dùng nó. Cue mang `url`; `AvatarServer.dispatch` nhận cue có `url` dù id không có trong danh sách hành động; `app.mjs` tải clip từ `event.url`. VRMA riêng được ưu tiên, sau đó mới đến động tác dự phòng trong danh sách.
- Đã nạp 4 thư mục trong `D:\AGift` theo thứ tự tên (tên bài = tên thư mục): Rosa → Bling-Bang-Bang-Born (14 giây), Perfume → Go Wild (16 giây), Doughnut → Hack (15 giây), Hand Heart → Kawai Kawai (20 giây). Thư mục không có ảnh quà nên giữ hình mặc định.
- Test: thêm `SongMotionTests` (11 bài trong `test_song_gifts.py`); hồi quy 274 bài và `test_song_gifts_browser.py` đạt. Đã xem trên Edge với model thật: thẻ ô 1 sáng, VRMA chạy và lặp.

### M13.2 · Menu giả lập quà trong Avatar 3D (21/11/2026)

- Nút **🎁 Quà** ở góc phải dưới màn hình Avatar (phím G, Esc để đóng) mở menu quà. Click một quà là AI nhận quà đó; chọn tên người tặng và ×1/×5/×10. Menu ẩn ở màn hình Cài đặt, chế độ chỉ hiện nhân vật và trên Sân khấu/OBS.
- Thứ tự trong menu (`song_gifts.gift_menu`): 4 quà bài hát (hình, tên bài, báo "chưa có MP3"), quà đã gặp trên LIVE (Gift ID thật), rồi quà thường gặp (Rose 5655; Finger Heart, Confetti, Corgi, Money Gun, Galaxy dùng ID thử 990101+).
- Nơi quà đến (`GET/POST /api/gift-menu`, `AvatarServer.gift_target`): đang LIVE TikTok thật thì quà vào **phiên LIVE đang chạy**, không ngắt kết nối (`CommentSimulator.inject_gift(on_air=True)`); đang giả lập thì vào phiên giả lập; chưa kết nối thì mở phiên giả lập. Quà luôn là `source='simulation'`, `verified=False`, có nhãn 🧪. Trang Tương tác quà vẫn giữ quy tắc cũ (phải ngắt TikTok).
- Test: `GiftMenuTests` (3 bài, tổng 14 bài trong `test_song_gifts.py`), `test_gift_menu_browser.py` (Edge: mở menu, click quà bài hát, click trong lúc LIVE thật, Esc, màn hình điện thoại, không có trên Sân khấu). Hồi quy 277 bài, `test_gifts_browser.py` và `test_song_gifts_browser.py` đạt. `test_comment_simulator_browser.py` hỏng từ trước: test chờ 3 kịch bản có sẵn, nhưng từ M6/M8.6 đã có 6.

## M14 · Phòng yên: bớt chào người vào, thêm lời chủ động và kể chuyện (21/11/2026)

Trước đây khi không có bình luận, mỗi người vào phòng được chào sau khoảng 10 giây, và lời chào được ưu tiên trước lời chủ động. Phòng có người ra vào liên tục thì AI gần như chỉ chào, và người ra vào lại cũng bị chào lại.

- **Khoảng cách giữa hai lời chào** (`join_gap`, mặc định 120 giây, 20–900; Phòng điều khiển → Tương tác → Trả lời bình luận). Giữa hai lần chào, phòng nghe lời chủ động. Người vào trong lúc chờ được gom vào lần chào sau nếu vào trong 90 giây gần nhất (`JOIN_KEEP_S`, trước là 30 giây); người vào lâu hơn thì thôi.
- **Mỗi người chào tối đa một lần trong 30 phút** (`REGREET_S`): so tên không phân biệt hoa thường, kể cả khi đã đang chờ chào. Chỉ tính lời chào đã phát trọn (`finish` với `replied`); lời chào bị ngắt không tính.
- **Lời chủ động `stream_status`** ("chào chung người mới vào") được tính là một lần chào: người đang chờ được coi là đã chào.
- **Kể chuyện**: truyện nặng điểm hơn ở bậc yên 1–2 (2 → 3 và 2 → 4), nghỉ giữa hai kỳ truyện 120 giây (trước là 180). Khi đang kể dở, lời chào dẫn về câu chuyện: "Chào A, vào đúng lúc mình đang kể chuyện "…" nè…" (`ProactivePlanner.story_in_progress`). Thêm một mẫu chào đơn.
- Đường xếp hàng cũ (không bật điều phối) dùng cùng khoảng cách và quy tắc 30 phút.

Đo bằng mô phỏng 10 phút phòng yên, cứ 15 giây có một người vào, ba người vào lại: 5 lời chào và 47 lời kể chuyện. Khi đặt `join_gap` 20 giây thì có 23 lời chào và 33 lời kể chuyện.

Test: `test_join_greetings.py` (4 bài: dòng người vào đều đặn, chỉnh khoảng cách và người vào lại, `stream_status` thay lời chào, lời chào dẫn về truyện). Hồi quy 281 bài đạt; `tools.replay_live_director --game` chạy được.

Giới hạn: tên hiển thị là khóa so sánh, nên hai người khác nhau trùng tên chỉ được chào một lần. Chưa thử với phòng TikTok thật.

### M13.3 · Mốc số lượng quà cho quà bài hát (21/11/2026)

- Mỗi ô có **"Số quà cần nhận để hát (mốc)"** (`goal`, 1–100.000, mặc định 1 = như cũ: mỗi lần nhận quà hát một bài). Mốc lớn hơn 1: quà cộng dồn từ mọi người xem (`SongGifts.count_gift`); đủ mốc thì xếp bài hát và phần dư tính cho lần sau. Một lần tặng đủ nhiều mốc thì xếp nhiều bài, trong giới hạn số bài chờ. Khi hàng chờ đầy, quà vẫn được đếm, và lần tặng kế tiếp sẽ xếp các bài đã đủ mốc. Quà chưa đủ mốc được cảm ơn theo quy tắc quà thường; bình luận của nó có dạng "· 🎵 200/500".
- **Sân khấu và overlay OBS**: dưới tên bài có thanh "127/500" (`song-strip`). Trang cài đặt hiện "Tiến độ LIVE: x/mốc · giả lập: y/mốc" và nút "Đặt lại tiến độ" (`reset_progress`). Menu quà Avatar 3D hiện mốc trên ô quà và có lựa chọn **Đủ mốc**: gửi đúng số quà còn thiếu (số quà thử tối đa nâng từ 1.000 lên 100.000).
- **Cảm ơn khi đủ mốc**: `{viewer}` là những người góp quà, xếp theo số quà ("An, Bình và Chi", hơn 3 người thì "… và N bạn khác"). Thêm biến `{goal}`; `{count}` bằng mốc. Dòng "Đang hát tặng …" và phụ đề dùng cùng danh sách người góp.
- **Tách bạch**: tiến độ LIVE thật lưu trong `data/song-gifts/progress.json`, giữ qua khởi động lại. Quà thử (giả lập, menu) đếm riêng trong bộ nhớ, không bao giờ làm đầy mốc thật; mỗi lần bắt đầu giả lập thì đếm từ 0. Đổi quà của một ô thì tiến độ ô đó về 0; đổi mốc thì giữ số đã đếm.
- Test: `test_song_goals.py` (6 bài). Hồi quy 287 bài và 3 bài trình duyệt quà đạt.

## M15 · Bảng xếp hạng Top Viewer trên sân khấu (21/11/2026)

- **Bảng "🏆 TOP VIEWER"** trên sân khấu và overlay OBS (`leaderboard.mjs/.css`): hạng (🥇🥈🥉 rồi số), tên người xem, điểm (định dạng 12.500). Dòng vừa được cộng điểm sáng lên. Trên sân khấu, khảo sát, đố vui và bảng xếp hạng xếp chung một cột bên trái (`.stage-left`) nên không chồng lên nhau. Bảng ẩn khi chưa ai có điểm hoặc khi tắt.
- **Điểm** (`leaderboard.py`, chỉnh trong Phòng điều khiển → Kết nối → 🏆 Top Viewer):
  - mỗi xu quà tặng 10 điểm; combo tính một lần với tổng cuối;
  - mỗi bình luận 1 điểm, mỗi người tối đa 1 lần trong 10 giây;
  - follow 5 điểm, chia sẻ 5 điểm, mỗi người một lần.
- **Không được điểm**: bình luận chỉ có icon/số/ký tự lặp, bình luận bị chặn, phiếu bình chọn.
- Người xem nhận ra theo ID TikTok; tên hiển thị lấy tên mới nhất. Hai người bằng điểm thì ai đạt trước xếp trên.
- **Phạm vi**: một buổi LIVE. Kết nối lại cùng tài khoản trong 2 giờ thì giữ điểm; đổi tài khoản hoặc sau 2 giờ không có điểm nào thì bắt đầu bảng mới. Giả lập có bảng riêng (nhãn 🧪) và bắt đầu từ 0 mỗi lần chạy. Có nút "Đặt lại bảng xếp hạng" (thao tác `leaderboard_reset`). Bảng chỉ nằm trong RAM.
- Cài đặt LIVE mới: `leaderboard`, `leaderboard_size` (3–10, mặc định 5), `points_coin`, `points_comment`, `points_follow`, `points_share`. `/api/live/overlay` thêm `leaderboard`; snapshot thêm danh sách cho Phòng điều khiển.
- Test: `test_leaderboard.py` (7 bài). Hồi quy 294 bài, `test_song_gifts_browser.py`, `test_gift_menu_browser.py`, `test_gifts_browser.py` đạt. `test_live_brain_browser.py` hỏng từ M10: test chờ d3 bật, nhưng từ M10 mặc định là tắt.
