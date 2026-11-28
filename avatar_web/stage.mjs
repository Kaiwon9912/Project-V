// Stage view: the viewer-facing layer only (subtitle, poll/quiz, gift, song gifts, Top Viewer, 2048). No controls.
import { createSongStrip } from './song-strip.mjs';
import { createLeaderboard } from './leaderboard.mjs';
const layer = document.createElement('div');
layer.className = 'stage-layer';
layer.innerHTML = `
 <div class="stage-badge">AI VTuber</div>
 <div class="stage-left">
  <section class="stage-card" id="stagePoll" hidden><h3></h3><div class="meta"></div><div class="stage-bars"></div></section>
  <section class="stage-card" id="stageQuiz" hidden><h3></h3><div class="meta"></div></section>
 </div>
 <div class="stage-gift" id="stageGift" hidden></div>
 <section class="stage-game" id="stageGame" hidden><div class="meta"></div><div class="board"></div></section>
 <p class="stage-subtitle" id="stageSubtitle" hidden></p>`;
document.body.append(layer);
const songStrip = createSongStrip();
layer.append(songStrip.element);
const $ = selector => layer.querySelector(selector);
const topViewers = createLeaderboard();
$('.stage-left').append(topViewers.element);

// The studio uses H / Esc to show its controls; the stage has none to show.
addEventListener('keydown', event => {
  if (['h', 'H', 'Escape'].includes(event.key)) event.stopImmediatePropagation();
}, true);
document.body.classList.add('focus-mode', 'menu-hidden');

let gameKey = '';
function render({subtitle, game, segment, gift, songs, leaderboard}) {
  songStrip.render(songs);
  topViewers.render(leaderboard);
  const text = typeof subtitle === 'string' ? subtitle : '';
  const sub = $('#stageSubtitle');
  if (sub.textContent !== text) sub.textContent = text;
  sub.hidden = !text;

  const poll = segment?.poll;
  $('#stagePoll').hidden = !poll;
  if (poll) {
    $('#stagePoll h3').textContent = poll.question;
    $('#stagePoll .meta').textContent = `Gõ 1 hoặc 2 · còn ${Math.ceil(poll.remaining_s)} giây`;
    const total = Math.max(1, poll.votes[0] + poll.votes[1]);
    $('#stagePoll .stage-bars').replaceChildren(...poll.options.map((option, i) => {
      const bar = document.createElement('div');
      bar.className = 'stage-bar';
      const fill = document.createElement('i');
      fill.style.width = `${Math.round(100 * poll.votes[i] / total)}%`;
      const label = document.createElement('span');
      label.textContent = `${i + 1} · ${option}`;
      const count = document.createElement('span');
      count.textContent = poll.votes[i];
      bar.append(fill, label, count);
      return bar;
    }));
  }
  const quiz = segment?.quiz;
  $('#stageQuiz').hidden = !quiz;
  if (quiz) {
    $('#stageQuiz h3').textContent = 'Đố vui · ' + quiz.question;
    $('#stageQuiz .meta').textContent = `${quiz.guesses} lượt đoán · còn ${Math.ceil(quiz.remaining_s)} giây`;
  }
  $('#stageGift').hidden = !gift;
  if (gift) $('#stageGift').textContent = `${gift.verified === false ? '🧪 ' : '🎁 '}${gift.viewer} · ${gift.count} × ${gift.name}`;

  const active = Array.isArray(game?.board) && ['running', 'paused', 'finished'].includes(game.status);
  $('#stageGame').hidden = !active;
  if (active) {
    $('#stageGame .meta').textContent = `2048 · Điểm ${game.score}` + (game.vote ? ` · Bình chọn ${Math.ceil(game.vote.remaining_s || 0)}s` : '');
    const key = JSON.stringify(game.board);
    if (key !== gameKey) {
      gameKey = key;
      $('#stageGame .board').replaceChildren(...game.board.flat().map(tile => {
        const cell = document.createElement('span');
        cell.textContent = tile || '';
        return cell;
      }));
    }
  }
}

async function poll() {
  try {
    const response = await fetch('/api/live/overlay', {cache: 'no-store', signal: AbortSignal.timeout(1500)});
    if (response.ok) render(await response.json());
  } catch {}
  setTimeout(poll, 300);
}
poll();
