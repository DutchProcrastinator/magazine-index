// EPUB reader: one chapter at a time in a frame, scrolling. The book's own scripts are blocked by the
// server (Content-Security-Policy); this script styles the frame, handles keys and links in it and
// saves the chapter and scroll position.
(() => {
  const frame = document.getElementById('book'), id = frame.dataset.id;
  const {chapters, toc} = window.BOOK, total = chapters.length;
  const pick = document.getElementById('toc'), label = document.getElementById('pos');
  const THEMES = {dark: ['#16181c', '#d8d8d8', '#e0a526'], sepia: ['#f4ecd8', '#40342a', '#8a4b12'], light: ['#ffffff', '#1a1a1a', '#0b57d0']};
  let theme = localStorage.getItem('epub:theme') || 'dark';
  let size = +localStorage.getItem('epub:size') || 19;
  let chapter = 0, ready = false;
  const url = n => `/epub/${id}/` + chapters[n].split('/').map(encodeURIComponent).join('/');
  const doc = () => frame.contentDocument;
  const box = () => doc().scrollingElement || doc().documentElement;
  const room = () => box().scrollHeight - frame.clientHeight;

  // Chapters without an entry in the table of contents are still reachable: they are listed by number.
  const listed = new Set(toc.map(t => t.chapter));
  const entries = toc.map(t => ({...t, text: '\u00a0\u00a0'.repeat(t.level) + t.label}));
  for (let n = 0; n < total; n++) if (!listed.has(n)) entries.push({chapter: n, frag: '', text: toc.length ? `(${n + 1})` : `Chapter ${n + 1}`});
  entries.sort((a, b) => a.chapter - b.chapter);
  entries.forEach((e, i) => pick.add(new Option(e.text, i)));
  pick.onchange = () => { const e = entries[pick.value]; show(e.chapter, {frag: e.frag}); };

  function style() {
    const [bg, fg, link] = THEMES[theme], d = doc();
    document.body.style.background = bg;
    let s = d.getElementById('reader-style');
    if (!s) {
      s = d.createElementNS('http://www.w3.org/1999/xhtml', 'style');
      s.id = 'reader-style';
      (d.head || d.documentElement).append(s);
    }
    s.textContent = `
      html { background:${bg} !important; font-size:${size}px !important; }
      body { background:none !important; color:${fg} !important; max-width:38em; margin:0 auto !important; padding:2.5rem 1.2rem 6rem !important;
             font-size:1rem !important; line-height:1.6 !important; overflow-wrap:break-word; }
      body :not(a):not(a *) { color:inherit !important; background-color:transparent !important; }
      a, a * { color:${link} !important; }
      p, li, blockquote, dd { line-height:inherit !important; font-size:inherit !important; }
      img, svg, video { max-width:100% !important; max-height:95vh; height:auto; }
      pre, table { max-width:100%; overflow-x:auto; white-space:pre-wrap; }`;
  }

  function where() { return room() > 4 ? Math.min(1, box().scrollTop / room()) : 1; }
  function report() {
    if (!ready) return;
    const pos = where();
    label.textContent = `${Math.round(100 * (chapter + pos) / total)}%`;
    saveProgress(id, chapter, total, pos);
  }

  function show(n, {frag = '', pos = 0} = {}) {
    if (n < 0 || n >= total) return;
    ready = false;
    chapter = n;
    const target = url(n);
    frame.onload = () => {
      const d = doc();
      if (!d || !d.documentElement) return;
      style();
      d.addEventListener('keydown', keys);
      d.addEventListener('click', click);
      frame.contentWindow.addEventListener('scroll', report, {passive: true});
      const to = frag && (d.getElementById(frag) || d.getElementsByName(frag)[0]);
      const place = () => { if (to) to.scrollIntoView(); else box().scrollTop = pos * room(); };
      place();
      // Pictures and fonts move the text while they load: put the page right once more after that.
      const settle = d.fonts ? d.fonts.ready : Promise.resolve();
      settle.then(() => { if (chapter === n) { place(); ready = true; report(); } });
      frame.contentWindow.focus();
      let e = entries.findIndex(x => x.chapter === n && (x.frag || '') === frag);
      if (e < 0) e = entries.findIndex(x => x.chapter === n);
      pick.value = e;
      history.replaceState(null, '', `#p=${n + 1}`);
    };
    frame.contentWindow.location.replace(target);
  }

  function click(e) {
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a) {
      if (!String(doc().getSelection())) document.getElementById('hud').classList.toggle('hidden');
      return;
    }
    e.preventDefault();
    const to = new URL(a.getAttribute('href'), doc().baseURI);
    if (to.origin !== location.origin) { window.open(to.href, '_blank', 'noopener'); return; }
    const n = chapters.findIndex((_, i) => url(i) === to.pathname || decodeURIComponent(url(i)) === decodeURIComponent(to.pathname));
    if (n >= 0) show(n, {frag: decodeURIComponent(to.hash.slice(1))});
  }

  function step(dir) {   // a screen on; past the end of the chapter the next one
    if (!ready) return;   // still loading: a second press would skip a chapter
    const b = box(), at = b.scrollTop;
    if (dir > 0 && at >= room() - 4) show(chapter + 1);
    else if (dir < 0 && at <= 4) show(chapter - 1, {pos: 1});
    else b.scrollTo({top: at + dir * frame.clientHeight * 0.9});
  }
  function resize(by) {
    const pos = where();
    size = Math.max(12, Math.min(36, size + by));
    localStorage.setItem('epub:size', size);
    style();
    box().scrollTop = pos * room();
  }
  function nextTheme() {
    const names = Object.keys(THEMES);
    theme = names[(names.indexOf(theme) + 1) % names.length];
    localStorage.setItem('epub:theme', theme);
    style();
  }

  const KEYS = {ArrowRight: () => step(1), PageDown: () => step(1), ArrowLeft: () => step(-1), PageUp: () => step(-1),
    n: () => show(chapter + 1), p: () => show(chapter - 1), t: nextTheme, '+': () => resize(1), '=': () => resize(1), '-': () => resize(-1),
    Escape: () => leaveReader(`/item/${id}`)};
  function keys(e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.tagName === 'SELECT') return;
    const f = e.key === ' ' ? () => step(e.shiftKey ? -1 : 1) : KEYS[e.key] || KEYS[e.key.toLowerCase()];
    if (f) { e.preventDefault(); f(); }
  }
  document.addEventListener('keydown', keys);
  const on = (el, f) => { document.getElementById(el).onclick = e => { f(); e.currentTarget.blur(); }; };
  on('prev', () => show(chapter - 1));
  on('next', () => show(chapter + 1));
  on('smaller', () => resize(-1));
  on('larger', () => resize(1));
  on('theme', nextTheme);
  document.querySelector('#hud a').onclick = e => { if (!e.ctrlKey && !e.metaKey) { e.preventDefault(); leaveReader(e.currentTarget.href); } };

  const m = location.hash.match(/p=(\d+)/);   // from a search hit; else where you left off
  const at = Math.min(total - 1, m ? m[1] - 1 : +frame.dataset.page);
  show(at, {pos: at === +frame.dataset.page ? +frame.dataset.pos : 0});
})();
