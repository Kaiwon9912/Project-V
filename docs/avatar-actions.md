# Giao thức hiện tại: biểu cảm và hành động do model chọn

Prompt ngắn được tự thêm vào mỗi câu hỏi, kể cả khi chưa có hành động:

```text
Phản hồi theo mẫu "(cảm xúc, hành động) phản hồi".
List biểu cảm: Neutral, Happy, Relaxed, Sad, Angry, Surprised.
List hành động: Neutral, [các hành động đã thêm và đang bật].
```

- `(Happy, Bắn tim) Em yêu anh.` → biểu cảm Happy + VRMA Bắn tim, chỉ đọc “Em yêu anh.”.
- `(Happy, Neutral) Em vui quá.` → chỉ đổi biểu cảm, không chạy clip mới.
- `(Neutral, Bắn tim) Tặng anh nhé.` → biểu cảm trung tính, chạy clip Bắn tim.
- `(Neutral, Neutral) Xin chào.` → mặt trung tính, không thêm động tác; chuyển động idle/talk vẫn có thể tiếp tục.

Không cần cấu hình biểu cảm cho từng hành động. Ô biểu cảm thủ công đã bỏ khỏi cài đặt và viewer; model chọn từ danh sách chuẩn. Các giá trị emotion cũ trong file ánh xạ không còn quyết định biểu cảm của phản hồi mới. Tên và clip VRMA vẫn được giữ. Tên hành động không được chứa dấu phẩy hoặc dùng tên dành riêng Neutral.

Biểu cảm giữ đến tag tiếp theo hoặc khi ngắt lời; ngắt lời đưa mặt về Neutral. Emotion và action được xử lý độc lập: hành động không tồn tại bị bỏ, biểu cảm hợp lệ vẫn áp dụng; biểu cảm không hợp lệ dùng Neutral. Model có thể không có đủ blendshape nên kết quả từng biểu cảm phụ thuộc nhân vật. Không có timeline khớp âm vị.

Bản ghi lịch sử dùng `(emotion, action)` để model tiếp tục đúng quy ước. Tag một phần `(Bắn tim)` từ lịch sử cũ vẫn chạy clip với biểu cảm Neutral, nhưng prompt mới yêu cầu luôn dùng hai phần. Tất cả phần trong ngoặc tiếp tục bị loại khỏi TTS.

Kiểm chứng cập nhật: 31 unit tests đạt, gồm cắt token ở mọi vị trí và các tổ hợp có/không biểu cảm/động tác. Cửa sổ cài đặt đã qua smoke test. Quy trình cấu hình clip bên dưới vẫn áp dụng, ngoại trừ không còn bước chọn biểu cảm thủ công.

---

# Hành động AI → VRMA

## Thiết lập

1. Mở **Cài đặt AI → Cài đặt hành động AI → VRMA…**; hoặc bấm **Hành động AI → VRMA…** trong trình xem avatar để yêu cầu mở cửa sổ cài đặt trong app Python.
2. Bấm **Thêm mới**, nhập tên, ví dụ `Bắn tim` (không nhập ngoặc).
3. Chọn file `.vrma` thực hiện đúng động tác đó. App không tự tạo clip bắn tim; clip mẫu pixiv dùng cho kiểm thử không phải động tác bắn tim.
4. Bật **Cho phép AI sử dụng**, bấm **Lưu hành động**.
5. Mở Avatar 3D và dùng **Chạy thử** để kiểm tra rig và clip trước khi trò chuyện.

Có thể sửa, xóa hoặc tắt từng hàng. Tối đa 32 hàng; tên 1–60 ký tự, không chứa ngoặc, không được trùng (không phân biệt hoa/thường, khoảng trắng thừa). Khi sửa, để trống ô file để giữ clip. File được sao chép vào `data/avatar-actions/`; không cần giữ tệp nguồn. Ánh xạ lưu trong `data/avatar-actions/actions.json`, nạp lại khi mở app. Việc xóa hàng không tự xóa các bản clip đã sao chép; các bản không còn được ánh xạ không được cấp qua API.

## Khi AI trả lời

Danh sách tên hành động đang bật được thêm vào prompt cùng vai trò/cách trò chuyện, áp dụng từ câu hỏi tiếp theo. AI được hướng dẫn dùng `(Tên hành động)` khi phù hợp. Ví dụ:

```
(Bắn tim) Em yêu anh.
```

