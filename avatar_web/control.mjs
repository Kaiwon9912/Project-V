// Control room: everything the operator needs during a stream. The stage window has no controls.
const $ = id => document.getElementById(id), token = location.hash.slice(1);
let state = null, settingsLoaded = false, busy = 0, keys = {};

const STATES = {visible: 'Chưa chọn', queued: 'Chờ AI', reading: 'Đang trả lời', replied: 'Đã trả lời',
  interrupted: 'Bị ngắt', skipped: 'Bỏ qua', error: 'Lỗi', selected: 'Chọn', steered: 'Đổi chủ đề',
  operator: 'Thao tác', privacy: 'Bộ nhớ người xem'};
const MODES = {OFFLINE: 'Ngoại tuyến', OPENING: 'Mở màn', JUST_CHATTING: 'Trò chuyện', QUIET: 'Phòng yên',
  BUSY: 'Phòng đông', SEGMENT: 'Tiết mục', GAME: 'Chơi 2048', BRB: 'Tạm nghỉ', ENDING: 'Kết thúc',
  RECOVERY: 'Dự phòng (model lỗi)', PAUSED: 'Đã tạm dừng'};
const KINDS = {opening: 'mở màn', thread_extend: 'nối chủ đề', callback: 'nhắc chuyện cũ', room_question: 'hỏi cả phòng',
  this_or_that: 'bình chọn 1/2', quiz: 'đố vui', story: 'kể chuyện', persona_bit: 'chuyện nhân vật',
  time_hook: 'theo giờ', stream_status: 'tóm tắt cho người mới', lurker_nudge: 'mời người xem chào',
  game_prompt: 'rủ chơi 2048', soft_cta: 'nhắc follow', poll_result: 'kết quả bình chọn',
  quiz_result: 'kết quả đố vui', say: 'nói thay', back: 'quay lại', ending: 'kết thúc',
  lore: 'kể chuyện của mình (bộ nhớ)', past_live: 'nhắc buổi live trước', open_loop: 'quay lại việc còn dở',
  running_joke: 'trò đùa chung của phòng', topic_open: 'mở chuyện theo chủ đề', topic_continue: 'nói tiếp chủ đề', topic_question: 'hỏi về chủ đề'};
const REASONS = {fair_topic_score: 'đúng lượt, hợp chủ đề', cluster: 'gom cùng ý', operator: 'bạn chọn',
  answers_ai_question: 'trả lời câu AI vừa hỏi', gift_ack: 'cảm ơn quà', game_update: 'bình luận 2048',
  thanks_grouped: 'cảm ơn follow/chia sẻ', join_grouped: 'chào nhóm mới vào', join_no_pending_comments: 'chào người mới',
  expired: 'quá 35 giây', expired_join: 'lời chào quá hạn', cooldown: 'người này vừa được trả lời',
  queue_full: 'hàng đợi đầy', moderation: 'nội dung bị lọc', moderation_block: 'vi phạm 3 lần, chặn trong phiên',
  duplicate: 'trùng nội dung', queue_cleared: 'xóa hàng đợi', operator_skip: 'bạn bỏ qua', operator_block: 'bạn chặn',
  operator_topic: 'đổi chủ đề', completed: 'xong', privacy: 'lệnh bộ nhớ người xem',
  noise_emoji_only: 'chỉ có icon/emoji', noise_number_only: 'chỉ có số', noise_repeated: 'ký tự lặp',
  noise_promo: 'xin follow/tương tác chéo', spam_model: 'd3: spam'};
const BRAIN = {off: 'Đang tắt · động tác theo từ khóa, bình luận theo quy tắc', loading: 'Đang nạp model…',
  ready: 'Đang chạy', missing: 'Chưa cài model này trong Ollama · đang dùng quy tắc',
  error: 'Không nạp được model · đang dùng quy tắc'};
function renderBrain(brain) {
  if (!brain) return;
  const calls = brain.state === 'ready' ? ` · ${brain.calls} lần` + (brain.last_ms ? ` · lần cuối ${Math.round(brain.last_ms)} ms` : '') : '';
  $('brainStatus').textContent = (brain.enabled ? brain.model + ' · ' : '') + (BRAIN[brain.state] || brain.state) + calls;
  $('brainStatus').dataset.state = brain.state;
}
const reason = text => {
  if (!text) return '';
  const [head, tail] = String(text).split(':');
  if (head === 'quiet_chat') return 'chủ động · ' + (KINDS[tail] || tail);
  if (head === 'segment_result' || head === 'segment') return 'tiết mục · ' + (KINDS[tail] || tail);
  if (head === 'operator') return 'bạn · ' + (KINDS[tail] || tail || 'thao tác');
  return REASONS[text] || text;
};

function say(text, ok = true) {
  $('feedback').textContent = text;
  $('feedback').style.color = ok ? '' : 'var(--bad)';
}

async function post(path, body) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Avatar-Token': token},
    body: JSON.stringify(body)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.error || 'Chưa thực hiện được thao tác.');
  return data;
}
async function command(action, extra = {}, done = '') {
  busy++;
  try {
    const data = await post('/api/live', {action, ...extra});
    if (data.settings) render(data);
    if (done) say(done);
    return true;
  } catch (error) { say(error.message, false); return false; }
  finally { busy--; }
}
const dialog = name => post('/api/open-dialog', {name}).then(() => say('Đã mở trong ứng dụng.')).catch(e => say(e.message, false));

function settingsFromForm() {
  const value = {};
  for (const input of document.querySelectorAll('[data-setting]')) {
    const key = input.dataset.setting;
    value[key] = input.type === 'checkbox' ? input.checked : input.type === 'number' ? Number(input.value) : input.value.trim();
  }
  return value;
}
function loadSettings(settings) {
  for (const input of document.querySelectorAll('[data-setting]')) {
    const value = settings[input.dataset.setting];
    if (value === undefined) continue;
    if (input.type === 'checkbox') input.checked = !!value; else input.value = value;
  }
  settingsLoaded = true;
}

