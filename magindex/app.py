"""FastAPI web app: browse libraries, series, issues; read pages."""
import os
import threading
import time
from pathlib import Path

import anyio
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, pages, scan

HERE = Path(__file__).parent
MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ITEM_ORDER = ("year IS NULL, year, month IS NULL, month, volume, CAST(issue AS INTEGER), issue, title")

app = FastAPI(title="magazine-index")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals["month_name"] = lambda m: MONTH_NAMES[m] if m else ""

db.init()
_local = threading.local()


def con():
    c = getattr(_local, "con", None)
    if c is None:
        c = _local.con = db.connect()
    return c


def libraries():
    return con().execute("SELECT * FROM library ORDER BY id").fetchall()


def item_or_404(item_id: int):
    row = con().execute(
        "SELECT item.*, library.root AS root FROM item JOIN library ON library.id=item.library_id"
        " WHERE item.id=?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such item")
    return row


def item_path(item) -> str:
    path = os.path.join(item["root"], *item["relpath"].split("/"))
    if not os.path.isfile(path):
        raise HTTPException(410, f"file not found under library root: {item['relpath']}")
    return path


def page_ready(item):
    path = item_path(item)
    try:
        return pages.ensure_pages(con(), item, path), path
    except pages.PageError as e:
        raise HTTPException(500, str(e))


def render(request, name, **ctx):
    ctx.setdefault("libraries", libraries())
    return templates.TemplateResponse(request, name, ctx)


# ---------- HTML ----------

@app.get("/")
def index(request: Request, lib: int | None = None):
    libs = libraries()
    if not libs:
        return RedirectResponse("/settings")
    lib_row = next((l for l in libs if l["id"] == lib), libs[0])
    series = con().execute(f"""
        SELECT s.id, s.name, s.language, COUNT(i.id) AS n, MIN(i.year) AS y0, MAX(i.year) AS y1,
               (SELECT id FROM item WHERE series_id=s.id AND missing=0 ORDER BY {ITEM_ORDER} LIMIT 1) AS cover
        FROM series s JOIN item i ON i.series_id=s.id AND i.missing=0
        WHERE s.library_id=? GROUP BY s.id ORDER BY s.language, s.name COLLATE NOCASE""",
                           (lib_row["id"],)).fetchall()
    groups = {}
    for s in series:
        groups.setdefault(s["language"] or "", []).append(s)
    return render(request, "index.html", lib=lib_row, groups=groups, total=sum(s["n"] for s in series))


@app.get("/series/{series_id}")
def series_page(request: Request, series_id: int):
    s = con().execute("SELECT series.*, library.name AS lib_name FROM series JOIN library"
                      " ON library.id=series.library_id WHERE series.id=?", (series_id,)).fetchone()
    if not s:
        raise HTTPException(404)
    items = con().execute(f"SELECT * FROM item WHERE series_id=? AND missing=0 ORDER BY {ITEM_ORDER}",
                          (series_id,)).fetchall()
    years = {}
    for it in items:
        years.setdefault(it["year"], []).append(it)
    return render(request, "series.html", series=s, years=years, count=len(items))


@app.get("/item/{item_id}")
def item_page(request: Request, item_id: int):
    item = item_or_404(item_id)
    s = con().execute("SELECT * FROM series WHERE id=?", (item["series_id"],)).fetchone()
    sib = [r["id"] for r in con().execute(
        f"SELECT id FROM item WHERE series_id=? AND missing=0 ORDER BY {ITEM_ORDER}", (item["series_id"],))]
    i = sib.index(item_id) if item_id in sib else -1
    prev_id = sib[i - 1] if i > 0 else None
    next_id = sib[i + 1] if 0 <= i < len(sib) - 1 else None
    return render(request, "item.html", item=item, series=s, prev_id=prev_id, next_id=next_id)


@app.get("/read/{item_id}")
def reader(request: Request, item_id: int):
    item = item_or_404(item_id)
    item, _ = page_ready(item)
    sib = [r["id"] for r in con().execute(
        f"SELECT id FROM item WHERE series_id=? AND missing=0 ORDER BY {ITEM_ORDER}", (item["series_id"],))]
    i = sib.index(item_id) if item_id in sib else -1
    next_id = sib[i + 1] if 0 <= i < len(sib) - 1 else None
    return render(request, "reader.html", item=item, next_id=next_id)


