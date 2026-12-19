// Page reader: single/double page, fit height/width, keyboard + click navigation,
// preloading, progress kept in localStorage ("progress:<id>").
(() => {
  const stage = document.getElementById('stage');
  const id = stage.dataset.id, total = +stage.dataset.total;
  const slider = document.getElementById('slider'), pos = document.getElementById('pos');
  const hud = document.getElementById('hud');
  let double = localStorage.getItem('reader:double') === '1' && innerWidth > innerHeight;
  let fit = localStorage.getItem('reader:fit') || 'height';
  let page = 0;
  const url = n => `/page/${id}/${n}`;

  // In double mode the cover is alone, then pairs (1-2, 3-4, ...).
  const spreadStart = n => (!double || n === 0) ? n : (n % 2 ? n : n - 1);
  const spread = n => {
    const s = spreadStart(n);
    return (double && s > 0 && s + 1 < total) ? [s, s + 1] : [s];
  };

  function show(n) {
    page = Math.max(0, Math.min(total - 1, n));
    const pages = spread(page);
    page = pages[0];
    stage.className = `fit-${fit} ${pages.length > 1 ? 'two' : 'one'}`;
    stage.replaceChildren(...pages.map(p => {
      const img = new Image();
      img.src = url(p);
      img.alt = `page ${p + 1}`;
      return img;
    }));
    stage.scrollTo(0, 0);
    const last = pages[pages.length - 1];
    pos.textContent = `${pages.map(p => p + 1).join('–')} / ${total}`;
    slider.value = page + 1;
    history.replaceState(null, '', `#p=${page + 1}`);
    localStorage.setItem(`progress:${id}`, JSON.stringify({page: last, total, t: Date.now()}));
    for (let k = 1; k <= 3; k++) if (last + k < total) new Image().src = url(last + k);
  }
  const next = () => { const p = spread(page); if (p[p.length - 1] + 1 < total) show(p[p.length - 1] + 1); };
  const prev = () => { if (page > 0) show(spreadStart(page - 1)); };

  document.addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' && e.target.type !== 'range') return;
    const k = e.key;
    if (k === 'ArrowRight' || k === 'PageDown' || (k === ' ' && !e.shiftKey && atBottom())) { e.preventDefault(); next(); }
    else if (k === 'ArrowLeft' || k === 'PageUp' || (k === ' ' && e.shiftKey && atTop())) { e.preventDefault(); prev(); }
    else if (k === 'Home') show(0);
    else if (k === 'End') show(total - 1);
    else if (k === 'd' || k === 'D') toggleMode();
    else if (k === 'f' || k === 'F') toggleFit();
    else if (k === 'Escape') location.href = `/item/${id}`;
  });
  const atBottom = () => stage.scrollTop + stage.clientHeight >= stage.scrollHeight - 4;
  const atTop = () => stage.scrollTop <= 4;

  stage.addEventListener('click', e => {
    const x = e.clientX / innerWidth;
    if (x < 0.3) prev(); else if (x > 0.7) next(); else hud.classList.toggle('hidden');
  });
  let touchX = null;
  stage.addEventListener('touchstart', e => { touchX = e.touches[0].clientX; }, {passive: true});
  stage.addEventListener('touchend', e => {
    if (touchX === null || fit === 'width') return;
    const dx = e.changedTouches[0].clientX - touchX;
    if (Math.abs(dx) > 60) dx < 0 ? next() : prev();
    touchX = null;
  });
  slider.addEventListener('input', () => show(slider.value - 1));

  function toggleMode() { double = !double; localStorage.setItem('reader:double', double ? '1' : '0'); show(page); }
  function toggleFit() { fit = fit === 'height' ? 'width' : 'height'; localStorage.setItem('reader:fit', fit); show(page); }
  document.getElementById('mode').onclick = toggleMode;
  document.getElementById('fit').onclick = toggleFit;

  const m = location.hash.match(/p=(\d+)/);
  show(m ? +m[1] - 1 : 0);
})();