const fmtTime = seconds => {
  seconds = Math.max(0, Math.round(seconds || 0));
  const h = Math.floor(seconds / 3600), m = Math.floor(seconds / 60) % 60, s = seconds % 60;
  return (h ? h + ':' + String(m).padStart(2, '0') : String(m).padStart(2, '0')) + ':' + String(s).padStart(2, '0');
};
const el = (tag, text, cls) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; };
const changed = (name, value) => { const key = JSON.stringify(value); if (keys[name] === key) return false; keys[name] = key; return true; };

let leaderboardKey = '';
function renderLeaderboard(rows) {
  const key = JSON.stringify(rows || []);
  if (key === leaderboardKey) return;
  leaderboardKey = key;
  const list = $('leaderboardList');
  if (!rows || !rows.length) { list.replaceChildren(Object.assign(document.createElement('li'), {className: 'muted small', textContent: 'Chưa có ai có điểm.'})); return; }
  list.replaceChildren(...rows.map(row => {
    const item = document.createElement('li');
    item.textContent = `${row.rank}. ${row.name} · ${row.points.toLocaleString('vi-VN')} điểm` + (row.coins ? ` (${row.coins} xu)` : '');
    return item;
  }));
}

function render(data) {
  state = data;
  if (!settingsLoaded && data.settings) loadSettings(data.settings);
  renderBrain(data.brain);
  renderLeaderboard(data.leaderboard);
  renderMusic(data.music);
  const d = data.director || {};
  const connected = data.status === 'connected';
  $('dot').classList.toggle('on', connected);
  $('statusText').textContent = (data.source === 'simulation' ? 'Giả lập · ' : '') + data.message;
  $('statusDetail').textContent = data.ready === false ? 'AI chưa sẵn sàng, đang nạp model' : (d.storage ? '' : '');
  $('modeChip').textContent = MODES[d.mode] || d.mode || '—';
  $('liveTime').textContent = connected ? fmtTime(d.room?.live_s) : '00:00';
  const silence = d.silence_s || 0, max = d.max_silence || 8;
  $('silenceValue').textContent = silence.toFixed(1).replace('.', ',') + ' s';
  $('silenceBar').style.width = Math.min(100, 100 * silence / max) + '%';
  const meter = $('silenceBar').closest('.silence');
  meter.classList.toggle('amber', connected && silence >= (d.silence_after || 4) && silence < max);
  meter.classList.toggle('red', connected && silence >= max && !d.paused && d.mode !== 'BRB');
  $('pauseBtn').textContent = d.paused ? 'Tiếp tục AI' : 'Tạm dừng AI';
  $('muteBtn').textContent = d.muted ? 'Bật tiếng' : 'Tắt tiếng';
  $('brbBtn').hidden = d.mode === 'BRB';
  $('backBtn').disabled = d.mode !== 'BRB' && d.mode !== 'ENDING';

  $('queueInfo').textContent = `${data.pending} chờ · ${data.skipped} bỏ qua` + (d.blocked ? ` · ${d.blocked} người bị chặn` : '');
  if (changed('comments', [data.comments, data.settings?.director])) renderComments(data);
  const room = d.room || {};
  $('tierInfo').textContent = `Bậc yên ${d.tier || '—'} · ${room.per_minute ?? 0} bình luận/phút`;
  const active = d.active;
  $('nowText').textContent = data.subtitle || (active ? (active.comment || KINDS[active.brief] || active.kind) : '—');
  $('nowMeta').textContent = active ? (active.viewer ? active.viewer + ' · ' : '') + (KINDS[active.brief] || active.kind) : '';
  $('nextText').textContent = KINDS[d.next_proactive] || d.next_proactive || '—';
  $('openQuestion').textContent = d.open_question || '—';
  const segment = d.poll ? `Bình chọn: ${d.poll.question} · ${d.poll.options[0]} ${d.poll.votes[0]} – ${d.poll.votes[1]} ${d.poll.options[1]} · ${Math.ceil(d.poll.remaining_s)}s`
    : d.quiz ? `Đố vui: ${d.quiz.question} · ${d.quiz.guesses} lượt đoán · ${Math.ceil(d.quiz.remaining_s)}s` : '';
  $('segmentBox').hidden = !segment;
  $('segmentText').textContent = segment;
  $('alertBox').hidden = !(d.alerts || []).length;
  if (changed('alerts', d.alerts)) $('alerts').replaceChildren(...(d.alerts || []).slice(-5).reverse().map(a => el('li', `${new Date(a.at * 1000).toLocaleTimeString('vi-VN')} · ${a.viewer}: ${a.text}`)));
  if (changed('decisions', d.decisions)) $('decisions').replaceChildren(...(d.decisions || []).slice(-14).reverse().map(item =>
    el('li', [STATES[item.state] || item.state, reason(item.reason), item.viewer, item.text].filter(Boolean).join(' · '))));
  $('topicNow').textContent = d.topic || '—';
  if (changed('health', [d.longest_silence_5m, d.fillers_used, d.llm_failures, room, d.content_errors, d.guard_rates])) {
    // M8.6: share of the AI's own lines the repeat guard had to fix in the last 30 minutes.
    const g = d.guard_rates || {}, rate = n => g.turns ? `${Math.round(100 * n / g.turns)}% (${n}/${g.turns})` : '—';
    const rows = [['Khoảng im dài nhất (5 phút)', (d.longest_silence_5m || 0).toFixed(1) + ' s'],
      ['Câu đệm đã dùng', d.fillers_used || 0], ['Lỗi model liên tiếp', d.llm_failures || 0],
      ['Người xem', room.viewers ?? '—'], ['Cao nhất', room.peak || 0], ['Tim', room.likes || 0],
      ['Câu hỏi bị chặn vì trùng (30 phút)', rate(g.question_cut || 0)],
      ['Cảm thán bị cắt (30 phút)', rate(g.phrase_cut || 0)],
      ['Lời thử lại vì giống lời cũ (30 phút)', rate(g.duplicate || 0)]];
    $('health').replaceChildren(...rows.flatMap(([k, v]) => [el('dt', k), el('dd', String(v))]));
  }
  $('contentErrors').textContent = (d.content_errors || []).length ? 'File lỗi, đang dùng mặc định: ' + d.content_errors.join(', ') : '';
  if (changed('memory', d.memory)) renderMemory(d.memory || []);
  if (changed('shortTerm', [d.guard, d.notes, data.settings?.phrase_limit])) renderShortTerm(d.guard || {}, d.notes || {}, data.settings || {});
  // A session just ended and was consolidated: refresh the long-term list if it is open.
  if (changed('consolidation', d.consolidation) && longLoaded && !$('longList').closest('[data-panel]').hidden) { loadLong(); loadSessions(); }
  renderGame(data.game, d.paused);
  renderConnect(data);
}