- Trình phân tích nhận tên `Bắn tim`, gửi yêu cầu clip đã ánh xạ sang avatar.
- ZeroTTS chỉ đọc `Em yêu anh.`
- Giao diện hiển thị nhãn động tác riêng. Lịch sử trợ lý giữ ký hiệu hành động bên cạnh phần lời thoại đã đọc để model có ngữ cảnh; đây là ghi nhận yêu cầu, không phải xác nhận avatar đã thực hiện.

Tag giữa câu cũng được hỗ trợ: `Chào anh. (Bắn tim) Em rất vui.` sẽ đọc phần trước, yêu cầu động tác, rồi đọc phần sau. Parser giữ được tag khi model stream thành nhiều token. Mọi nội dung trong ngoặc tròn được loại khỏi giọng đọc, kể cả chú thích thông thường/không có ánh xạ. Tag chưa đóng ở cuối phản hồi bị bỏ kèm thông báo; không làm rò tên động tác sang giọng đọc. Tên không phân biệt hoa/thường nhưng vẫn cần dấu tiếng Việt tương ứng; chưa có suy luận từ đồng nghĩa.

Đây là quy ước prompt, không bảo đảm LLM luôn chọn đúng tag. Chỉ tên có sẵn, đang bật được gửi thành động tác; không chạy lệnh hệ thống hoặc mở đường dẫn lấy từ câu trả lời. Có thể tăng input prompt theo số hàng đang bật.

## Phát và ngắt

- Mở avatar trước khi AI trả lời; không tự mở trình duyệt khi phát hiện tag.
- VRMA chạy **một lần**, crossfade khoảng 0,25 giây khi bắt đầu, trở lại idle/talk khoảng 0,3 giây sau khi xong. Một clip giới hạn 30 giây thực tế để không chặn hàng đợi vô hạn.
- Biểu cảm do tag hai phần từ model chọn, độc lập với thời gian clip; phụ thuộc model có blendshape tương ứng.
- Các động tác liên tiếp được xếp hàng (tối đa 8 ở viewer), sự kiện quá 15 giây chưa bắt đầu bị bỏ. Không phát lại động tác cũ khi reload viewer.
- Bắt đầu nói, bấm Dừng AI hoặc ngắt phản hồi sẽ hủy clip/hàng đợi qua epoch; yêu cầu clip đang tải không được chạy lại sau khi đã hủy.
- Độ khớp động tác–âm thanh là mức câu: gửi tag rồi bắt đầu TTS, không có timeline frame/viseme chính xác. Clip cần tải/nạp có thể bắt đầu sau giọng nói; clip đã nạp được cache theo phiên và phiên bản.
- Action mappings và clip giữ qua lần mở app. Các VRMA idle/talk nhập riêng trong viewer vẫn có cơ chế phiên như trước.

## Kiểm chứng

30 unit tests đạt, gồm parser ở mọi vị trí cắt token, chú thích lạ, ngoặc chưa đóng/lồng nhau, cấu hình lưu/nạp/tắt, chống tên trùng và luồng respond→TTS chỉ có lời thoại. Edge headless xác nhận VRMA đã ánh xạ phát trên nhân vật thật, hàng đợi và hủy clip, nút mở cài đặt và các chức năng VRM cũ. Bài kiểm thử gắn tên Bắn tim vào clip mẫu để kiểm tra routing; không khẳng định clip mẫu có cử chỉ bắn tim. Chưa kiểm thử độ khớp rig cho các clip/model ngoài mẫu pixiv.

```powershell
.\env\Scripts\python.exe -m unittest test_avatar_actions test_avatar test_chat_settings test_voice_settings test_audio_playback test_context test_voice test_recognition -q
.\env\Scripts\python.exe test_avatar_browser.py
```

## Cập nhật lip-sync, kết thúc thoại và thư viện idle

