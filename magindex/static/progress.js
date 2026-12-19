// Mark read progress on issue cards from localStorage.
document.querySelectorAll('.card[data-id]').forEach(c => {
  const p = JSON.parse(localStorage.getItem('progress:' + c.dataset.id) || 'null');
  if (!p) return;
  const bar = c.querySelector('.progress');
  const pct = Math.round(100 * (p.page + 1) / p.total);
  bar.style.width = pct + '%';
  if (pct >= 95) c.classList.add('read');
});