function renderComments(data) {
  const list = $('comments'), atTop = list.parentElement.scrollTop < 40;
  const decisions = new Map((data.director?.decisions || []).filter(x => x.id).map(x => [x.id, x.reason]));
  list.replaceChildren(...[...data.comments].reverse().map(row => {
    const li = el('li');
    li.dataset.state = row.state;
    const who = el('div', undefined, 'who');
    who.append(el('strong', row.viewer), el('span', STATES[row.state] || row.state, 'muted'));
    const why = reason(row.reason || decisions.get(row.id));
    li.append(who, el('p', row.comment));
    if (why || row.gift_claim) li.append(el('div', (row.gift_claim ? 'Bình luận nhắc quà, không phải quà thật · ' : '') + why, 'why'));
    if (['visible', 'queued'].includes(row.state)) {
      const acts = el('div', undefined, 'acts');
      const reply = el('button', 'Trả lời'); reply.onclick = () => command('reply', {id: row.id}, 'Đã xếp hàng trả lời.');
      const skip = el('button', 'Bỏ qua'); skip.onclick = () => command('skip', {id: row.id});
      const block = el('button', 'Chặn trong phiên'); block.onclick = () => confirm(`Chặn ${row.viewer} đến hết phiên?`) && command('block', {id: row.id});
      acts.append(reply, skip, block);
      li.append(acts);
    }
    return li;
  }));
  if (atTop) list.parentElement.scrollTop = 0;
}

function renderMemory(pairs) {
  $('memory').replaceChildren(...(pairs.length ? [...pairs].reverse().map(pair => {
    const li = el('li');
    const age = el('span', pair.age_s < 60 ? `${pair.age_s}s` : `${Math.round(pair.age_s / 60)} phút`, 'muted small');
    const body = el('div');
    body.append(el('div', (pair.viewers?.length ? pair.viewers.join(', ') + ': ' : '') + pair.questions.join(' / '), 'q'),
      el('div', '→ ' + pair.answer, 'a'));
    if (pair.cut) body.append(el('div', 'bị ngắt, chỉ giữ phần đã phát', 'cut'));
    const forget = el('button', 'Xóa', 'ghost');
    forget.onclick = () => command('forget_pair', {pair_id: pair.id});
    li.append(age, body, forget);
    return li;
  }) : [el('li', 'Chưa có cặp hỏi–đáp nào trong bộ nhớ.', 'muted')]));
}

// -- Memory tab (M8.5) ---------------------------------------------------------------------
const SCOPES = {self: 'Nhân vật', room: 'Phòng', episode: 'Buổi live'};
const ITEM_KINDS = {fact: 'dữ kiện', preference: 'sở thích', joke: 'trò đùa', promise: 'lời hứa', summary: 'tóm tắt'};
const NOTE_KINDS = {said: 'đã bàn', viewer: 'người xem kể', loop: 'việc còn dở', joke: 'trò đùa chung'};
const DROPPED = {no_evidence: 'không có trong lời đã nói', viewer_name: 'có tên người xem', unsafe: 'không an toàn',
  length: 'quá dài', cut: 'bị cắt cụt'};
const ago = s => s < 60 ? `${s}s` : s < 3600 ? `${Math.round(s / 60)} phút` : `${Math.round(s / 360) / 10} giờ`;
const when = ms => ms ? new Date(ms).toLocaleString('vi-VN', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}) : '—';
const listOr = (items, empty) => items.length ? items : [el('li', empty, 'muted')];
function memRow(text, meta, button) {
  const li = el('li'), body = el('div');
  body.append(el('div', text), el('div', meta, 'muted small'));
  li.append(body);
  if (button) li.append(button);
  return li;
}
function actButton(label, run) { const b = el('button', label, 'ghost'); b.onclick = run; return b; }

function renderShortTerm(guard, notes, settings) {
  $('askedList').replaceChildren(...listOr((guard.asked || []).map(q => memRow(q.text,
    `${ago(q.age_s)} trước · ${q.left_s ? 'còn cấm ' + ago(q.left_s) : 'chỉ cấm với người đã được hỏi'}`,
    actButton('Cho hỏi lại', () => command('guard_forget', {kind: 'question', text: q.text}, 'AI được hỏi lại câu này.'))
  )), 'Chưa có câu hỏi nào trong buổi.'));
  $('phraseRule').textContent = `Tối đa ${settings.phrase_limit ?? 2} lần trong 10 lời`;
  $('phraseList').replaceChildren(...listOr((guard.phrases || []).filter(p => p.count >= 2 || p.banned).map(p => memRow(p.text,
    `${p.count} lần trong 10 lời gần nhất` + (p.banned ? ' · đang cấm' : ''),
    p.banned ? actButton('Cho dùng lại', () => command('guard_forget', {kind: 'phrase', text: p.text}, 'AI được dùng lại cụm này.')) : null
  )), 'Chưa có cảm thán nào lặp lại.'));
  const resting = (guard.topics || []).map(t => memRow(t.text, `đang nghỉ · còn ${ago(t.left_s)}`,
    actButton('Cho nhắc lại', () => command('guard_forget', {kind: 'topic', text: t.text}, 'Chủ đề được nhắc lại.'))));
  const mentions = (guard.mentions || []).filter(m => !m.resting).map(m => memRow(m.text, `${m.count}/10 lời gần nhất`));
  $('topicList').replaceChildren(...listOr([...resting, ...mentions], 'Chưa có chủ đề nào được nhắc nhiều.'));
  $('notesInfo').textContent = notes.items ? `${notes.items.length} ghi chú · ${notes.raw || 0} chưa gộp` : '';
  $('noteList').replaceChildren(...listOr([...(notes.items || [])].reverse().map(n => memRow(n.text,
    `${NOTE_KINDS[n.kind] || n.kind} · ${ago(n.age_s)} trước` + (n.used ? ' · đã nhắc' : ''),
    actButton('Xóa', () => command('note_forget', {note_id: n.id}, 'Đã xóa ghi chú.'))
  )), 'Chưa có ghi chú. Cặp hỏi–đáp rơi khỏi bộ nhớ ngắn hạn sẽ thành ghi chú.'));
}

