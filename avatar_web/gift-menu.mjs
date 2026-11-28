// Avatar 3D: test gift menu. One click = the AI receives that gift (labelled as a test gift).
// While TikTok LIVE is connected the gift joins the live session; otherwise a simulation starts.
const token = location.hash.slice(1);
const TARGETS = {
  live: ['Đang LIVE thật · quà thử vào phiên LIVE', 'live'],
  simulation: ['Đang giả lập · quà vào phiên giả lập', 'sim'],
  offline: ['Chưa kết nối · click sẽ mở phiên giả lập', 'sim'],
  busy: ['TikTok đang kết nối · chờ một chút', 'busy'],
};
const STATES = {queued: 'AI sẽ phản hồi', ignored: 'quy tắc quà đang tắt / chưa đạt điều kiện', skipped: 'bị bỏ qua (nghỉ hoặc hàng chờ đầy)', duplicate: 'trùng, không tính'};

if (!document.body.classList.contains('stage-mode')) mount();

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function mount() {
  const root = el('div', 'gift-menu chrome');
  const toggle = el('button', 'gift-menu-toggle');
  toggle.type = 'button';
  toggle.innerHTML = '<span aria-hidden="true">🎁</span> Quà';
  toggle.title = 'Giả lập quà tặng · G';
  toggle.setAttribute('aria-expanded', 'false');
  toggle.setAttribute('aria-controls', 'giftMenuPanel');
  const panel = el('section', 'gift-menu-panel');
  panel.id = 'giftMenuPanel';
  panel.hidden = true;
  panel.setAttribute('aria-label', 'Giả lập quà tặng');
  panel.innerHTML = `
   <header><div><span class="gift-menu-eyebrow">GIẢ LẬP QUÀ TẶNG</span><h2>Click quà = nhận quà trên LIVE</h2></div>
    <button type="button" class="gift-menu-close" aria-label="Đóng menu quà">✕</button></header>
   <p class="gift-menu-target" role="status"></p>
   <div class="gift-menu-options">
    <label>Người tặng<input class="gift-menu-viewer" maxlength="60" value="Người xem thử"></label>
    <div class="gift-menu-count" role="group" aria-label="Số lượng quà">
     <button type="button" data-count="1" aria-pressed="true">×1</button><button type="button" data-count="5" aria-pressed="false">×5</button><button type="button" data-count="10" aria-pressed="false">×10</button><button type="button" data-count="goal" aria-pressed="false" title="Quà bài hát có mốc: gửi đúng số còn thiếu">Đủ mốc</button>
    </div>
   </div>
   <div class="gift-menu-grid" role="list"></div>
   <p class="gift-menu-feedback" role="status" aria-live="polite"></p>
   <p class="gift-menu-note">Quà thử luôn mang nhãn 🧪, không phải quà thật và không tính doanh thu. Dừng AI để ngắt.</p>`;
  root.append(panel, toggle);
  document.body.append(root);
  const $ = selector => panel.querySelector(selector);
  let count = 1, open = false, key = '', sending = false;

  function setOpen(value) {
    open = value;
    panel.hidden = !value;
    toggle.setAttribute('aria-expanded', String(value));
    root.classList.toggle('open', value);
    if (value) refresh();
  }
  toggle.onclick = () => setOpen(!open);
  $('.gift-menu-close').onclick = () => setOpen(false);
  addEventListener('keydown', event => {
    if (event.target.closest?.('input,textarea,select')) return;
    if (event.key === 'Escape' && open) { event.stopImmediatePropagation(); setOpen(false); }
    else if ((event.key === 'g' || event.key === 'G') && !event.ctrlKey && !event.metaKey && !event.altKey && !document.body.classList.contains('settings-view')) setOpen(!open);
  }, true);
  addEventListener('pointerdown', event => { if (open && !root.contains(event.target)) setOpen(false); });
  for (const button of panel.querySelectorAll('[data-count]')) {
    button.onclick = () => {
      count = button.dataset.count === 'goal' ? 'goal' : Number(button.dataset.count);
      for (const other of panel.querySelectorAll('[data-count]')) other.setAttribute('aria-pressed', String(other === button));
    };
  }

  function tell(text, error = false) {
    const box = $('.gift-menu-feedback');
    box.textContent = text;
    box.classList.toggle('error', error);
  }
  function showTarget(target) {
    const [text, tone] = TARGETS[target] || TARGETS.offline;
    const line = $('.gift-menu-target');
    line.textContent = text;
    line.dataset.tone = tone;
  }

  function tile(gift) {
    const button = el('button', 'gift-tile' + (gift.song ? ' song' : '') + (gift.song && !gift.ready ? ' not-ready' : ''));
    button.type = 'button';
    button.setAttribute('role', 'listitem');
    const art = el('span', 'gift-tile-art');
    if (gift.image) {
      const image = el('img');
      image.src = gift.image; image.alt = ''; image.draggable = false;
      art.append(image);
    } else art.textContent = gift.icon || '🎁';
    if (gift.coins) art.append(el('span', 'gift-tile-coins', gift.coins + ' xu'));
    button.append(art, el('strong', '', gift.label));
    if (gift.song) button.append(el('small', '', (gift.ready ? '🎵 ' : '🎵 chưa có MP3 · ') + gift.song));
    if (gift.goal > 1) button.append(el('span', 'gift-tile-goal', `${Math.min(gift.count, gift.goal)}/${gift.goal}`));
    else if (gift.seen) button.append(el('small', '', 'đã gặp trên LIVE'));
    button.title = `${gift.name} · Gift ID ${gift.gift_id}`;
    button.onclick = () => send(gift, button);
    return button;
  }

  async function send(gift, button) {
    if (sending) return;
    sending = true;
    button.classList.add('sending');
    const viewer = $('.gift-menu-viewer').value.trim() || 'Người xem thử';
    // "Đủ mốc": exactly what the goal still misses (test progress), 1 for gifts without a goal.
    const amount = count === 'goal' ? (gift.goal > 1 ? Math.max(1, gift.goal - gift.count) : 1) : count;
    try {
      const response = await fetch('/api/gift-menu', {method: 'POST', cache: 'no-store',
        headers: {'X-Avatar-Token': token, 'Content-Type': 'application/json'},
        body: JSON.stringify({gift_id: gift.gift_id, name: gift.name, coins: gift.coins, count: amount, viewer})});
      let result;
      try { result = await response.json(); } catch { throw Error('Mở Avatar 3D từ ứng dụng để gửi quà.'); }
      if (!response.ok) throw Error(result.error || 'Chưa gửi được quà.');
      showTarget(result.target);
      const what = `🧪 ${viewer} tặng ${amount} × ${gift.label}`;
      const progress = result.goal > 1 && !result.song ? ` Mốc 🎵: ${result.count}/${result.goal}.` : '';
      tell(result.song && result.state === 'queued' ? `${what} → đủ mốc, AI cảm ơn rồi hát “${result.song}”.`
           : `${what} → ${STATES[result.state] || result.state}.${progress}`, result.state !== 'queued' && !progress);
      refresh();
      button.classList.remove('sent'); void button.offsetWidth; button.classList.add('sent');
    } catch (error) {
      tell(error.message, true);
    } finally {
      sending = false;
      button.classList.remove('sending');
    }
  }

  async function refresh() {
    try {
      const response = await fetch('/api/gift-menu', {cache: 'no-store', headers: {'X-Avatar-Token': token}});
      if (!response.ok) throw Error(response.status === 403 ? 'Mở Avatar 3D từ ứng dụng để dùng menu quà.' : 'Chưa kết nối được ứng dụng.');
      const data = await response.json();
      showTarget(data.target);
      const next = JSON.stringify(data.gifts);
      if (next !== key) { key = next; $('.gift-menu-grid').replaceChildren(...data.gifts.map(tile)); }
    } catch (error) {
      tell(error.message, true);
    }
  }
  setInterval(() => { if (open) refresh(); }, 2500);
}
