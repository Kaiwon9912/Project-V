// Top Viewer leaderboard for the stage (stage.mjs) and the OBS overlay (live-overlay.mjs).
// Data: /api/live/overlay → leaderboard {rows: [{rank, name, points}], simulation}.
const MEDALS = ['🥇', '🥈', '🥉'];
const number = new Intl.NumberFormat('vi-VN');

export function createLeaderboard() {
  const board = document.createElement('section');
  board.className = 'top-viewers';
  board.setAttribute('aria-label', 'Bảng xếp hạng Top Viewer');
  board.hidden = true;
  const title = document.createElement('header');
  title.innerHTML = '<span aria-hidden="true">🏆</span> TOP VIEWER';
  const list = document.createElement('ol');
  board.append(title, list);
  let last = new Map();  // name -> points, to flash a row that just gained points

  function render(data) {
    const rows = data && Array.isArray(data.rows) ? data.rows : [];
    board.hidden = !rows.length;
    board.classList.toggle('simulation', !!data?.simulation);
    if (!rows.length) { last = new Map(); list.replaceChildren(); return; }
    const key = JSON.stringify(rows);
    if (board.dataset.key === key) return;
    board.dataset.key = key;
    const next = new Map();
    list.replaceChildren(...rows.map(row => {
      const item = document.createElement('li');
      item.className = 'rank-' + row.rank;
      const rank = document.createElement('span');
      rank.className = 'top-rank';
      rank.textContent = MEDALS[row.rank - 1] || String(row.rank);
      const name = document.createElement('span');
      name.className = 'top-name';
      name.textContent = row.name;
      const points = document.createElement('span');
      points.className = 'top-points';
      points.textContent = number.format(row.points);
      item.append(rank, name, points);
      if (last.has(row.name) && last.get(row.name) < row.points) item.classList.add('bump');
      next.set(row.name, row.points);
      return item;
    }));
    last = next;
  }
  return {element: board, render};
}