let longOffset = 0, longItems = [], longLoaded = false, longTimer = null, longStatus = {};
const selected = new Set();
async function getJSON(path) {
  const response = await fetch(path, {headers: {'X-Avatar-Token': token}, cache: 'no-store'});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.error || 'Chưa tải được bộ nhớ dài hạn.');
  return data;
}
async function loadLong(append = false) {
  const filter = $('longScope').value, params = new URLSearchParams({q: $('longSearch').value.trim(), offset: append ? longOffset : 0});
  if (SCOPES[filter]) params.set('scope', filter);
  if (filter === 'pending') params.set('status', 'pending');
  if (filter === 'latest') params.set('latest', '1');
  try {
    const data = await getJSON('/api/live/memory?' + params);
    longItems = append ? longItems.concat(data.items) : data.items;
    longOffset = data.offset + data.items.length;
    if (!append) selected.clear();
    longLoaded = true;
    renderLong(data);
  } catch (error) { say(error.message, false); }
}
async function memoryAction(action, extra = {}, done = '') {
  busy++;
  try {
    const data = await post('/api/live', {action, ...extra});
    if (done) say(done);
    return data;
  } catch (error) { say(error.message, false); return null; }
  finally { busy--; await loadLong(); }
}

function renderMemoryStatus(s) {
  longStatus = s;
  const parts = [];
  parts.push(s.long_memory ? 'Bộ nhớ dài hạn: bật' + (s.in_use ? ', đang dùng trong buổi live' : '') : 'Bộ nhớ dài hạn: tắt (không đưa vào prompt, vẫn xem và xóa được)');
  parts.push(`${s.items} mục · ${s.active} đang dùng` + (s.pending ? ` · ${s.pending} chờ duyệt` : '') + (s.pinned ? ` · ${s.pinned} ghim` : ''));
  if (s.model) {
    const e = s.embedder;
    parts.push(`Tìm theo nghĩa: ${s.model} · ${s.vectors}/${s.active} mục có vector` +
      (e ? ` · ${e.used} lượt dùng vector, ${e.fallback} lượt chỉ dùng từ khóa` + (e.error ? ` · lỗi: ${e.error}` : '') : ''));
  } else parts.push('Tìm theo nghĩa: tắt');
  $('memoryStatus').textContent = parts.join(' · ');
  const c = s.consolidation;
  $('consolidationStatus').textContent = !c ? 'Chưa hợp nhất buổi nào từ khi mở ứng dụng.'
    : c.error && !c.episode ? `Hợp nhất gần nhất lỗi: ${c.error}`
    : `Hợp nhất gần nhất ${when(c.at * 1000)} (${c.source === 'model' ? 'model tóm tắt' : 'trích xuất, không model'}): ` +
      `thêm ${(c.added || []).length}, sửa ${(c.updated || []).length}, đã biết ${c.known || 0}, dọn ${c.removed || 0}` +
      ((c.dropped || []).length ? ` · bỏ ${c.dropped.length}: ` + c.dropped.map(d => `"${d.text}" (${DROPPED[d.reason] || d.reason})`).join('; ') : '');
  const review = s.review_mode === 'review' || s.pending > 0;
  $('longScope').querySelector('[value=pending]').hidden = !review;
  $('longApproveSelected').hidden = !review;
}

let lastLong = null;
function renderLong(data) {
  lastLong = data;
  renderMemoryStatus(data.status);
  $('longCount').textContent = `${data.total} mục` + (longItems.length < data.total ? ` · đang xem ${longItems.length}` : '');
  $('longMore').hidden = longItems.length >= data.total;
  $('longList').replaceChildren(...listOr(longItems.map(longRow), $('longSearch').value.trim() || $('longScope').value ? 'Không có mục nào khớp.' : 'Bộ nhớ dài hạn đang trống. Mục mới có sau khi một buổi TikTok LIVE kết thúc, hoặc thêm tay bên dưới.'));
  updateSelection();
}

function longRow(item) {
  const li = el('li', undefined, 'long-item');
  li.dataset.id = item.id;
  const box = el('input');
  box.type = 'checkbox';
  box.checked = selected.has(item.id);
  box.setAttribute('aria-label', 'Chọn mục');
  box.onchange = () => { box.checked ? selected.add(item.id) : selected.delete(item.id); updateSelection(); };
  const body = el('div', undefined, 'body'), text = el('p', item.text, 'text');
  const badges = el('div', undefined, 'badges');
  badges.append(el('span', SCOPES[item.scope] || item.scope, 'badge'), el('span', ITEM_KINDS[item.kind] || item.kind, 'badge'));
  if (item.new) badges.append(el('span', 'mới', 'badge new'));
  if (item.pinned) badges.append(el('span', 'ghim', 'badge pin'));
  if (item.status === 'pending') badges.append(el('span', 'chờ duyệt', 'badge wait'));
  if (!item.vector && longStatus.model) badges.append(el('span', 'chưa có vector', 'badge'));
  const session = /^live-(\d{12,})$/.exec(item.source_session || '');  // live-<start ms>
  const meta = [session ? 'Buổi ' + when(Number(session[1])) : item.source_session ? 'Buổi ' + item.source_session : 'Thêm tay',
    'tạo ' + when(item.created_ms), item.use_count ? `dùng ${item.use_count} lần, lần cuối ${when(item.last_used_ms)}` : 'chưa dùng'];
  body.append(badges, text, el('div', meta.join(' · '), 'muted small'));
  const acts = el('div', undefined, 'acts');
  const edit = el('button', 'Sửa');
  edit.onclick = () => {
    const area = el('textarea');
    area.value = item.text; area.maxLength = 200; area.rows = 2;
    area.setAttribute('aria-label', 'Nội dung mục');
    const save = el('button', 'Lưu', 'primary'), cancel = el('button', 'Hủy');
    save.onclick = () => memoryAction('memory_edit', {id: item.id, text: area.value.trim()}, 'Đã sửa. Vector được tính lại ở nền.');
    cancel.onclick = () => renderLong(lastLong);
    text.replaceWith(area);
    acts.replaceChildren(save, cancel);
    area.focus();
  };
  const pin = el('button', item.pinned ? 'Bỏ ghim' : 'Ghim');
  pin.onclick = () => memoryAction('memory_pin', {id: item.id, pinned: !item.pinned}, item.pinned ? 'Đã bỏ ghim.' : 'Đã ghim: mục không bị dọn.');
  acts.append(edit, pin);
  if (item.status === 'pending') {
    const approve = el('button', 'Duyệt');
    approve.onclick = () => memoryAction('memory_approve', {ids: [item.id]}, 'Đã duyệt.');
    acts.append(approve);
  }
  const remove = el('button', 'Xóa', 'warn');
  remove.onclick = () => confirm(`Xóa mục này? Không khôi phục được.\n\n${item.text}`) && memoryAction('memory_delete', {ids: [item.id]}, 'Đã xóa.');
  acts.append(remove);
  li.append(box, body, acts);
  return li;
}
function updateSelection() {
  const ids = longItems.map(i => i.id);
  $('longDeleteSelected').disabled = !selected.size;
  $('longApproveSelected').disabled = !selected.size;
  $('longDeleteSelected').textContent = selected.size ? `Xóa ${selected.size} mục đã chọn` : 'Xóa mục đã chọn';
  $('longSelectAll').checked = ids.length > 0 && ids.every(id => selected.has(id));
}

