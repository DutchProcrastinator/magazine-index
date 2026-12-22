// Live download/OCR/summary status: a short line in the header's Jobs link and, on /jobs, a panel with the details.
(() => {
  const link = document.getElementById("jobs-link");
  if (!link) return;
  const panel = document.getElementById("jobs-live");
  const NAMES = { ocr: "OCR", summary: "summaries", download: "downloads" };
  const SHORT = { ocr: "OCR", summary: "sum", download: "DL" };
  const mb = n => n >= 2 ** 30 ? `${(n / 2 ** 30).toFixed(1)} GB` : `${Math.round(n / 2 ** 20)} MB`;
  const eta = m => m == null ? "" : m < 60 ? `about ${m} min left` : `about ${Math.floor(m / 60)} h ${m % 60} min left`;
  const el = (tag, text, cls) => Object.assign(document.createElement(tag), { textContent: text, className: cls || "" });

  function show(data) {
    const short = [];
    for (const [kind, k] of Object.entries(data)) {
      const left = k.running.length + k.queued;
      if (left) short.push(`${SHORT[kind]} ${left}${k.running.length ? "" : " (waiting)"}`);
    }
    link.querySelector(".jobs-short").textContent = short.join(" · ");
    link.classList.toggle("busy", Object.values(data).some(k => k.running.length));
    if (!panel) return;
    panel.replaceChildren(...Object.entries(data).map(([kind, k]) => {
      const box = el("div", "", "live");
      const parts = [`${k.running.length} running`, `${k.queued} queued`, `${k.done_today} done in 24 h`];
      if (k.failed_today) parts.push(`${k.failed_today} failed in 24 h`);
      if (k.held) parts.push(`${k.held} on hold`);
      if (k.eta_minutes != null) parts.push(eta(k.eta_minutes));
      if (k.note) parts.push(k.note);
      box.append(el("strong", NAMES[kind]), " ", el("span", parts.join(" · "), "muted"));
      for (const r of k.running) {
        const row = el("div", "", "live-row");
        const a = el("a", r.name);
        a.href = r.url || `/item/${r.item_id}`;
        row.append(a);
        if (kind === "ocr" && r.page_count) {
          const bar = el("progress", "");
          bar.max = r.page_count;
          bar.value = r.pages_done || 0;
          row.append(bar, el("span", `${r.pages_done || 0}/${r.page_count} pages`, "muted small"));
        } else if (kind === "download" && r.size) {
          const bar = el("progress", "");
          bar.max = r.size;
          bar.value = r.bytes_done;
          row.append(bar, el("span", `${mb(r.bytes_done)} of ${mb(r.size)}`, "muted small"));
        } else {
          row.append(el("span", `${r.seconds} s`, "muted small"));
        }
        box.append(row);
      }
      return box;
    }));
  }

  async function poll() {
    if (!document.hidden) {
      try {
        const r = await fetch("/api/jobs/status");
        if (r.ok) show(await r.json());
      } catch { /* app restarting: try again next time */ }
    }
    setTimeout(poll, panel ? 3000 : 10000);
  }
  document.addEventListener("visibilitychange", async () => {
    if (!document.hidden) show(await (await fetch("/api/jobs/status")).json());
  });
  poll();
})();
