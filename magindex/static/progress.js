// Reading progress: saveProgress() for the readers. Reports go to the server (/api/progress) and wait in
// localStorage ("progress:<id>") until it has them, so nothing is lost offline. Entries from before the
// server kept progress are handed in the same way.
(() => {
  const KEY = 'progress:';
  const read = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };
  const waiting = () => Object.keys(localStorage).filter(k => k.startsWith(KEY)).map(k => [k, read(k)]);

  async function flush() {
    const rows = waiting().filter(([, p]) => p && p.total);
    if (!rows.length) return;
    const body = JSON.stringify(rows.map(([k, p]) => ({id: +k.slice(KEY.length), ...p})));
    const r = await fetch('/api/progress', {method: 'POST', body, keepalive: body.length < 60000}).catch(() => null);
    if (!r || !r.ok) return;
    for (const [k, p] of rows) {   // unless a newer page was turned meanwhile
      const now = read(k);
      if (now && now.t === p.t && now.page === p.page) localStorage.removeItem(k);
    }
  }

  // Go to a page that shows the progress, once the server has it (or after half a second).
  window.leaveReader = href => Promise.race([flush(), new Promise(r => setTimeout(r, 500))]).then(() => { location.href = href; });

  let timer = null;
  window.saveProgress = (id, page, total, pos = 0) => {
    localStorage.setItem(KEY + id, JSON.stringify({page, total, pos, t: Date.now()}));
    clearTimeout(timer);
    timer = setTimeout(flush, 800);
  };
  // Leaving the page or switching apps: send what is left right away.
  addEventListener('pagehide', flush);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') flush(); });
  flush();
})();