const DIRS = {UP: '↑ Lên', DOWN: '↓ Xuống', LEFT: '← Trái', RIGHT: '→ Phải'};
function renderGame(game, paused) {
  const active = Array.isArray(game?.board) && game.board.length && ['running', 'paused', 'finished'].includes(game.status);
  const legal = game?.legal_actions || [], vote = game?.vote;
  $('gameStart').disabled = !!paused || (active && game.status !== 'finished');
  $('gameStop').disabled = !active;
  $('gameVote').disabled = !!paused || !active || !legal.length || !!vote;
  $('gameBoard').hidden = !active;
  $('gameStatus').textContent = active ? `Điểm ${game.score} · Ô lớn nhất ${game.max_tile}` + (vote ? ` · Bình chọn ${Math.ceil(vote.remaining_s)}s` : '') : 'Chưa có ván 2048.';
  if (!changed('game', [game?.board, legal, active, paused, !!vote])) return;
  $('gameBoard').replaceChildren(...(active ? game.board.flat().map(tile => el('span', tile || '·')) : []));
  $('gameMoves').replaceChildren(...(active ? legal.map(move => {
    const button = el('button', DIRS[move] || move);
    button.disabled = !!paused || !!vote;
    button.onclick = () => command('game_step', {move, version: game.version});
    return button;
  }) : []));
}

function renderConnect(data) {
  const connected = data.status === 'connected', connecting = data.status === 'connecting';
  $('connectBtn').disabled = connected || connecting;
  $('disconnectBtn').disabled = !connected && !connecting;
  $('username').disabled = connected || connecting;
  document.querySelector('[data-setting=director]').disabled = connected || connecting;
  $('connectStatus').textContent = data.message;
  const obs = data.outputs?.obs, vts = data.outputs?.vts;
  const names = {disabled: 'Chưa cấu hình', configured: 'Đã cấu hình', ok: 'Hoạt động', unavailable: 'Không kết nối được',
    invalid_config: 'Cấu hình không hợp lệ', credentials_required: 'Cần cấp quyền'};
  $('outputStatus').textContent = [['OBS', obs], ['VTube Studio', vts]].filter(([, o]) => o).map(([n, o]) => n + ' · ' + (names[o.status] || o.status)).join(' / ') || 'Chưa cấu hình';
  const scenes = obs?.scenes || [];
  $('sceneForm').hidden = !scenes.length;
  if (changed('scenes', scenes)) $('scene').replaceChildren(...scenes.map(s => new Option(s, s)));
}

// -- Memory tab: sessions, private chat, reset (M11) --------------------------------------
const EVENT_NAMES = {comment: 'bình luận', gift: 'quà', join: 'lượt vào', follow: 'follow', share: 'chia sẻ', like: 'thích'};
const TURN_KINDS = {comment: 'bình luận', gift: 'quà', idle: 'tự nói'};
const LINE_KINDS = {comment: 'đáp bình luận', idle: 'tự nói', gift: 'cảm ơn quà', join: 'chào', thanks: 'cảm ơn', follow: 'cảm ơn follow', share: 'cảm ơn chia sẻ'};
const clock = ms => new Date(ms).toLocaleTimeString('vi-VN', {hour: '2-digit', minute: '2-digit'});
const lasted = (start, end) => {
  const m = Math.max(0, Math.round(((end || Date.now()) - start) / 60000));
  return m < 60 ? `${m} phút` : `${Math.floor(m / 60)} giờ ${m % 60} phút`;
};
const openSessions = new Set();

