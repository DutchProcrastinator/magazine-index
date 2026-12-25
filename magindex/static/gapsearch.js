// "Search for missing issues" on /gaps and /available: starts the search, shows its progress, updates the counts and
// offers to download what it found.
(() => {
// t: {count, size, unknown}, see download.totals()
function confirmDownload(t) {
  const known = t.count - t.unknown;
  const size = known ? `at most ${(t.size / 2 ** 30).toFixed(1)} GB${t.unknown ? `, plus ${t.unknown} of unknown size` : ''}` : 'sizes unknown';
  return confirm(`Download ${t.count} issue${t.count === 1 ? '' : 's'} (${size})?`);
}
document.querySelectorAll('form[data-download]').forEach(f =>
  f.addEventListener('submit', e => { if (!confirmDownload(JSON.parse(f.dataset.download))) e.preventDefault(); }));

const form = document.getElementById('gapsearch'), box = document.getElementById('gapstatus');
if (!form || !box) return;
const own = +form.dataset.series || null;   // on /available: only this magazine
const el = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const issues = n => `${n} new issue${n === 1 ? '' : 's'}`;
let following = false, timer = null;

function downloadButton(t) {
  if (!t || !t.count) return '';
  const field = (name, value) => el('input', {type: 'hidden', name, value});
  const f = el('form', {method: 'post', action: '/gaps/download', className: 'inline'}, field('what', 'new'),
               el('button', {textContent: t.count === 1 ? 'Download it' : `Download all ${t.count}`}));
  if (own) f.append(field('series', own));
  f.addEventListener('submit', e => { if (!confirmDownload(t)) e.preventDefault(); });
  return f;
}

function show(s) {
  const mine = own && s.waiting.includes(own);
  if (own ? !mine && !following : !s.running && !s.total) return;
  box.hidden = false;
  const found = s.new.reduce((n, m) => n + m.count, 0);
  const row = el('div', {className: 'live-row'});
  if (s.running) {
    row.append(el('strong', {textContent: 'Searching'}), el('progress', {max: s.total, value: s.done}),
               el('span', {className: 'muted small', textContent: `${s.done} of ${s.total}${s.current ? ` · ${s.current.name}` : ''}`}));
    if (!own) row.append(el('button', {className: 'mini', type: 'button', textContent: 'Stop', onclick: () => post('/gaps/search/stop')}));
  } else {
    row.append(el('strong', {textContent: s.stopped ? 'Search stopped' : 'Search done'}),
               el('span', {className: 'muted small', textContent: `${s.done} magazine${s.done === 1 ? '' : 's'} looked up`}),
               own ? '' : downloadButton(s.found));
  }
  box.replaceChildren(row);
  if (!own) {
    const list = el('p', {}, found ? `${issues(found)}: ` : s.running ? 'Nothing new so far.' : 'Nothing new found.');
    s.new.forEach((m, i) => list.append(i ? ', ' : '', el('a', {href: `/available/${m.id}`, textContent: m.name}), ` (${m.count})`));
    box.append(list);
    for (const [id, n] of Object.entries(s.counts)) {
      const a = document.querySelector(`[data-available="${id}"]`);
      if (a) {
        a.textContent = n || '';
        if (n) a.closest('tr').dataset.gaps = 1;
      }
    }
  }
  if (s.errors.length) {
    box.append(el('details', {}, el('summary', {className: 'warn', textContent: `${s.errors.length} look-up${s.errors.length === 1 ? '' : 's'} failed; what was found before is kept`}),
                  ...s.errors.map(t => el('div', {className: 'small', textContent: t}))));
  }
  if (own && following && !mine) {   // this magazine is done
    following = false;
    const n = s.new.find(m => m.id === own)?.count || 0;
    const p = el('p', {}, n ? `${issues(n)} found. ` : 'Nothing new found. ');
    if (n) p.append(el('a', {href: location.href, textContent: 'Show', className: 'btn'}), ' ', downloadButton(s.found));
    box.replaceChildren(p, ...[...box.children].slice(1));
  } else if (mine) {
    following = true;
  }
}

async function poll() {
  clearTimeout(timer);
  let again = true;
  if (!document.hidden) {
    try {
      const r = await fetch('/api/gaps/search' + (own ? `?series=${own}` : ''));
      if (r.ok) { const s = await r.json(); show(s); again = own ? following : s.running; }
    } catch { /* app restarting: try again next time */ }
  }
  if (again) timer = setTimeout(poll, 1500);
}

async function post(url, body) {
  try {
    const r = await fetch(url, {method: 'POST', body});
    if (!r.ok) throw new Error(r.statusText);
    if (own) following = true;
    poll();
  } catch (err) {
    box.hidden = false;
    box.textContent = `The search didn’t start: ${err.message}`;
  }
}

form.addEventListener('submit', e => {
  e.preventDefault();
  post(form.action, new URLSearchParams(new FormData(form, e.submitter)));
});
poll();
})();