- Theo dõi các khối âm thanh **20 ms đã ghi vào thiết bị**, có cộng độ trễ mà SoundDevice báo, thay vì đồng hồ bắt đầu cả gói TTS. UI lấy mức âm thanh đúng khối đến hạn; ngưỡng im lặng và nội suy miệng giúp giảm há miệng lúc không có âm thanh.
- Khẩu hình vẫn là biên độ → độ mở miệng, không phải nhận dạng âm vị/viseme tiếng Việt. Chưa đo độ khớp bằng ghi hình/loopback loa; HTTP polling và thiết bị Bluetooth có thể còn gây độ lệch.
- Biểu cảm tự chuyển về **Neutral** khi kết thúc toàn bộ lượt trả lời, sau khi âm thanh cuối được drain. Không reset ở mỗi khoảng im lặng hoặc mỗi câu. Ngắt lời vẫn reset như trước. Có bảo vệ để tín hiệu hết thoại của câu trước không reset nhầm biểu cảm của câu sau.
- Trong VRM Studio có **ngưỡng đóng miệng**, **độ phản ứng**, **độ trễ bổ sung 0–500 ms**, và **độ mở miệng**. Trễ bổ sung chỉ làm miệng trễ hơn, dùng khi hình đi trước âm thanh. Bấm **Lưu cài đặt animation** để giữ qua lần mở app.
- Bấm **Thêm nhiều idle VRMA** để chọn nhiều clip. Clip được lưu vào `data/avatar-idles/`; danh sách hiển thị trong viewer, có nút xóa từng idle khỏi danh sách.
- Đặt **Đổi idle ngẫu nhiên sau (giây)**, mặc định 10, giới hạn 1–600. Khi nghỉ đủ khoảng này, chọn ngẫu nhiên clip khác clip vừa phát nếu có từ hai clip. Khi có giọng AI hoặc động tác, bộ đếm nghỉ được bắt đầu lại. Không tự phát nhiều idle cùng lúc; crossfade chuyển giữa chúng. Nếu chỉ có một clip, không thể tạo thêm đa dạng chuyển động; khi chưa có clip riêng thì dùng mẫu pixiv.
- Danh sách idle và các giá trị lip-sync/chu kỳ idle lưu trên máy trong `data/avatar-idles/actions.json` và `data/avatar-preferences.json`. Idle đã thêm tự nạp lại sau khi mở app hoặc reload viewer. Các clip phải có chuyển động khác nhau mới tạo được biến thể thực tế.

Kiểm chứng cập nhật: 38 unit tests đạt, gồm lịch khối âm thanh theo độ trễ thiết bị. Edge headless xác nhận lưu/nạp lại hai idle, đổi idle theo chu kỳ 1 giây, biểu cảm về Neutral theo tín hiệu hết thoại, các hành động và lip-sync cũ vẫn hoạt động. Dữ liệu âm thanh trong thử browser là mức tín hiệu giả lập, chưa thay cho đo audio–video với loa thật.

## Chu kỳ idle có khoảng thả lỏng (thay thế cơ chế đổi idle liên tục)

Luồng hiện tại: **Thả lỏng → chờ X giây → idle ngẫu nhiên chạy một lần → chuyển mềm về thả lỏng → chờ X giây → idle kế**. Không lặp vô hạn một idle và không chuyển trực tiếp idle này sang idle khác. Khoảng chờ được tính lại sau mỗi idle, cộng khoảng chuyển mềm 0,5 giây. Có giọng nói/động tác hoặc người dùng nói sẽ đưa lịch idle về trạng thái nghỉ và chờ lại.

- Mặc định là dáng thả lỏng của model (hạ tay, khôi phục cả vị trí/quaternion xương khi trở về nghỉ), có thể giữ chuyển động thở/chớp mắt nhẹ theo tùy chọn cũ. Không tự nạp clip mẫu test.vrma làm idle nữa.
- Chưa thêm idle riêng: nhân vật chỉ ở trạng thái thả lỏng.
- Một idle trong danh sách: chạy lại sau khoảng nghỉ đầy đủ. Hai idle trở lên: chọn ngẫu nhiên, tránh lặp clip vừa chạy.
- **Chọn VRMA thả lỏng thay thế**: dùng một clip riêng làm trạng thái nền khi nghỉ. Clip này lặp trong khoảng nghỉ, không tham gia chọn idle ngẫu nhiên. Chọn clip dịu/loop được để có chuyển động tự nhiên.
- **Bỏ VRMA • dùng dáng thả lỏng**: xóa lựa chọn nền; không chọn file nghĩa là dùng dáng thả lỏng mặc định. Đóng hộp chọn file mà không chọn gì không xóa lựa chọn đã lưu; dùng nút Bỏ VRMA để chủ động bỏ.
- Lựa chọn nền được sao chép và lưu tại `data/avatar-rest/`, giữ qua lần mở sau. Danh sách idle và thời gian chờ vẫn lưu như trước. Lệnh xóa lựa chọn không tự xóa mọi file clip cũ đã sao chép.
- Tắt checkbox phát chuyển động khiến các idle ngẫu nhiên không chạy; trạng thái nền vẫn là thả lỏng (hoặc VRMA nền đã chọn).