@app.get("/search")
def search(request: Request, q: str = ""):
    rows = []
    if q.strip():
        like = "%" + "%".join(q.split()) + "%"
        rows = con().execute(
            f"SELECT item.*, series.name AS series_name FROM item JOIN series ON series.id=item.series_id"
            f" WHERE item.missing=0 AND (item.title LIKE ? OR series.name LIKE ?)"
            f" ORDER BY series.name COLLATE NOCASE, {ITEM_ORDER} LIMIT 500", (like, like)).fetchall()
    return render(request, "search.html", q=q, rows=rows)


# ---------- images ----------

IMMUTABLE = {"Cache-Control": "public, max-age=604800"}


# Covers run on their own small thread limit so a grid full of uncached covers
# can't take every worker thread away from the reader's page requests.
_cover_limit = anyio.CapacityLimiter(3)
_page_limit = anyio.CapacityLimiter(16)


def _cover_file(item_id):
    item = item_or_404(item_id)
    thumb = pages.thumb_path(item_id)
    if thumb.exists():
        return thumb
    try:
        return pages.get_thumb(con(), item, item_path(item))
    except (pages.PageError, HTTPException):
        return None


@app.get("/cover/{item_id}")
async def cover(item_id: int):
    thumb = pages.thumb_path(item_id)
    if not thumb.exists():
        thumb = await anyio.to_thread.run_sync(_cover_file, item_id, limiter=_cover_limit)
    if thumb is None:
        return FileResponse(HERE / "static" / "nocover.svg", headers={"Cache-Control": "no-cache"})
    return FileResponse(thumb, media_type="image/webp", headers=IMMUTABLE)


def _page_data(item_id, n):
    item, path = page_ready(item_or_404(item_id))
    try:
        return pages.get_page(item, path, n)
    except pages.PageError as e:
        raise HTTPException(404, str(e))


@app.get("/page/{item_id}/{n}")
async def page(item_id: int, n: int):
    data, mime = await anyio.to_thread.run_sync(_page_data, item_id, n, limiter=_page_limit)
    if isinstance(data, Path):
        return FileResponse(data, media_type=mime, headers=IMMUTABLE)
    return Response(data, media_type=mime, headers=IMMUTABLE)


# ---------- settings & scanning ----------

_scan = {"running": False, "progress": None, "result": None, "started": None, "finished": None}


def _run_scan(names):
    try:
        _scan["result"] = scan.scan_all(names, progress=lambda s: _scan.update(progress=dict(s)))
    except Exception as e:  # report instead of dying silently in the thread
        _scan["result"] = {"error": repr(e)}
    finally:
        _scan.update(running=False, finished=time.strftime("%Y-%m-%d %H:%M:%S"))


@app.get("/settings")
def settings(request: Request):
    last = con().execute("SELECT scan_log.*, library.name FROM scan_log LEFT JOIN library"
                         " ON library.id=scan_log.library_id ORDER BY scan_log.id DESC LIMIT 10").fetchall()
    return render(request, "settings.html", scan=_scan, last=last)


@app.post("/settings/library")
def save_library(id: str = Form(""), name: str = Form(...), root: str = Form(...), kind: str = Form("magazines")):
    name, root = name.strip(), root.strip().rstrip("/")
    if kind not in ("magazines", "books") or not name or not root:
        raise HTTPException(400, "bad input")
    if id:
        con().execute("UPDATE library SET name=?, root=?, kind=? WHERE id=?", (name, root, kind, int(id)))
    else:
        con().execute("INSERT INTO library (name, root, kind) VALUES (?,?,?)", (name, root, kind))
    con().commit()
    return RedirectResponse("/settings", status_code=303)


@app.post("/scan")
def start_scan(library: str = Form("")):
    if not _scan["running"]:
        _scan.update(running=True, progress=None, result=None, started=time.strftime("%Y-%m-%d %H:%M:%S"))
        threading.Thread(target=_run_scan, args=([library] if library else None,), daemon=True).start()
    return RedirectResponse("/settings", status_code=303)


@app.get("/api/scan")
def scan_status():
    return JSONResponse(_scan)
