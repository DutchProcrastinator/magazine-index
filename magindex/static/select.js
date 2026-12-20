// Select mode for cover grids (#selmode button, #bulk form): click/shift-click cards to select.
(() => {
const bulk = document.getElementById('bulk');
const sel = new Set();
let selecting = false;
function refresh() {
  document.getElementById('selcount').textContent = sel.size;
  bulk.querySelectorAll('input[name=id]').forEach(e => e.remove());
  sel.forEach(id => { const i = document.createElement('input'); i.type = 'hidden'; i.name = 'id'; i.value = id; bulk.append(i); });
  document.querySelectorAll('.card[data-id]').forEach(c => c.classList.toggle('sel', sel.has(c.dataset.id)));
}
document.getElementById('selmode').onclick = e => {
  selecting = !selecting;
  bulk.hidden = !selecting;
  document.body.classList.toggle('selecting', selecting);
  e.target.textContent = selecting ? 'Done' : 'Select';
  if (!selecting) { sel.clear(); refresh(); }
};
document.getElementById('selall').onclick = () => {
  const cards = [...document.querySelectorAll('.card[data-id]')].filter(c => !c.hidden);
  const all = cards.every(c => sel.has(c.dataset.id));
  cards.forEach(c => all ? sel.delete(c.dataset.id) : sel.add(c.dataset.id));
  refresh();
};
let last = null;
document.addEventListener('click', e => {
  const c = e.target.closest('.card[data-id]');
  if (!selecting || !c) return;
  e.preventDefault();
  const cards = [...document.querySelectorAll('.card[data-id]')];
  if (e.shiftKey && last) {  // shift-click selects a range
    const [a, b] = [cards.indexOf(last), cards.indexOf(c)].sort((x, y) => x - y);
    cards.slice(a, b + 1).forEach(x => sel.add(x.dataset.id));
  } else if (sel.has(c.dataset.id)) sel.delete(c.dataset.id); else sel.add(c.dataset.id);
  last = c;
  refresh();
});
bulk.addEventListener('submit', e => { if (!sel.size) e.preventDefault(); });
})();