Kiểm chứng: 38 kiểm thử Python đạt; `node test_idle_cycle.mjs` kiểm tra thứ tự one-shot/nghỉ đủ thời gian, không đổi clip đang chạy, ngắt bởi thoại, danh sách trống và một clip. Edge kiểm tra khởi động ở rest, idle chạy xong trở về rest, chờ ít nhất 0,7 giây trong khoảng đã đặt 1 giây trước clip tiếp theo, không lặp ngay clip trước, lưu/nạp/bỏ VRMA nền và reload về mặc định.
## Cập nhật giao diện thêm và sửa hành động

- Chọn dòng cũ để xem tên, trạng thái bật/tắt và đường dẫn đầy đủ của bản VRMA đang lưu trong app. App giữ bản sao riêng nên đường dẫn này có thể khác file nguồn ban đầu.
- **+ Thêm mới** mở biểu mẫu trống; nút **Thêm hành động** tạo một ánh xạ mới. Chọn dòng có sẵn chuyển sang **Đang sửa** với nút **Lưu thay đổi** để cập nhật đúng dòng đó.
- **Chọn / thay VRMA…** thay clip. Lưu lại tên hoặc trạng thái với đường dẫn cũ sẽ giữ nguyên file, không tạo thêm bản sao.
- Có dấu **Chưa lưu**, nút **Hoàn tác sửa**, và hỏi Lưu/Bỏ/Hủy khi chuyển dòng, thêm mới hoặc đóng cửa sổ khi đang sửa dở.
- Chạy thử chỉ dùng bản đã lưu; cần lưu hoặc hoàn tác thay đổi trước. Xóa hành động hỏi xác nhận và không xóa file VRMA.


## Animation Mixamo FBX

Animation tải từ [Mixamo](https://www.mixamo.com) (định dạng FBX, *With Skin* hoặc *Without Skin*) dùng được mà không cần Unity hay Blender. Trình duyệt chuyển FBX sang VRMA (`avatar_web/mixamo-vrma.mjs`, dùng `FBXLoader` của three.js), nên server, hàng đợi động tác và thư viện idle vẫn chỉ lưu VRMA như trước.

- **Idle, thả lỏng, lúc nói**: các ô chọn file nhận cả `.vrma` và `.fbx`. File FBX được chuyển ngay rồi lưu dưới dạng VRMA.
- **Hành động AI**: trong Avatar Studio bấm **Chuyển FBX Mixamo → VRMA cho hành động** (chọn được nhiều file). VRMA được lưu vào `data/converted-motions/<tên>.vrma` (trùng tên thì ghi đè). Trong **Hành động AI → VRMA**, nút chọn file mở sẵn thư mục này khi thêm hành động mới.
- **Ánh xạ xương**: `mixamorig:Hips…Head`, vai, tay, chân, ngón chân và 15 khớp ngón mỗi tay ánh xạ sang xương humanoid VRM. Tiền tố `mixamorig`, `mixamorig1:`… hoặc tên không có tiền tố đều nhận. Spine2 ↔ upperChest bị bỏ qua nếu model không có xương upperChest.
- **Tại chỗ**: phần trôi ngang của hông từ khung đầu đến khung cuối bị trừ đi, nên clip đi bộ/chạy giữ nhân vật đứng yên trên sân khấu. Chuyển động lên xuống và lắc hông vẫn giữ.
- **Giới hạn**: chỉ hỗ trợ khung xương kiểu Mixamo. FBX từ nguồn khác có tên xương khác cần đổi tên hoặc chuyển bằng Unity/Blender. Model nhân vật vẫn phải là `.vrm`. FBX không có biểu cảm, nên khuôn mặt vẫn do biểu cảm AI điều khiển.

Kiểm thử: `test_mixamo_fbx_browser.py` tạo một rig Mixamo ASCII FBX tổng hợp (armature xoay, xương có rest rotation khác 0), chuyển sang VRMA rồi so với VRM mẫu: mọi xương xoay trong không gian thế giới khớp FBX với sai số < 0,01 rad, hông không trôi ngang, ô idle và ô chuyển FBX lưu VRMA hợp lệ, FBX hỏng báo lỗi rõ ràng. Chưa kiểm thử với file Mixamo binary thật.

```powershell
.\env\Scripts\python.exe test_mixamo_fbx_browser.py
```
