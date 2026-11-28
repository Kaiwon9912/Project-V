// Song gift settings (gifts.html): four special gifts → thank, play the song, loop a VRMA.
const $ = id => document.getElementById(id), token = location.hash.slice(1);
const root = $('songGifts');
let settings = null, actions = [], catalog = [], dirty = false, busy = false, progress = null;

// Goal progress: real LIVE and simulation counted apart; updated in place, never re-rendering a form being edited.
function showProgress() {
  if (!progress) return;
  for (const line of document.querySelectorAll('[data-progress]')) {
    const i = Number(line.dataset.progress), live = progress.tiktok[i], sim = progress.simulation[i];
    line.textContent = live.goal > 1
      ? `Tiến độ LIVE: ${live.count}/${live.goal} · giả lập: ${sim.count}/${sim.goal}`
      : 'Mỗi lần nhận quà là hát (mốc = 1)';
  }
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function tell(message, error = false) {
  const box = $('songFeedback');
  box.textContent = message;
  box.classList.toggle('error', error);
}
function changed() { dirty = true; $('songDirty').textContent = 'Có thay đổi chưa lưu'; }
async function api(path, body, type = 'application/json') {
  const init = {method: body === undefined ? 'GET' : 'POST', cache: 'no-store', headers: {'X-Avatar-Token': token}};
  if (body !== undefined) { init.headers['Content-Type'] = type; init.body = type === 'application/json' ? JSON.stringify(body) : body; }
  const response = await fetch(path, init);
  let value;
  try { value = await response.json(); } catch { throw Error('Chưa kết nối được ứng dụng.'); }
  if (!response.ok) throw Error(value.error || 'Yêu cầu không thành công.');
  return value;
}
async function task(fn) {
  if (busy) return;
  busy = true;
  try { await fn(); } catch (error) { tell(error.message, true); } finally { busy = false; }
}
function minutes(seconds) {
  const s = Math.round(seconds || 0);
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}
function field(label, value, set, type = 'text', options = {}) {
  const wrap = el('label', label), input = el(type === 'textarea' ? 'textarea' : 'input');
  if (type === 'textarea') input.rows = 2; else input.type = type;
  Object.assign(input, options);
  if (type === 'checkbox') { input.checked = value; wrap.className = 'check'; } else input.value = value;
  input.oninput = () => { set(type === 'checkbox' ? input.checked : type === 'number' || type === 'range' ? Number(input.value) : input.value); changed(); };
  wrap.append(input);
  return wrap;
}
function picker(label, value, choices, set) {
  const wrap = el('label', label), input = el('select');
  for (const [key, name] of choices) { const option = el('option', name); option.value = key; input.append(option); }
  input.value = value;
  input.onchange = () => { set(input.value); changed(); };
  wrap.append(input);
  return wrap;
}
// Files upload at once (they are not part of Save); text edits not yet saved are kept.
function takeFiles(snapshot) {
  snapshot.settings.slots.forEach((fresh, i) => {
    for (const key of ['image', 'image_url', 'audio', 'audio_name', 'duration', 'ready', 'motion', 'motion_name']) settings.slots[i][key] = fresh[key];
  });
  render(snapshot.playing);
}
function upload(index, kind, file) {
  return task(async () => {
    tell(kind === 'image' ? 'Đang lưu hình quà…' : kind === 'motion' ? 'Đang kiểm tra và lưu VRMA…' : 'Đang kiểm tra và lưu bài hát…');
    const snapshot = await api(`/api/song-gifts/file?slot=${index}&kind=${kind}&name=${encodeURIComponent(file.name)}`,
                               await file.arrayBuffer(), 'application/octet-stream');
    takeFiles(snapshot);
    tell(kind === 'image' ? 'Đã đổi hình quà. Sân khấu cập nhật ngay.' : (kind === 'motion' ? 'Đã lưu VRMA cho ô ' : 'Đã lưu bài hát cho ô ') + (index + 1) + '.');
  });
}
function fileButton(text, accept, onFile) {
  const label = el('label', text, 'file-button'), input = el('input');
  input.type = 'file'; input.accept = accept; input.hidden = true;
  input.onchange = () => { const file = input.files[0]; input.value = ''; if (file) onFile(file); };
  label.append(input);
  return label;
}

function slotCard(slot, index, playing) {
  const card = el('article', undefined, 'song-slot' + (playing?.index === index ? ' playing' : ''));
  const head = el('div', undefined, 'song-slot-head');
  head.append(el('strong', 'Ô ' + (index + 1)), field('Bật ô này', slot.enabled, v => slot.enabled = v, 'checkbox'));
  const art = el('div', undefined, 'song-slot-art');
  const image = el('img'); image.src = slot.image_url; image.alt = 'Hình quà ô ' + (index + 1);
  const artButtons = el('div', undefined, 'song-slot-buttons');
  artButtons.append(fileButton('Đổi hình', 'image/png,image/jpeg,image/gif,image/webp', file => upload(index, 'image', file)));
  if (slot.image) {
    const reset = el('button', 'Hình mặc định');
    reset.onclick = () => task(async () => { takeFiles(await api('/api/song-gifts', {action: 'clear_file', slot: index, kind: 'image'})); tell('Đã dùng lại hình mặc định.'); });
    artButtons.append(reset);
  }
  art.append(image, artButtons);

  const audio = el('div', undefined, 'song-slot-audio' + (slot.ready ? ' ready' : ''));
  audio.append(el('span', slot.ready ? `♪ ${slot.audio_name} · ${minutes(slot.duration)}` : 'Chưa có tệp nhạc · ô này chưa hoạt động'));
  const audioButtons = el('div', undefined, 'song-slot-buttons');
  audioButtons.append(fileButton(slot.ready ? 'Đổi MP3' : 'Chọn MP3', '.mp3,audio/mpeg,.wav,.ogg,.flac', file => upload(index, 'audio', file)));
  if (slot.audio) {
    const remove = el('button', 'Xóa nhạc', 'danger');
    remove.onclick = () => task(async () => { takeFiles(await api('/api/song-gifts', {action: 'clear_file', slot: index, kind: 'audio'})); tell('Đã xóa tệp nhạc của ô ' + (index + 1) + '.'); });
    audioButtons.append(remove);
  }
  const test = el('button', 'Thử ô này');
  test.disabled = !slot.ready;
  test.title = 'Gửi quà GIẢ LẬP của ô này (bấm Lưu trước nếu vừa đổi tên quà)';
  test.onclick = () => task(async () => {
    if (dirty) throw Error('Bấm Lưu quà bài hát trước khi thử.');
    render((await api('/api/song-gifts', {action: 'test', slot: index})).playing);
    tell('Đã gửi quà GIẢ LẬP. AI cảm ơn rồi hát; Dừng AI để ngắt.');
  });
  audioButtons.append(test);
  audio.append(audioButtons);

  const motion = el('div', undefined, 'song-slot-audio' + (slot.motion ? ' ready' : ''));
  motion.append(el('span', slot.motion ? `💃 ${slot.motion_name} · lặp suốt bài` : 'Chưa có VRMA riêng · dùng động tác dự phòng bên dưới'));
  const motionButtons = el('div', undefined, 'song-slot-buttons');
  motionButtons.append(fileButton(slot.motion ? 'Đổi VRMA' : 'Chọn VRMA', '.vrma', file => upload(index, 'motion', file)));
  if (slot.motion) {
    const drop = el('button', 'Bỏ VRMA riêng', 'danger');
    drop.onclick = () => task(async () => { takeFiles(await api('/api/song-gifts', {action: 'clear_file', slot: index, kind: 'motion'})); tell('Ô ' + (index + 1) + ' dùng lại động tác dự phòng.'); });
    motionButtons.append(drop);
  }
  motion.append(motionButtons);

  const gift = el('div', undefined, 'form-grid');
  gift.append(
    field('Tên bài hát (hiện dưới hình)', slot.song, v => slot.song = v, 'text', {maxLength: 80}),
    field('Tên quà khi cảm ơn', slot.label, v => slot.label = v, 'text', {maxLength: 60, placeholder: 'Ví dụ: Hoa hồng'}),
    field('Tên quà TikTok (khớp GiftEvent)', slot.gift_name, v => slot.gift_name = v, 'text', {maxLength: 100}),
    field('Gift ID (0 = khớp theo tên)', slot.gift_id, v => slot.gift_id = v, 'number', {min: 0}),
    field('Giá hiển thị (xu, 0 = ẩn)', slot.coins, v => slot.coins = v, 'number', {min: 0, max: 1000000}),
    field('Giới hạn phát (giây, 0 = cả bài)', slot.max_seconds, v => slot.max_seconds = v, 'number', {min: 0, max: 900}),
    field('Số quà cần nhận để hát (mốc)', slot.goal ?? 1, v => slot.goal = v, 'number', {min: 1, max: 100000, step: 1}));
  if (catalog.length) {
    const choices = [['', 'Lấy từ quà đã ghi nhận…'], ...catalog.map(g => [String(g.gift_id), `${g.name} · ID ${g.gift_id} · ${g.diamonds} xu`])];
    gift.append(picker('Quà đã ghi nhận', '', choices, value => {
      const hit = catalog.find(g => String(g.gift_id) === value);
      if (!hit) return;
      Object.assign(slot, {gift_id: hit.gift_id, gift_name: hit.name, coins: hit.diamonds});
      render();
    }));
  }
  const motions = [['', 'Tự chọn động tác có tên “dance/nhảy/múa/hát”'], ...actions.map(a => [a.id, a.name])];
  if (slot.action_id && !actions.some(a => a.id === slot.action_id)) motions.push([slot.action_id, 'Động tác không còn khả dụng']);
  gift.append(picker('Động tác dự phòng (khi chưa có VRMA riêng)', slot.action_id, motions, v => slot.action_id = v));
  const volume = field('Âm lượng ' + Math.round(slot.volume * 100) + '%', slot.volume, v => { slot.volume = v; volume.firstChild.textContent = 'Âm lượng ' + Math.round(v * 100) + '%'; }, 'range', {min: 0, max: 1, step: .05});
  gift.append(volume);
  const goalLine = el('div', undefined, 'song-slot-goal');
  const goalText = el('span');
  goalText.dataset.progress = index;
  const reset = el('button', 'Đặt lại tiến độ');
  reset.title = 'Đưa tiến độ LIVE của ô này về 0';
  reset.onclick = () => task(async () => {
    const snapshot = await api('/api/song-gifts', {action: 'reset_progress', slot: index});
    progress = snapshot.progress; showProgress();
    tell('Đã đặt lại tiến độ ô ' + (index + 1) + ' về 0.');
  });
  goalLine.append(goalText, reset);
  card.append(head, art, audio, motion, gift, goalLine);
  return card;
}

function render(playing) {
  if (!settings) return;
  $('songEnabled').checked = settings.enabled;
  $('songOverlay').checked = settings.show_overlay;
  $('songLip').checked = settings.lip_sync;
  $('songQueue').value = settings.max_queue;
  $('songIntro').value = settings.intro;
  $('songSlots').replaceChildren(...settings.slots.map((slot, i) => slotCard(slot, i, playing)));
  $('songPlaying').textContent = playing ? `Đang hát “${playing.song}” tặng ${playing.viewer} · ${minutes(playing.elapsed)} / ${minutes(playing.duration)}` : '';
  showProgress();
}
for (const [id, key, kind] of [['songEnabled', 'enabled', 'checked'], ['songOverlay', 'show_overlay', 'checked'], ['songLip', 'lip_sync', 'checked'], ['songQueue', 'max_queue', 'number'], ['songIntro', 'intro', 'value']]) {
  $(id).addEventListener('input', () => { settings[key] = kind === 'checked' ? $(id).checked : kind === 'number' ? Number($(id).value) : $(id).value; changed(); });
}
$('songSave').onclick = () => task(async () => {
  const snapshot = await api('/api/song-gifts', {action: 'save', settings});
  settings = snapshot.settings; progress = snapshot.progress; dirty = false; $('songDirty').textContent = 'Đã lưu';
  render(snapshot.playing);
  tell('Đã lưu quà bài hát. Áp dụng cho quà nhận sau khi lưu.');
});

let lastPlaying = '';
async function refresh(first = false) {
  const data = await api('/api/song-gifts');
  actions = data.actions || []; catalog = data.catalog || [];
  progress = data.progress || progress;
  showProgress();
  const playing = JSON.stringify(data.playing);
  if (first || !settings) { settings = data.settings; render(data.playing); }
  else if (playing !== lastPlaying && !dirty) render(data.playing);
  else $('songPlaying').textContent = data.playing ? `Đang hát “${data.playing.song}” tặng ${data.playing.viewer} · ${minutes(data.playing.elapsed)} / ${minutes(data.playing.duration)}` : '';
  lastPlaying = playing;
}
async function loop() { try { await refresh(); } catch {} setTimeout(loop, 1500); }
refresh(true).then(() => tell('Khi nhận 1 trong 4 quà này, AI tạm dừng trả lời, cảm ơn, phát bài hát và nhảy VRMA tới hết bài.'))
  .catch(error => tell(error.message, true)).finally(() => setTimeout(loop, 1500));
addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
if (!root) console.warn('song settings container missing');