async function loadSessions() {
  try { renderSessions(await getJSON('/api/live/memory/sessions')); }
  catch (error) { $('sessionsInfo').textContent = error.message; }
}
function sessionSummary(s) {
  const events = Object.entries(s.events || {}).filter(([, n]) => n).map(([k, n]) => `${n} ${EVENT_NAMES[k] || k}`);
  const parts = [events.length ? events.join(', ') : 'không còn sự kiện', `${s.turns} lượt trong nhật ký`];
  if (s.lines || s.notes) parts.push(`ngắn hạn: ${s.lines} lời, ${s.notes} ghi chú`);
  parts.push(`${s.long} mục dài hạn` + (s.shared ? ' (dùng chung với phiên nối tiếp)' : ''));
  return parts.join(' · ');
}
function renderSessions(data) {
  const list = data.sessions || [];
  $('sessionsInfo').textContent = list.length
    ? `${list.length} phiên` + (data.consolidating ? ' · đang lưu bộ nhớ dài hạn của phiên vừa ngắt' : '')
    : 'Chưa có phiên nào. Phiên được tạo khi bấm Kết nối với TikTok LIVE.';
  $('sessionList').replaceChildren(...list.map(sessionRow));
}
function sessionRow(s) {
  const li = el('li', undefined, 'session'), head = el('div', undefined, 'head'), info = el('div');
  const end = s.ended_ms ? when(s.ended_ms) : s.active ? 'đang kết nối' : 'không ghi nhận';
  const title = el('div', `${when(s.started_ms)} → ${end} · ${lasted(s.started_ms, s.ended_ms)}`, 'when');
  if (s.active) title.append(' ', el('span', 'Đang kết nối', 'badge new'));
  info.append(title, el('div', `Phòng ${s.room || '—'}` + (s.viewers ? ` · ${s.viewers} người xem đã ghi nhớ` : ''), 'muted small'),
    el('div', sessionSummary(s), 'muted small'));
  const acts = el('div', undefined, 'acts');
  const view = actButton(openSessions.has(s.id) ? 'Ẩn' : 'Xem', () => {
    if (openSessions.delete(s.id)) { li.querySelector('.detail')?.remove(); view.textContent = 'Xem'; return; }
    openSessions.add(s.id); view.textContent = 'Ẩn'; showSession(s, li);
  });
  const remove = actButton('Xóa phiên', () => deleteSession(s));
  remove.classList.add('warn');
  acts.append(view, remove);
  head.append(info, acts);
  li.append(head);
  if (openSessions.has(s.id)) showSession(s, li);
  return li;
}
function detailSection(title, items, empty) {
  const list = el('ul');
  list.replaceChildren(...(items.length ? items : [el('li', empty, 'muted')]));
  return [el('h4', title), list];
}
async function showSession(s, li) {
  const box = el('div', 'Đang tải…', 'detail muted small');
  li.querySelector('.detail')?.remove();
  li.append(box);
  try {
    const d = await getJSON('/api/live/memory/session?id=' + encodeURIComponent(s.id));
    const parts = [];
    if (d.active) parts.push(...detailSection('Cặp hỏi–đáp đang trong bộ nhớ ngắn hạn', d.pairs.map(p => {
      const item = el('li', p.questions.join(' / '));
      item.append(el('div', '→ ' + p.answer, 'a'));
      return item;
    }), 'Không có cặp nào.'));
    parts.push(...detailSection(`Bộ nhớ dài hạn rút ra từ phiên (${d.long.length})`, d.long.map(item => {
      const row = memRow(item.text, `${SCOPES[item.scope] || item.scope} · ${ITEM_KINDS[item.kind] || item.kind}` + (item.pinned ? ' · ghim' : ''),
        actButton('Xóa', async () => {
          if (confirm(`Xóa mục dài hạn này?\n\n${item.text}`) && await memoryAction('memory_delete', {ids: [item.id]}, 'Đã xóa mục dài hạn.')) loadSessions();
        }));
      row.style.display = 'flex'; row.style.justifyContent = 'space-between'; row.style.gap = '10px';
      return row;
    }), 'Không có mục dài hạn nào từ phiên này.'));
    parts.push(...detailSection(`Lời AI đã nói, giữ để không lặp lại (${d.lines.length})`,
      d.lines.map(line => el('li', `${clock(line.at_ms)} · ${LINE_KINDS[line.kind] || line.kind} · ${line.text}`)),
      'Không còn (bộ nhớ ngắn hạn trên đĩa tự xóa 2 giờ sau lời cuối của kênh).'));
    parts.push(...detailSection(`Ghi chú buổi (${d.notes.length})`,
      d.notes.map(note => el('li', `${clock(note.at_ms)} · ${NOTE_KINDS[note.kind] || note.kind} · ${note.text}`)), 'Không có ghi chú.'));
    parts.push(...detailSection(`Bình luận và lời đáp trong nhật ký phản hồi (${d.turns_total}` + (d.turns_total > d.turns.length ? `, hiện ${d.turns.length} gần nhất` : '') + ')',
      d.turns.map(turn => {
        const item = el('li', `${clock(turn.at_ms)} · ${TURN_KINDS[turn.event_type] || turn.event_type || 'lượt'}` + (turn.input ? ` · ${turn.input}` : ''));
        if (turn.output) item.append(el('div', '→ ' + turn.output, 'a'));
        return item;
      }), 'Không có lượt nào.'));
    box.className = 'detail';
    box.replaceChildren(...parts);
  } catch (error) { box.textContent = error.message; }
}
async function deleteSession(s) {
  if (!confirm(`Xóa phiên ${when(s.started_ms)}?\n\n${sessionSummary(s)}\n\nAI sẽ quên mọi thứ từ phiên này. Không khôi phục được.`)) return;
  const data = await memoryAction('memory_session_delete', {session_id: s.id});
  if (data) {
    const r = data.result;
    say(`Đã xóa phiên: ${r.short} mục ngắn hạn, ${r.long} mục dài hạn, ${r.events} sự kiện, ${r.turns} lượt nhật ký.`);
    openSessions.delete(s.id);
  }
  loadSessions();
}
async function loadChat() {
  try {
    const data = await getJSON('/api/chat/memory');
    $('chatInfo').textContent = `${data.memories.length} điều đang nhớ · ${data.history} tin nhắn trong lịch sử`;
    $('chatMemList').replaceChildren(...listOr(data.memories.map(m => memRow(m.text, '', actButton('Xóa', async () => {
      if (confirm(`AI quên điều này?\n\n${m.text}`) && await memoryAction('chat_memory_delete', {id: m.id}, 'Đã xóa.')) loadChat();
    }))), 'AI chưa nhớ điều gì riêng về bạn.'));
  } catch (error) { $('chatInfo').textContent = error.message; }
}
function loadMemoryTab() { loadLong(); loadSessions(); loadChat(); }
$('sessionsRefresh').onclick = loadSessions;
$('resetMemory').onclick = async () => {
  if (!confirm('Reset TOÀN BỘ bộ nhớ: ngắn hạn, dài hạn, mọi phiên LIVE, hồ sơ người xem, nhật ký phản hồi, lịch sử chat riêng và các điều AI nhớ về bạn?\n\nKhông khôi phục được.')) return;
  const typed = prompt('Gõ XÓA để xác nhận lần cuối.');
  if (typed === null) return;
  const data = await memoryAction('memory_reset', {confirm: typed.trim()});
  if (data) {
    const r = data.result;
    say(`Đã reset toàn bộ bộ nhớ: ${r.long} mục dài hạn, ${r.chat.history} tin nhắn chat riêng, ${r.chat.memories} điều đã nhớ về bạn.`);
    openSessions.clear();
  }
  loadSessions();
  loadChat();
};

