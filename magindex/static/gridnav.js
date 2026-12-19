// Arrow-key navigation in cover grids (.grid .card). Enter opens the focused card.
// Up/down pick the card in the next row closest to the current column, across grids.
// The last focused card is remembered per page, so Back returns to it.
(() => {
  const cards = () => [...document.querySelectorAll('.grid .card')].filter(c => !c.hidden && c.offsetParent);
  if (!document.querySelector('.grid .card')) return;
  const key = 'gridnav:' + location.pathname + location.search;
  const box = c => c.getBoundingClientRect();
  const cx = r => (r.left + r.right) / 2;

  function go(c) {
    if (!c) return;
    c.focus({preventScroll: true});
    c.scrollIntoView({block: 'nearest'});
    sessionStorage.setItem(key, c.getAttribute('href'));
  }
  function firstVisible(list) {
    return list.find(c => box(c).bottom > 60) || list[0];
  }
  function vertical(list, cur, dir) {
    const r = box(cur);
    const rows = list.map(c => [c, box(c)]).filter(([, b]) => dir > 0 ? b.top > r.top + 5 : b.top < r.top - 5);
    if (!rows.length) return null;
    const rowTop = dir > 0 ? Math.min(...rows.map(([, b]) => b.top)) : Math.max(...rows.map(([, b]) => b.top));
    const row = rows.filter(([, b]) => Math.abs(b.top - rowTop) < 5);
    row.sort((a, b) => Math.abs(cx(a[1]) - cx(r)) - Math.abs(cx(b[1]) - cx(r)));
    return row[0][0];
  }

  document.addEventListener('keydown', e => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const k = e.key;
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(k)) return;
    const t = e.target;
    const list = cards();
    if (!list.length) return;
    if (t.matches('input, textarea, select, [contenteditable]')) {
      // From a filter box, arrow down jumps into the grid.
      if (k === 'ArrowDown' && t.matches('#filter, input[type=search]')) { e.preventDefault(); go(firstVisible(list)); }
      return;
    }
    e.preventDefault();
    const cur = t.closest && t.closest('.grid .card');
    const i = cur ? list.indexOf(cur) : -1;
    if (i < 0) return go(firstVisible(list));
    if (k === 'ArrowRight') go(list[i + 1]);
    else if (k === 'ArrowLeft') go(list[i - 1]);
    else go(vertical(list, cur, k === 'ArrowDown' ? 1 : -1));
  });
  document.addEventListener('focusin', e => {
    const c = e.target.closest && e.target.closest('.grid .card');
    if (c) sessionStorage.setItem(key, c.getAttribute('href'));
  });
  const saved = sessionStorage.getItem(key);
  const c = saved && cards().find(x => x.getAttribute('href') === saved);
  if (c && !document.activeElement.value) c.focus({preventScroll: true});
})();
