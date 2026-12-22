// Ticking issues at outside sources and sending them to the download queue (form.picks, _pick_bar.html).
(() => {
const MANY = 20;
document.querySelectorAll('form.picks').forEach(form => {
  const boxes = () => [...form.querySelectorAll('input[name=pick]')];
  const picked = () => boxes().filter(b => b.checked);
  const all = form.querySelector('.all'), go = form.querySelector('.go'), sum = form.querySelector('.sum');
  let last = null;

  function total(p) {
    const known = p.filter(b => +b.dataset.size), unknown = p.length - known.length;
    if (!known.length) return 'sizes unknown';
    const gb = (known.reduce((n, b) => n + +b.dataset.size, 0) / 2 ** 30).toFixed(1);
    return `at most ${gb} GB${unknown ? ` plus ${unknown} of unknown size` : ''}`;
  }
  function update() {
    const p = picked(), sure = boxes().filter(b => !('unsure' in b.dataset));
    go.disabled = !p.length;
    sum.textContent = p.length ? `${p.length} selected, ${total(p)}` : '';
    all.disabled = !sure.length;
    all.checked = sure.length > 0 && sure.every(b => b.checked);
  }
  // "all" leaves out what may be in the library already or may be another magazine.
  all.onchange = () => { boxes().forEach(b => { b.checked = all.checked && !('unsure' in b.dataset); }); update(); };
  form.addEventListener('click', e => {
    if (!e.target.matches('input[name=pick]')) return;
    const list = boxes();
    if (e.shiftKey && last && list.includes(last)) {   // shift-click ticks a range
      const [a, b] = [list.indexOf(last), list.indexOf(e.target)].sort((x, y) => x - y);
      list.slice(a, b + 1).forEach(x => { x.checked = e.target.checked; });
    }
    last = e.target;
    update();
  });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const p = picked();
    if (!p.length || p.length > MANY && !confirm(`Download ${p.length} issues, ${total(p)}?`)) return;
    const body = new URLSearchParams(new FormData(form));
    go.disabled = true;
    sum.textContent = 'Adding to the queue…';
    let res;
    try {
      const r = await fetch('/downloads', {method: 'POST', body});
      res = await r.json();
      if (!r.ok) throw new Error(res.detail || r.statusText);
    } catch (err) {
      go.disabled = false;
      sum.textContent = `Not queued: ${err.message}`;
      return;
    }
    p.forEach(b => {
      const state = b.closest('.offer').querySelector('.state');
      if (state && res.queued) { state.textContent = 'sent to the queue'; state.classList.remove('st-error'); }
      b.remove();
    });
    update();
    sum.textContent = `${res.queued} queued for ${res.name}${res.new ? ' (new in the library)' : ''}. `;
    const a = Object.assign(document.createElement('a'), {href: '/jobs', textContent: 'See Jobs'});
    sum.append(a);
    if (res.skipped.length) {
      const d = document.createElement('details'), s = document.createElement('summary'), ul = document.createElement('ul');
      s.textContent = `${res.skipped.length} skipped`;
      res.skipped.forEach(t => ul.append(Object.assign(document.createElement('li'), {textContent: t})));
      d.append(s, ul);
      sum.append(d);
    }
  });
  update();
});
})();
