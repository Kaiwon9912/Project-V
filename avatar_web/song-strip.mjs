// Song gifts strip: the four special gifts above the model (picture, song name below).
// Used by the stage (stage.mjs) and the OBS overlay (live-overlay.mjs). Data: /api/live/overlay → songs.
export function createSongStrip() {
  const strip = document.createElement('section');
  strip.className = 'song-strip';
  strip.setAttribute('aria-label', 'Tặng quà để nghe hát');
  strip.hidden = true;
  const now = document.createElement('div');
  now.className = 'song-now';
  now.hidden = true;
  const row = document.createElement('div');
  row.className = 'song-row';
  strip.append(row, now);
  let key = '';
  const cards = new Map();

  function build(slots) {
    cards.clear();
    row.replaceChildren(...slots.map(slot => {
      const card = document.createElement('figure');
      card.className = 'song-card';
      const art = document.createElement('div');
      art.className = 'song-art';
      const image = document.createElement('img');
      image.src = slot.image;
      image.alt = slot.label || '';
      image.decoding = 'async';
      image.draggable = false;
      art.append(image);
      if (slot.coins) {
        const coins = document.createElement('span');
        coins.className = 'song-coins';
        coins.textContent = slot.coins + ' xu';
        art.append(coins);
      }
      const name = document.createElement('figcaption');
      name.textContent = slot.song;
      const bar = document.createElement('i');
      bar.className = 'song-progress';
      card.append(art, name);
      let goal = null;
      if (slot.goal > 1) {
        // Gift goal: "123/500" with a fill bar; the song plays when the goal is reached.
        goal = document.createElement('div');
        goal.className = 'song-goal';
        goal.append(document.createElement('i'), document.createElement('span'));
        card.append(goal);
      }
      card.append(bar);
      cards.set(slot.index, {card, bar, goal});
      return card;
    }));
  }

  function render(songs) {
    const show = !!(songs && Array.isArray(songs.slots) && songs.slots.length);
    strip.hidden = !show;
    document.body.classList.toggle('songs-on', show);
    if (!show) { key = ''; return; }
    const nextKey = JSON.stringify(songs.slots.map(({count, ...slot}) => slot));
    if (nextKey !== key) { key = nextKey; build(songs.slots); }
    for (const slot of songs.slots) {
      const goal = cards.get(slot.index)?.goal;
      if (!goal) continue;
      const text = `${slot.count}/${slot.goal}`;
      if (goal.lastChild.textContent !== text) goal.lastChild.textContent = text;
      goal.firstChild.style.width = `${Math.min(100, 100 * slot.count / slot.goal)}%`;
    }
    const playing = songs.playing;
    for (const [index, {card, bar}] of cards) {
      const active = playing && playing.index === index;
      card.classList.toggle('playing', !!active);
      card.classList.toggle('dimmed', !!playing && !active);
      bar.style.width = active && playing.duration ? `${Math.min(100, 100 * playing.elapsed / playing.duration)}%` : '0';
    }
    now.hidden = !playing;
    if (playing) {
      const waiting = songs.queued > 1 ? ` · còn ${songs.queued - 1} bài chờ` : '';
      const text = `${playing.simulation ? '🧪 ' : ''}♪ Đang hát tặng ${playing.viewer}${waiting}`;
      if (now.textContent !== text) now.textContent = text;
    }
  }
  return {element: strip, render};
}
