// Page reader: single/double page, fit height/width, keyboard + click navigation,
// zoom (buttons, +/-/0, wheel/ctrl+wheel, pinch) with drag-to-pan, preloading,
// browsing into the previous/next issue at either end, progress saved through progress.js.
(() => {
  const stage = document.getElementById('stage');
  const id = stage.dataset.id, total = +stage.dataset.total;
  const prevId = stage.dataset.prev, nextId = stage.dataset.next;
  const slider = document.getElementById('slider'), pos = document.getElementById('pos');
  const hud = document.getElementById('hud'), edge = document.getElementById('edge');
  const zlabel = document.getElementById('zreset');
  let double = localStorage.getItem('reader:double') === '1' && innerWidth > innerHeight;
  let fit = localStorage.getItem('reader:fit') || 'height';
  let page = 0, zoom = 1, edgeDir = null;
  const url = n => `/page/${id}/${n}`;
  const ZMIN = 1, ZMAX = 6;

  // In double mode the cover is alone, then pairs (1-2, 3-4, ...).
  const spreadStart = n => (!double || n === 0) ? n : (n % 2 ? n : n - 1);
  const spread = n => {
    const s = spreadStart(n);
    return (double && s > 0 && s + 1 < total) ? [s, s + 1] : [s];
  };

  // --- zoom: 1 = the current fit; above that images get an explicit width.
  function baseWidth(img) {
    const two = stage.classList.contains('two');
    const vw = innerWidth, vh = innerHeight, nw = img.naturalWidth, nh = img.naturalHeight;
    if (fit === 'width') return two ? Math.min(vw / 2, 900) : Math.min(vw, 1400);
    return nw * Math.min(1, vh / nh, (two ? vw / 2 : vw) / nw);
  }
  function sizeImg(img) {
    if (zoom > 1 && img.naturalWidth) img.style.width = `${baseWidth(img) * zoom}px`;
    else img.style.width = '';
  }
  function applyZoom() {
    stage.classList.toggle('zoomed', zoom > 1);
    stage.querySelectorAll('img').forEach(sizeImg);
    zlabel.textContent = `${Math.round(zoom * 100)}%`;
  }
  function zoomTo(z, cx = innerWidth / 2, cy = innerHeight / 2) {
    z = Math.max(ZMIN, Math.min(ZMAX, z));
    if (Math.abs(z - zoom) < 0.001) return;
    hideEdge();
    const rx = (stage.scrollLeft + cx) / stage.scrollWidth, ry = (stage.scrollTop + cy) / stage.scrollHeight;
    zoom = z < 1.02 ? 1 : z;
    applyZoom();
    stage.scrollLeft = rx * stage.scrollWidth - cx;
    stage.scrollTop = ry * stage.scrollHeight - cy;
  }
  addEventListener('resize', applyZoom);

  // --- edge of the issue: a second press goes to the neighbouring issue.
  function showEdge(dir) {
    const target = dir === 'next' ? nextId : prevId;
    if (!target) return;
    const href = dir === 'next' ? `/read/${target}` : `/read/${target}#p=end`;
    if (edgeDir === dir) { location.href = href; return; }
    edgeDir = dir;
    const title = (window.NEIGHBOURS || {})[dir] || 'issue';
    edge.replaceChildren(
      document.createTextNode(dir === 'next' ? 'End of issue. Press → again for the next issue:' : 'Start of issue. Press ← again for the previous issue:'),
      document.createElement('br'));
    const a = document.createElement('a');
    a.href = href;
    a.textContent = title;
    edge.append(a);
    edge.hidden = false;
  }
  function hideEdge() { edgeDir = null; edge.hidden = true; }

  function show(n) {
    hideEdge();
    page = Math.max(0, Math.min(total - 1, n));
    const pages = spread(page);
    page = pages[0];
    stage.className = `fit-${fit} ${pages.length > 1 ? 'two' : 'one'}`;
    stage.replaceChildren(...pages.map(p => {
      const img = new Image();
      img.onload = () => sizeImg(img);
      img.src = url(p);
      img.alt = `page ${p + 1}`;
      return img;
    }));
    applyZoom();
    stage.scrollTo(0, 0);
    const last = pages[pages.length - 1];
    pos.textContent = `${pages.map(p => p + 1).join('–')} / ${total}`;
    slider.value = page + 1;
    history.replaceState(null, '', `#p=${page + 1}`);
    saveProgress(id, last, total);
    prefetch(last);
  }

  // Prefetch: the next PREFETCH pages one at a time (each waits for the previous, so the visible
  // page never queues behind them), plus the page before. The server warms the issue as well.
  const PREFETCH = 12;
  const fetched = new Set();
  let prefetchGen = 0;
  function prefetch(from) {
    const gen = ++prefetchGen;
    const todo = [];
    for (let k = 1; k <= PREFETCH && from + k < total; k++) todo.push(from + k);
    if (page > 0) todo.push(page - 1);
    const step = () => {
      if (gen !== prefetchGen) return;
      const n = todo.shift();
      if (n === undefined) return;
      if (fetched.has(n)) return step();
      fetched.add(n);
      const img = new Image();
      img.onload = img.onerror = step;
      img.src = url(n);
    };
    // let the visible page(s) load first
    const vis = [...stage.querySelectorAll('img')];
    Promise.all(vis.map(i => i.complete ? 0 : new Promise(r => { i.addEventListener('load', r); i.addEventListener('error', r); })))
      .then(step);
  }
  const next = () => {
    const p = spread(page);
    if (p[p.length - 1] + 1 < total) show(p[p.length - 1] + 1); else showEdge('next');
  };
  const prev = () => { if (page > 0) show(spreadStart(page - 1)); else showEdge('prev'); };

  const canScroll = dir => dir > 0
    ? stage.scrollLeft + stage.clientWidth < stage.scrollWidth - 4
    : stage.scrollLeft > 4;
  const atBottom = () => stage.scrollTop + stage.clientHeight >= stage.scrollHeight - 4;
  const atTop = () => stage.scrollTop <= 4;

  document.addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' && e.target.type !== 'range') return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    // When zoomed, left/right pan first and turn the page at the edge.
    if (zoom > 1 && (k === 'ArrowRight' || k === 'ArrowLeft') && canScroll(k === 'ArrowRight' ? 1 : -1)) {
      e.preventDefault();
      stage.scrollBy({left: (k === 'ArrowRight' ? 1 : -1) * stage.clientWidth * 0.8, behavior: 'smooth'});
    }
    else if (k === 'ArrowRight' || k === 'PageDown' || (k === ' ' && !e.shiftKey && atBottom())) { e.preventDefault(); next(); }
    else if (k === 'ArrowLeft' || k === 'PageUp' || (k === ' ' && e.shiftKey && atTop())) { e.preventDefault(); prev(); }
    else if (k === 'Home') show(0);
    else if (k === 'End') show(total - 1);
    else if (k === '+' || k === '=') { e.preventDefault(); zoomTo(zoom * 1.25); }
    else if (k === '-' || k === '_') { e.preventDefault(); zoomTo(zoom / 1.25); }
    else if (k === '0') zoomTo(1);
    else if (k === 'd' || k === 'D') toggleMode();
    else if (k === 'f' || k === 'F') toggleFit();
    else if (k === 'Escape') { if (edgeDir) hideEdge(); else leaveReader(`/item/${id}`); }
  });

  // The wheel zooms around the pointer in fit-height mode; in fit-width mode it scrolls the page
  // and ctrl+wheel zooms (trackpad pinch arrives as ctrl+wheel too).
  stage.addEventListener('wheel', e => {
    if (!e.ctrlKey && (fit === 'width' || e.shiftKey)) return;
    e.preventDefault();
    const dy = e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? innerHeight : 1);
    zoomTo(zoom * Math.exp(-dy * 0.0025), e.clientX, e.clientY);
  }, {passive: false});

  // Drag to pan when zoomed; a drag is not a click.
  let drag = null, dragged = false;
  stage.addEventListener('mousedown', e => {
    if (zoom <= 1 || e.button !== 0) return;
    e.preventDefault();
    drag = {x: e.clientX, y: e.clientY, l: stage.scrollLeft, t: stage.scrollTop};
    dragged = false;
    stage.classList.add('drag');
  });
  addEventListener('mousemove', e => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 5) dragged = true;
    stage.scrollLeft = drag.l - dx;
    stage.scrollTop = drag.t - dy;
  });
  addEventListener('mouseup', () => { drag = null; stage.classList.remove('drag'); });

  stage.addEventListener('click', e => {
    if (dragged) { dragged = false; return; }
    const x = e.clientX / innerWidth;
    if (x < 0.3) prev(); else if (x > 0.7) next(); else hud.classList.toggle('hidden');
  });

  // Touch: swipe turns pages at fit zoom; two fingers pinch-zoom; one finger pans natively when zoomed.
  let touchX = null, pinch = null;
  const dist = t => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  stage.addEventListener('touchstart', e => {
    if (e.touches.length === 2) {
      pinch = {d: dist(e.touches), z: zoom};
      touchX = null;
    } else if (e.touches.length === 1 && !pinch) touchX = e.touches[0].clientX;
  }, {passive: true});
  stage.addEventListener('touchmove', e => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault();
    const t = e.touches;
    zoomTo(pinch.z * dist(t) / pinch.d, (t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2);
  }, {passive: false});
  stage.addEventListener('touchend', e => {
    if (pinch) { if (e.touches.length === 0) pinch = null; return; }
    if (touchX === null || fit === 'width' || zoom > 1) { touchX = null; return; }
    const dx = e.changedTouches[0].clientX - touchX;
    if (Math.abs(dx) > 60) dx < 0 ? next() : prev();
    touchX = null;
  });
  slider.addEventListener('input', () => show(slider.value - 1));

  function toggleMode() { double = !double; localStorage.setItem('reader:double', double ? '1' : '0'); show(page); }
  function toggleFit() { fit = fit === 'height' ? 'width' : 'height'; localStorage.setItem('reader:fit', fit); show(page); }
  document.getElementById('mode').onclick = toggleMode;
  document.getElementById('fit').onclick = toggleFit;
  document.getElementById('zin').onclick = () => zoomTo(zoom * 1.25);
  document.getElementById('zout').onclick = () => zoomTo(zoom / 1.25);
  zlabel.onclick = () => zoomTo(1);
  hud.querySelector('a').onclick = e => { if (!e.ctrlKey && !e.metaKey) { e.preventDefault(); leaveReader(e.currentTarget.href); } };
  // Buttons keep focus after a click; drop it so Space/arrows go to the reader.
  hud.addEventListener('click', e => { if (e.target.matches('button')) e.target.blur(); });

  const m = location.hash.match(/p=(\d+|end)/);
  show(m ? (m[1] === 'end' ? total - 1 : +m[1] - 1) : +stage.dataset.page);
  fetch(`/api/warm/${id}?start=${page}`, {method: 'POST'}).catch(() => {});
})();