// -- wiring ------------------------------------------------------------------------------
for (const tab of document.querySelectorAll('[role=tab]')) {
  tab.onclick = () => {
    for (const other of document.querySelectorAll('[role=tab]')) other.setAttribute('aria-selected', String(other === tab));
    for (const panel of document.querySelectorAll('[data-panel]')) panel.hidden = panel.dataset.panel !== tab.dataset.tab;
    if (tab.dataset.tab === 'memory') loadMemoryTab();
  };
}
$('longFilter').onsubmit = event => { event.preventDefault(); loadLong(); };
$('longSearch').oninput = () => { clearTimeout(longTimer); longTimer = setTimeout(() => loadLong(), 250); };
$('longScope').onchange = () => loadLong();
$('longMore').onclick = () => loadLong(true);
$('memoryRefresh').onclick = loadMemoryTab;
$('memoryReindex').onclick = () => memoryAction('memory_reindex', {}, 'Đang tính vector còn thiếu ở nền.');
$('longSelectAll').onchange = event => {
  for (const item of longItems) event.target.checked ? selected.add(item.id) : selected.delete(item.id);
  for (const box of document.querySelectorAll('#longList .long-item > input')) box.checked = event.target.checked;
  updateSelection();
};
$('longDeleteSelected').onclick = () => selected.size && confirm(`Xóa ${selected.size} mục đã chọn? Không khôi phục được.`)
  && memoryAction('memory_delete', {ids: [...selected]}, `Đã xóa ${selected.size} mục.`);
$('longApproveSelected').onclick = () => selected.size && memoryAction('memory_approve', {ids: [...selected]}, 'Đã duyệt.');
$('longAdd').onsubmit = async event => {
  event.preventDefault();
  const text = $('addText').value.trim();
  if (!text) return;
  if (await memoryAction('memory_add', {scope: $('addScope').value, kind: $('addKind').value, text}, 'Đã thêm và ghim.')) $('addText').value = '';
};
$('clearScopeBtn').onclick = () => {
  const scope = $('clearScope').value;
  if (confirm(`Xóa mọi mục "${SCOPES[scope]}" trong bộ nhớ dài hạn, kể cả mục ghim? Không khôi phục được.`))
    memoryAction('memory_clear', {scope}, `Đã xóa phạm vi ${SCOPES[scope]}.`);
};
$('clearLong').onclick = () => {
  if (!confirm('Xóa TOÀN BỘ bộ nhớ dài hạn (nhân vật, phòng, các buổi live), kể cả mục ghim? Không khôi phục được.')) return;
  const typed = prompt('Gõ XÓA để xác nhận lần cuối.');
  if (typed !== null) memoryAction('memory_clear', {scope: 'all', confirm: typed.trim()}, 'Đã xóa toàn bộ bộ nhớ dài hạn.');
};
$('clearLog').onclick = () => confirm('Xóa toàn bộ nhật ký phản hồi (bình luận và lời đáp của các lượt cũ, số đo thời gian)?')
  && memoryAction('clear_response_log', {}, 'Đã xóa nhật ký phản hồi.');
