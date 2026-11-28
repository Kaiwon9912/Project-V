// Studio page: read-only LIVE comment list. All LIVE controls are in control.html.
const $ = id => document.getElementById(id), token = location.hash.slice(1);
const labels = {visible: 'Chưa chọn', queued: 'Chờ AI', reading: 'AI đang trả lời', replied: 'Đã trả lời',
  interrupted: 'Đã ngắt', skipped: 'Đã bỏ qua', error: 'Chưa trả lời được'};
let renderKey = '';

if ($('openControl')) $('openControl').onclick = () => window.open('/control.html#' + token, 'ai-vtuber-control');
if ($('openStage')) $('openStage').onclick = () => fetch('/api/open-dialog', {method: 'POST',
  headers: {'Content-Type': 'application/json', 'X-Avatar-Token': token}, body: JSON.stringify({name: 'stage'})});

function render(data) {
  const connected = data.status === 'connected';
  if ($('liveStatus')) $('liveStatus').textContent = data.message;
  $('liveSource').textContent = data.source === 'simulation' ? 'BÌNH LUẬN GIẢ LẬP' : 'TikTok LIVE';
  $('liveOverlay').hidden = !connected && !data.comments.length;
  $('liveQueue').textContent = `${data.pending} chờ · ${data.skipped} bỏ qua`;
  const latest = data.gifts?.events?.at(-1);
  $('giftNotice').hidden = !latest || latest.age > 12;
  if (latest) $('giftNotice').textContent = (latest.verified ? '🎁 QUÀ TỪ TIKTOK · ' : '🧪 QUÀ GIẢ LẬP · ') + latest.viewer + ' · ' + latest.gift.count + ' × ' + latest.gift.name;
  $('liveEmpty').hidden = data.comments.length > 0;
  const key = JSON.stringify(data.comments);
  if (key === renderKey) return;
  renderKey = key;
  const list = $('liveComments'), atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 45;
  list.replaceChildren(...data.comments.map(row => {
    const li = document.createElement('li');
    li.dataset.state = row.state;
    const name = document.createElement('strong');
    name.textContent = row.viewer;
    const text = document.createElement('p');
    text.textContent = row.comment;
    const state = document.createElement('small');
    state.textContent = labels[row.state] || row.state;
    li.append(name, text, state);
    return li;
  }));
  if (atBottom) list.scrollTop = list.scrollHeight;
}

async function poll() {
  try {
    const response = await fetch('/api/live', {headers: {'X-Avatar-Token': token}, cache: 'no-store'});
    if (response.ok) render(await response.json());
  } catch {}
  setTimeout(poll, 1000);
}
poll();