$('exportMemory').onclick = async () => {
  try {
    const response = await fetch('/api/live/memory/export', {headers: {'X-Avatar-Token': token}, cache: 'no-store'});
    if (!response.ok) throw Error('Chưa xuất được bộ nhớ dài hạn.');
    const link = el('a');
    link.href = URL.createObjectURL(await response.blob());
    link.download = `live-memory-${new Date().toISOString().slice(0, 10)}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    say('Đã xuất bộ nhớ dài hạn.');
  } catch (error) { say(error.message, false); }
};
for (const button of document.querySelectorAll('[data-dialog]')) button.onclick = () => dialog(button.dataset.dialog);
for (const button of document.querySelectorAll('[data-segment]')) button.onclick = () => command('segment', {kind: button.dataset.segment}, 'Đã xếp tiết mục, AI sẽ nói ở lượt kế tiếp.');
const togglePause = () => command(state?.director?.paused ? 'resume' : 'pause');
const toggleMute = () => command(state?.director?.muted ? 'unmute' : 'mute');
$('pauseBtn').onclick = togglePause;
$('muteBtn').onclick = toggleMute;
$('stopBtn').onclick = () => command('stop_speech');
$('brbBtn').onclick = () => command('brb', {}, 'Tạm nghỉ: AI im có chủ đích. Bấm "Quay lại sau nghỉ" để tiếp tục.');
$('backBtn').onclick = () => command('back');
$('endBtn').onclick = () => confirm('Cho AI chào kết thúc buổi live?') && command('ending', {}, 'AI sẽ tóm tắt và chào kết thúc. Ngắt kết nối khi xong.');
$('panicBtn').onclick = async () => { await command('mute'); await command('clear'); say('Đã tắt tiếng và xóa hàng đợi. Bấm "Bật tiếng" khi sẵn sàng.'); };
$('topicForm').onsubmit = async event => { event.preventDefault(); const topic = $('topicInput').value.trim(); if (topic && await command('topic', {topic}, 'Đã đổi chủ đề.')) $('topicInput').value = ''; };
$('sayForm').onsubmit = async event => { event.preventDefault(); const text = $('sayInput').value.trim(); if (text && await command('say', {text}, 'AI sẽ nói ở lượt kế tiếp.')) $('sayInput').value = ''; };
$('clearMemory').onclick = () => confirm('Xóa toàn bộ bộ nhớ ngắn hạn của buổi này (cặp hỏi–đáp, sổ lời đã nói, ghi chú buổi), kể cả bản lưu trên đĩa?') && command('clear_short_term', {}, 'Đã xóa bộ nhớ ngắn hạn.');
$('gameStart').onclick = () => command('game_start');
$('gameStop').onclick = () => command('game_stop');
$('gameVote').onclick = () => command('game_vote');
$('reloadContent').onclick = () => command('reload_content', {}, 'Đã tải lại nội dung soạn sẵn.');

// Background music: its own endpoint (the file is uploaded as raw bytes).
const MUSIC_STATES = {stopped: 'Đang tắt', no_file: 'Chưa có tệp nhạc', playing: 'Đang phát',
  paused: 'Tạm dừng vì quà bài hát', ended: 'Đã phát hết (không lặp)', error: 'Lỗi phát nhạc'};
let musicEditing = 0, musicTimer = null;
function renderMusic(music) {
  if (!music) return;
  const s = music.settings;
  $('musicState').textContent = (MUSIC_STATES[music.state] || music.state) + (music.error ? ': ' + music.error : '');
  $('musicName').textContent = s.file ? s.file_name + (s.duration ? ' · ' + fmtTime(s.duration) : '') : 'Chưa có tệp';
  $('musicClear').hidden = !s.file;
  if (musicEditing) return;
  $('musicEnabled').checked = s.enabled;
  $('musicLoop').checked = s.loop;
  $('musicPause').checked = s.pause_on_song;
  $('musicVolume').value = Math.round(s.volume * 100);
  $('musicVolumeText').textContent = Math.round(s.volume * 100) + '%';
}
async function saveMusic(done = '') {
  musicEditing++;
  try {
    const data = await post('/api/background-music', {action: 'save', settings: {
      enabled: $('musicEnabled').checked, loop: $('musicLoop').checked, pause_on_song: $('musicPause').checked,
      volume: Number($('musicVolume').value) / 100}});
    musicEditing--; renderMusic(data.music);
    if (done) say(done);
  } catch (error) { musicEditing--; say(error.message, false); }
}
for (const id of ['musicEnabled', 'musicLoop', 'musicPause']) $(id).addEventListener('change', () => saveMusic('Đã lưu nhạc nền.'));
$('musicVolume').addEventListener('input', () => {
  $('musicVolumeText').textContent = $('musicVolume').value + '%';
  clearTimeout(musicTimer);
  musicTimer = setTimeout(() => saveMusic(), 150);  // the volume changes while dragging
});
$('musicFile').addEventListener('change', async () => {
  const file = $('musicFile').files[0];
  if (!file) return;
  say('Đang tải nhạc nền lên…');
  try {
    const response = await fetch('/api/background-music/file?name=' + encodeURIComponent(file.name),
      {method: 'POST', headers: {'X-Avatar-Token': token}, body: file});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.error || 'Chưa tải được tệp nhạc.');
    renderMusic(data.music); say('Đã đặt nhạc nền: ' + file.name);
  } catch (error) { say(error.message, false); }
  $('musicFile').value = '';
});
$('musicClear').onclick = () => post('/api/background-music', {action: 'clear_file'})
  .then(data => { renderMusic(data.music); say('Đã xóa tệp nhạc nền.'); }).catch(e => say(e.message, false));
$('openSimulator').onclick = () => window.open('/simulator.html#' + token, 'linh-comment-simulator');
$('openGifts').onclick = () => window.open('/gifts.html#' + token, 'linh-gift-settings');
$('saveSettings').onclick = () => command('save', {settings: settingsFromForm()}, 'Đã lưu cài đặt.');
for (const input of document.querySelectorAll('[data-setting]')) {
  if (input.id === 'username') continue;
  input.addEventListener('change', () => command('save', {settings: settingsFromForm()}, 'Đã lưu.'));
}
$('connectBtn').onclick = () => command('connect', {settings: settingsFromForm()});
$('disconnectBtn').onclick = () => command('disconnect');
$('clearQueue').onclick = () => command('clear', {}, 'Đã xóa hàng đợi.');
$('leaderboardReset').onclick = () => { if (confirm('Đặt lại bảng xếp hạng Top Viewer về 0?')) command('leaderboard_reset', {}, 'Đã đặt lại bảng xếp hạng.'); };
$('sceneForm').onsubmit = event => { event.preventDefault(); command('scene', {scene: $('scene').value}); };
$('stageUrl').value = location.origin + '/stage.html#' + token;
$('overlayUrl').value = location.origin + '/live-overlay.html';
for (const id of ['stageUrl', 'overlayUrl']) $(id).onfocus = event => event.target.select();

$('loadProfiles').onclick = async () => {
  try {
    const response = await fetch('/api/live/profiles', {headers: {'X-Avatar-Token': token}, cache: 'no-store'});
    if (!response.ok) throw Error('Chưa tải được bộ nhớ người xem.');
    const profiles = await response.json();
    $('profiles').replaceChildren(...profiles.map(profile => {
      const li = el('li');
      li.append(el('strong', profile.actor_id), el('p', `${profile.session_count} phiên · ${profile.comments_total} bình luận · ${(profile.facts || []).join(' · ') || 'chưa có sở thích'}`, 'muted small'));
      const forget = el('button', 'Xóa hồ sơ');
      forget.onclick = () => confirm('Xóa hồ sơ và sở thích của người xem này?') && command('forget', {actor_id: profile.actor_id}).then(() => $('loadProfiles').click());
      li.append(forget);
      return li;
    }));
    $('profilesStatus').textContent = profiles.length ? `${profiles.length} hồ sơ đã đồng ý ghi nhớ.` : 'Chưa có hồ sơ.';
  } catch (error) { $('profilesStatus').textContent = error.message; }
};

addEventListener('keydown', event => {
  if (event.target.closest('input,textarea,select') || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.code === 'Space') { event.preventDefault(); togglePause(); }
  else if (event.key === 'm' || event.key === 'M') toggleMute();
  else if (event.key === 'Escape') command('stop_speech');
  else if (event.key === 't' || event.key === 'T') { event.preventDefault(); $('topicInput').focus(); }
});

// Live updates: Server-Sent Events, with polling as a fallback.
function poll() {
  fetch('/api/live', {headers: {'X-Avatar-Token': token}, cache: 'no-store'})
    .then(r => r.ok ? r.json() : Promise.reject())
    .then(data => { if (!busy) render(data); })
    .catch(() => say('Mất kết nối với ứng dụng. Mở lại từ thanh bên của ứng dụng.', false))
    .finally(() => setTimeout(poll, 1000));
}
if (window.EventSource) {
  const source = new EventSource('/api/live/events?token=' + encodeURIComponent(token));
  let opened = false;
  source.onopen = () => { opened = true; };
  source.onmessage = event => { if (!busy) render(JSON.parse(event.data)); };
  source.onerror = () => { if (!opened) { source.close(); poll(); } };
} else poll();
