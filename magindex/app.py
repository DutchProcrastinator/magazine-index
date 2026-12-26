"""FastAPI web app: browse libraries, series, issues; read pages."""
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import time
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, download, duplicates, epub, jobs, languages, meta, ocr, pages, reading, scan, schedule, slugs, sources, trash, wiki
from .parse import natural_key
from .sources import archive_org, browse, find as source_search, gapsearch

HERE = Path(__file__).parent
MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ITEM_ORDER = ("year IS NULL, year, month IS NULL, month, volume, CAST(issue AS INTEGER), issue, title")
# Newest first; undated items last. Regular issues are preferred for the series cover.
LATEST_ORDER = ("COALESCE(kind, 'regular') != 'regular', year IS NULL, year DESC, month IS NULL, month DESC,"
                " volume DESC, CAST(issue AS INTEGER) DESC, issue DESC, title DESC")
# Issue sort options on the series page: key -> (label, ORDER BY ascending, ORDER BY descending).
SORTS = {
    "date": ("Date", ITEM_ORDER, "year IS NULL, year DESC, month IS NULL, month DESC, volume DESC,"
             " CAST(issue AS INTEGER) DESC, issue DESC, title DESC"),
    "issue": ("Issue number", "issue IS NULL, volume, CAST(issue AS INTEGER), issue, " + ITEM_ORDER,
              "issue IS NULL, volume DESC, CAST(issue AS INTEGER) DESC, issue DESC, " + ITEM_ORDER),
    "size": ("File size", "size, " + ITEM_ORDER, "size DESC, " + ITEM_ORDER),
    "pages": ("Pages", "page_count IS NULL, page_count, " + ITEM_ORDER,
              "page_count IS NULL, page_count DESC, " + ITEM_ORDER),
    "added": ("Date added", "added_at, id", "added_at DESC, id DESC"),
    "title": ("Title", "title COLLATE NOCASE, " + ITEM_ORDER, "title COLLATE NOCASE DESC, " + ITEM_ORDER),
}

def _host(url: str) -> str | None:
    try:
        return urllib.parse.urlsplit(url).hostname
    except ValueError:
        return None


def same_site(request: Request):
    """Refuse a write that another website sends through the user's browser (there is no login to protect this).
    Holds for every route. Browsers send Origin with each POST; for one that doesn't, Sec-Fetch-Site or Referer tells.
    A request with none of the three doesn't come from a web page: the workers and scripts."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    h = request.headers
    if "origin" in h:
        ok = _host(h["origin"]) == request.url.hostname   # "null" has no host: refused
    elif "sec-fetch-site" in h:
        ok = h["sec-fetch-site"] in ("same-origin", "none")
    else:
        ok = _host(h.get("referer", "")) in (None, request.url.hostname)
    if not ok:
        raise HTTPException(403, "this form was sent by another site")


app = FastAPI(title="magazine-index", dependencies=[Depends(same_site)])
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals["month_name"] = lambda m: MONTH_NAMES[m] if m else ""
templates.env.globals["KINDS"] = meta.KINDS
templates.env.globals["EXTRA_KINDS"] = meta.KINDS[1:]
templates.env.globals["GENRES"] = db.GENRES
# Versioned static URLs, so browsers pick up new JS/CSS after a deploy instead of a cached copy.
templates.env.globals["asset"] = lambda f: f"/static/{f}?v={int((HERE / 'static' / f).stat().st_mtime)}"


def cover_url(item_id) -> str:
    """Cover URL versioned by the thumb's mtime: covers are cached for a week, so a remade
    thumb (e.g. a filler first page replaced by the real cover) needs a new URL."""
    try:
        return f"/cover/{item_id}?v={int(pages.thumb_path(item_id).stat().st_mtime)}"
    except (OSError, TypeError):
        return f"/cover/{item_id}"


templates.env.globals["cover_url"] = cover_url
templates.env.filters["fromjson"] = lambda s: json.loads(s) if s else None


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


templates.env.filters["size"] = human_size
templates.env.filters["day"] = lambda t: time.strftime("%a %-d %b %H:%M", time.localtime(t))
templates.env.filters["clock"] = lambda t: time.strftime("%H:%M:%S", time.localtime(t))
templates.env.filters["duration"] = lambda s: (f"{s:.0f} s" if s < 60 else f"{s / 60:.0f} min" if s < 3600
                                               else f"{int(s // 3600)} h {int(s % 3600 // 60)} min")
templates.env.filters["when"] = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))

db.init()
_local = threading.local()


@app.on_event("startup")
def _start_jobs():
    if os.environ.get("MAGINDEX_NO_RUNNER") != "1":
        jobs.start_runner()


def con():
    c = getattr(_local, "con", None)
    if c is None:
        c = _local.con = db.connect()
    return c


def _slugs() -> slugs.Slugs:
    s = getattr(_local, "slugs", None)
    if s is None or s.con is not con():
        s = _local.slugs = slugs.Slugs(con())
    return s


def series_url(series_id, page="series") -> str:
    """/series/edge, or /available/edge with page="available"."""
    return f"/{page}/{urllib.parse.quote(_slugs().slug(series_id))}"


templates.env.globals["series_url"] = series_url


def series_ref(request: Request, series_id: str) -> int:
    """The series an address names. Numbers, as in old bookmarks, still work: a page moves on to its name."""
    found = _slugs().find(series_id)
    if found is not None:
        return found
    if not (series_id.isascii() and series_id.isdigit() and len(series_id) < 19
            and con().execute("SELECT 1 FROM series WHERE id=?", (int(series_id),)).fetchone()):
        raise HTTPException(404, "no such series")
    if request.method == "GET":
        page, rest = request.url.path.lstrip("/").split("/", 1)
        to = series_url(int(series_id), page) + rest[len(series_id):]
        raise HTTPException(307, headers={"location": to + (f"?{request.url.query}" if request.url.query else "")})
    return int(series_id)


SeriesRef = Annotated[int, Depends(series_ref)]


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
    ctx.setdefault("reading", reading.states(con()))
    ctx.setdefault("trashed", trash.count(con()))
    return templates.TemplateResponse(request, name, ctx)


# ---------- HTML ----------

@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(HERE / "static" / "favicon.svg", media_type="image/svg+xml")


@app.get("/")
def index(request: Request, lib: int | None = None):
    libs = libraries()
    if not libs:
        return RedirectResponse("/settings")
    lib_row = next((l for l in libs if l["id"] == lib), libs[0])
    series = con().execute(f"""
        SELECT s.id, s.name, s.language, s.genres, COUNT(i.id) AS n, MIN(i.year) AS y0, MAX(i.year) AS y1,
               (SELECT id FROM item WHERE series_id=s.id AND missing=0 ORDER BY {LATEST_ORDER} LIMIT 1) AS cover
        FROM series s JOIN item i ON i.series_id=s.id AND i.missing=0
        WHERE s.library_id=? GROUP BY s.id ORDER BY s.language, s.name COLLATE NOCASE""",
                           (lib_row["id"],)).fetchall()
    groups = {}
    for s in series:
        groups.setdefault(s["language"] or "", []).append(s)
    used = sorted({g for s in series for g in db.split_genres(s["genres"])},
                  key=lambda g: (next((i for i, (k, v) in enumerate(db.GENRES.items()) if g in v), 9), g.lower()))
    return render(request, "index.html", lib=lib_row, groups=groups, total=sum(s["n"] for s in series),
                  used_genres=used, GENRES=db.GENRES, continue_reading=reading.shelf(con(), "now", 12))


# ---------- reading state ----------

@app.get("/reading")
def reading_page(request: Request):
    now = reading.shelf(con(), "now")
    busy, seen, up_next = {r["series_id"] for r in now}, set(), []
    for r in reading.shelf(con(), "done", 60):   # the issue after the last one finished, per magazine
        if r["lib_kind"] == "books" or r["series_id"] in busy | seen:
            continue
        seen.add(r["series_id"])
        nxt = _neighbours(r)[2]
        state = nxt and con().execute("SELECT done FROM reading WHERE item_id=?", (nxt,)).fetchone()
        if nxt and not (state and state["done"]):
            up_next.append(con().execute("SELECT item.*, series.name AS series_name FROM item JOIN series"
                                         " ON series.id=item.series_id WHERE item.id=?", (nxt,)).fetchone())
    return render(request, "reading.html", shelves=[
        ("Continue reading", now), ("Up next", up_next), ("Read later", reading.shelf(con(), "later")),
        ("Finished", reading.shelf(con(), "done"))])


@app.post("/api/progress")
async def save_progress(request: Request):
    """Progress reports from the reader: one {id, page, total, pos?, t?} or a list of them."""
    try:
        body = json.loads(await request.body())   # sendBeacon posts text/plain
        rows = [(int(r["id"]), int(r["page"]), int(r["total"]), float(r.get("pos") or 0), int(r.get("t") or 0) or None)
                for r in (body if isinstance(body, list) else [body])]
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise HTTPException(400, "bad progress report")
    n = sum(reading.save(con(), *r) for r in rows)
    con().commit()
    return {"stored": n}


@app.post("/item/{item_id}/mark")
def item_mark(request: Request, item_id: int, what: str = Form(...)):
    item_or_404(item_id)
    if what not in ("read", "unread", "later", "notlater"):
        raise HTTPException(400, "bad mark")
    reading.mark(con(), [item_id], what)
    con().commit()
    return back(request, f"/item/{item_id}")


@app.get("/series/{series_id}")
def series_page(request: Request, series_id: SeriesRef, sort: str = "date", desc: int = 0,
                q: str = "", kind: str = "", year: str = "", dir: str = ""):
    lib_kind = con().execute("SELECT library.kind FROM series JOIN library ON library.id=series.library_id"
                             " WHERE series.id=?", (series_id,)).fetchone()
    if lib_kind and lib_kind["kind"] == "books":
        return _folder_view(request, series_id, dir.strip("/"), q, sort, desc)
    return _series_view(request, series_id, sort, desc, q, kind, year)


def item_folder(relpath) -> list[str]:
    """Folder of an item inside its series folder (books libraries): 'Series/A/B/x.pdf' -> ['A', 'B']."""
    parts = relpath.split("/")
    return parts[1:-1] if len(parts) > 2 else []


BOOK_SORTS = {
    "title": ("Title", lambda it: natural_key(it["title"])),
    "size": ("File size", lambda it: it["size"]),
    "pages": ("Pages", lambda it: it["page_count"] or 0),
    "added": ("Date added", lambda it: (it["added_at"], it["id"])),
}


def _folder_view(request, series_id, dir, q="", sort="title", desc=0):
    """Books libraries: browse the series folder like a file manager, flat cover grid per folder."""
    s = _series(series_id)
    rows = con().execute("SELECT * FROM item WHERE series_id=? AND missing=0", (series_id,)).fetchall()
    cur = dir.split("/") if dir else []
    inside = [(it, item_folder(it["relpath"])) for it in rows]
    inside = [(it, f) for it, f in inside if f[:len(cur)] == cur]
    if not inside and cur:
        return RedirectResponse(series_url(series_id), status_code=303)
    sort = sort if sort in BOOK_SORTS else "title"
    folders = {}
    if q.strip():  # search the whole subtree, no folders
        words = q.lower().split()
        files = [it for it, f in inside if all(w in (it["relpath"] + " " + (it["tags"] or "")).lower() for w in words)]
    else:
        files = [it for it, f in inside if len(f) == len(cur)]
        for it, f in inside:
            if len(f) > len(cur):
                d = folders.setdefault(f[len(cur)], {"n": 0, "cover": None, "key": None})
                d["n"] += 1
                k = natural_key(it["title"])
                if d["key"] is None or k < d["key"]:
                    d["cover"], d["key"] = it["id"], k
    if not files and len(folders) == 1 and not q.strip():  # a lone subfolder: open it directly
        sub = "/".join(cur + [next(iter(folders))])
        return RedirectResponse(f"{series_url(series_id)}?dir={urllib.parse.quote(sub)}", status_code=302)
    files.sort(key=BOOK_SORTS[sort][1], reverse=bool(desc))
    letters = {}
    if sort == "title" and not desc and len(files) > 60:
        for it in files:
            c = it["title"][:1].upper()
            letters.setdefault(c if c.isalpha() else "#", []).append(it)
    crumbs = [(name, "/".join(cur[:i + 1])) for i, name in enumerate(cur)]
    return render(request, "folder.html", series=s, dir=dir, crumbs=crumbs, total=len(rows),
                  folders=sorted(folders.items(), key=lambda kv: natural_key(kv[0])), files=files,
                  letters=letters, view={"sort": sort, "desc": desc, "q": q}, SORTS=BOOK_SORTS)


def _series_view(request, series_id, sort="date", desc=0, q="", kind="", year="", derived=None, form=None):
    s = con().execute("SELECT series.*, library.name AS lib_name FROM series JOIN library"
                      " ON library.id=series.library_id WHERE series.id=?", (series_id,)).fetchone()
    if not s:
        raise HTTPException(404)
    all_items = con().execute(f"SELECT * FROM item WHERE series_id=? AND missing=0 ORDER BY {ITEM_ORDER}",
                              (series_id,)).fetchall()
    sort = sort if sort in SORTS else "date"
    where, args = ["series_id=?", "missing=0"], [series_id]
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(title LIKE ? OR issue LIKE ? OR relpath LIKE ? OR date_label LIKE ?"
                     " OR tags LIKE ? OR cover_story LIKE ? OR cover_lines LIKE ? OR notes LIKE ?)")
        args += [like] * 8
    if kind:
        where.append("COALESCE(kind, 'regular')=?")
        args.append(kind)
    if year == "none":
        where.append("year IS NULL")
    elif year.isdigit():
        where.append("year=?")
        args.append(int(year))
    filtered = bool(q.strip() or kind or year)
    items = con().execute(f"SELECT * FROM item WHERE {' AND '.join(where)} ORDER BY {SORTS[sort][2 if desc else 1]}",
                          args).fetchall() if filtered or sort != "date" or desc else all_items
    years = {}
    if sort == "date":  # group by year only when sorted by date
        for it in items:
            years.setdefault(it["year"], []).append(it)
    view = {"sort": sort, "desc": desc, "q": q, "kind": kind, "year": year, "filtered": filtered}
    missing = sources.compare(con(), series_id)["missing"]
    return render(request, "series.html", series=s, years=years, items=items, count=len(all_items),
                  total_size=sum(it["size"] for it in all_items),
                  shown=len(items), gaps=meta.series_gaps(all_items),
                  available=len(missing), every=download.totals(download.takeable(con(), series_id, missing)),
                  can_search=any(l["id"] == s["library_id"] and l["kind"] == "magazines" for l in libraries())
                  and bool(source_search.enabled(con())), derived=derived, form=form, view=view, SORTS=SORTS,
                  all_years=sorted({it["year"] for it in all_items if it["year"]}),
                  kinds=sorted({it["kind"] or "regular" for it in all_items}))


def _neighbours(item):
    """(folder, prev_id, next_id). Magazines: the series in date order. Books: the same folder
    by title (folder is None for magazines, '' for a book at the top of its series folder)."""
    books = con().execute("SELECT kind FROM library WHERE id=?", (item["library_id"],)).fetchone()["kind"] == "books"
    folder = "/".join(item_folder(item["relpath"])) if books else None
    if books:
        sib = [r for r in con().execute("SELECT id, title, relpath FROM item WHERE series_id=? AND missing=0",
                                        (item["series_id"],)) if "/".join(item_folder(r["relpath"])) == folder]
        sib = [r["id"] for r in sorted(sib, key=lambda r: natural_key(r["title"]))]
    else:
        sib = [r["id"] for r in con().execute(
            f"SELECT id FROM item WHERE series_id=? AND missing=0 ORDER BY {ITEM_ORDER}", (item["series_id"],))]
    i = sib.index(item["id"]) if item["id"] in sib else -1
    return folder, (sib[i - 1] if i > 0 else None), (sib[i + 1] if 0 <= i < len(sib) - 1 else None)


@app.get("/item/{item_id}")
def item_page(request: Request, item_id: int):
    item = item_or_404(item_id)
    s = con().execute("SELECT * FROM series WHERE id=?", (item["series_id"],)).fetchone()
    folder, prev_id, next_id = _neighbours(item)
    eff, auto, manual = meta.edit_state(con(), item_id)
    sugg = con().execute("SELECT * FROM suggestion WHERE item_id=? AND source='cover'", (item_id,)).fetchone()
    summ = con().execute("SELECT * FROM item_summary WHERE item_id=?", (item_id,)).fetchone()
    back_url = series_url(s["id"]) + (f"?dir={urllib.parse.quote(folder)}" if folder else "")
    return render(request, "item.html", item=item, series=s, prev_id=prev_id, next_id=next_id, back_url=back_url,
                  folder=folder,
                  eff=eff, auto=auto, manual=manual, sugg=sugg, ocr=ocr.status(con(), item_id),
                  pending=jobs.pending(con(), item_id), job_sig=_job_sig(item_id),
                  summary=json.loads(summ["data"]) if summ else None, summary_row=summ,
                  sugg_data=json.loads(sugg["data"]) if sugg else None,
                  conflict=json.loads(sugg["conflict"]) if sugg and sugg["conflict"] else [])


@app.get("/read/{item_id}")
def reader(request: Request, item_id: int):
    item = item_or_404(item_id)
    item, _ = page_ready(item)
    folder, prev_id, next_id = _neighbours(item)
    title = lambda j: j and con().execute("SELECT title FROM item WHERE id=?", (j,)).fetchone()["title"]
    if item["format"] == "epub":
        with epub.Book(item_path(item)) as book:
            toc = book.toc()
        return render(request, "epub.html", item=item, chapters=json.loads(item["pages"]), toc=toc)
    return render(request, "reader.html", item=item, prev_id=prev_id, next_id=next_id,
                  prev_title=title(prev_id), next_title=title(next_id))


@app.get("/search")
def search(request: Request, q: str = ""):
    rows = []
    if q.strip():
        like = "%" + "%".join(q.split()) + "%"
        rows = con().execute(
            f"SELECT item.*, series.name AS series_name FROM item JOIN series ON series.id=item.series_id"
            f" WHERE item.missing=0 AND (item.title LIKE ? OR series.name LIKE ? OR item.cover_story LIKE ?"
            f" OR item.cover_lines LIKE ? OR item.tags LIKE ? OR item.notes LIKE ?)"
            f" ORDER BY series.name COLLATE NOCASE, {ITEM_ORDER} LIMIT 500", (like,) * 6).fetchall()
    series_hits = []
    if q.strip():
        series_hits = con().execute(f"""
            SELECT s.id, s.name, s.genres, COUNT(i.id) AS n,
                   (SELECT id FROM item WHERE series_id=s.id AND missing=0 ORDER BY {LATEST_ORDER} LIMIT 1) AS cover
            FROM series s JOIN item i ON i.series_id=s.id AND i.missing=0
            WHERE s.name LIKE ? OR s.genres LIKE ? OR s.publisher LIKE ?
            GROUP BY s.id ORDER BY s.name COLLATE NOCASE LIMIT 200""", (like,) * 3).fetchall()
    hits = []
    if q.strip():
        for h in ocr.search(con(), q.strip()):
            it = con().execute("SELECT item.id, item.issue, item.title, item.date_label, series.name AS series_name"
                               " FROM item JOIN series ON series.id=item.series_id WHERE item.id=?",
                               (h["item_id"],)).fetchone()
            hits.append({"item": it, "page": h["page"], "snip": h["snip"]})
    return render(request, "search.html", q=q, rows=rows, hits=hits, series_hits=series_hits)


# ---------- deleting ----------

async def _settle(seconds=4) -> bool:
    """Give the trash worker a moment, so the next page shows the result. False when it needs longer."""
    until = time.monotonic() + seconds
    while trash.pending(con()):
        if time.monotonic() > until:
            return False
        await anyio.sleep(0.1)
    return True


async def _delete(request, item_ids, to: str | None = None):
    """Move items to the trash, then go to `to` (default: the page this came from)."""
    if not item_ids:
        return RedirectResponse(to, status_code=303) if to else back(request)
    marks = ",".join("?" * len(item_ids))
    series = con().execute(f"SELECT DISTINCT series_id, library_id FROM item WHERE id IN ({marks})", item_ids).fetchall()
    trash.enqueue(con(), item_ids)
    if not await _settle() or con().execute(
            f"SELECT 1 FROM deletion WHERE status='failed' AND item_id IN ({marks})", item_ids).fetchone():
        return RedirectResponse("/trash", status_code=303)
    if len(series) == 1 and not con().execute("SELECT 1 FROM item WHERE series_id=? AND missing=0",
                                              (series[0]["series_id"],)).fetchone():
        to = to if to == "/jobs" else f"/?lib={series[0]['library_id']}"   # nothing left to show there
    return RedirectResponse(to, status_code=303) if to else back(request)


@app.post("/item/{item_id}/delete")
async def item_delete(request: Request, item_id: int):
    item = item_or_404(item_id)
    folder = _neighbours(item)[0]
    if request.query_params.get("back") == "jobs":
        return await _delete(request, [item_id], "/jobs")
    return await _delete(request, [item_id], series_url(item["series_id"])
                         + (f"?dir={urllib.parse.quote(folder)}" if folder else ""))


@app.post("/series/delete")
async def series_delete(request: Request):
    """Whole magazines. Not for books: there a "series" is a folder with hundreds of different books."""
    ids = [int(i) for i in (await request.form()).getlist("id")]
    items, lib = [], None
    for sid in ids:
        s = con().execute("SELECT library.id, library.kind FROM series JOIN library ON library.id=series.library_id"
                          " WHERE series.id=?", (sid,)).fetchone()
        if not s or s["kind"] == "books":
            raise HTTPException(400, "not a magazine")
        lib = s["id"]
        items += [r["id"] for r in con().execute("SELECT id FROM item WHERE series_id=? AND missing=0", (sid,))]
    return await _delete(request, items, f"/?lib={lib}" if lib else "/")


@app.get("/trash")
def trash_page(request: Request):
    return render(request, "trash.html", groups=trash.listing(con()), keep_days=trash.KEEP_DAYS,
                  busy=trash.pending(con()))


@app.post("/trash")
async def trash_action(request: Request):
    """One button: restore, purge or dismiss = the ids it stands for, comma-separated."""
    form = await request.form()
    for action in ("restore", "purge", "dismiss"):
        if form.get(action):
            trash.request(con(), [int(i) for i in form[action].split(",")], action)
    await _settle()
    return RedirectResponse("/trash", status_code=303)


# ---------- metadata ----------

def back(request, default="/"):
    """To the page the form was on, never to another site."""
    referer = request.headers.get("referer") or ""
    return RedirectResponse(referer if _host(referer) == request.url.hostname else default, status_code=303)


@app.post("/item/{item_id}/edit")
async def item_edit(request: Request, item_id: int):
    item_or_404(item_id)
    form = await request.form()
    meta.set_fields(con(), item_id, {f: form.get(f, "") for f in meta.EDITABLE if f in form})
    con().commit()
    return RedirectResponse(f"/item/{item_id}", status_code=303)


@app.post("/item/{item_id}/revert")
def item_revert(item_id: int):
    item_or_404(item_id)
    meta.clear_edits(con(), item_id)
    con().commit()
    return RedirectResponse(f"/item/{item_id}", status_code=303)


@app.post("/item/{item_id}/suggestion")
def item_suggestion(request: Request, item_id: int, field: str = Form(...), action: str = Form(...)):
    item_or_404(item_id)
    if action == "accept" and field in meta.EDITABLE:
        meta.accept(con(), item_id, field)
    elif action == "dismiss":
        meta.dismiss(con(), item_id, field)
    con().commit()
    return back(request, f"/item/{item_id}")


@app.post("/items/bulk")
async def items_bulk(request: Request):
    form = await request.form()
    ids = [int(i) for i in form.getlist("id")]
    if form.get("job") in ("ocr", "ocr+summary", "summary"):
        if form["job"] != "summary":
            jobs.enqueue(con(), ids, "ocr")
        if form["job"] != "ocr":
            jobs.enqueue(con(), ids, "summary")
        return RedirectResponse("/jobs", status_code=303)
    if form.get("delete"):
        return await _delete(request, ids)
    if form.get("mark") in ("read", "unread", "later"):
        reading.mark(con(), ids, form["mark"])
        con().commit()
        return back(request)
    for item_id in ids:
        if form.get("revert"):
            meta.clear_edits(con(), item_id)
            continue
        values = {f: form[f] for f in ("volume", "year", "month", "kind") if form.get(f, "").strip()}
        if form.get("tags", "").strip():
            cur = con().execute("SELECT tags FROM item WHERE id=?", (item_id,)).fetchone()["tags"] or ""
            values["tags"] = cur + "," + form["tags"]
        if values:
            meta.set_fields(con(), item_id, values)
    con().commit()
    return back(request)


@app.post("/series/bulk")
async def series_bulk(request: Request):
    """Add or remove one genre on several series (selection on the title overview)."""
    form = await request.form()
    genre, action = form.get("genre", "").strip(), form.get("action", "add")
    if genre:
        for sid in [int(i) for i in form.getlist("id")]:
            row = con().execute("SELECT genres FROM series WHERE id=?", (sid,)).fetchone()
            if not row:
                continue
            gs = [g for g in db.split_genres(row["genres"]) if g != genre]
            if action == "add":
                gs.append(genre)
            con().execute("UPDATE series SET genres=? WHERE id=?", (", ".join(gs) or None, sid))
        con().commit()
    return back(request)


@app.post("/series/{series_id}/edit")
async def series_edit(request: Request, series_id: SeriesRef):
    form = await request.form()
    genres = [g.strip() for g in form.getlist("genre") + form.get("genres_extra", "").split(",") if g.strip()]
    form = {**{f: form.get(f, "") for f in db.SERIES_META}, "genres": ", ".join(dict.fromkeys(genres))}
    vals = [form.get(f, "").strip() or None for f in db.SERIES_META]
    con().execute(f"UPDATE series SET {', '.join(f + '=?' for f in db.SERIES_META)} WHERE id=?",
                  vals + [series_id])
    con().commit()
    return RedirectResponse(series_url(series_id), status_code=303)


def _series(series_id):
    s = con().execute("SELECT series.*, library.name AS lib_name FROM series JOIN library"
                      " ON library.id=series.library_id WHERE series.id=?", (series_id,)).fetchone()
    if not s:
        raise HTTPException(404)
    return s


@app.get("/series/{series_id}/wiki")
def series_wiki_search(request: Request, series_id: SeriesRef, q: str = "", lang: str = ""):
    s = _series(series_id)
    lang = lang or ("nl" if (s["language"] or "").lower() == "dutch" else "en")
    if lang not in wiki.LANGS:
        raise HTTPException(400, "no such Wikipedia")
    q = q or s["name"]
    try:
        hits, error = wiki.search(q, lang), None
    except (urllib.error.URLError, OSError, ValueError) as e:
        hits, error = [], f"Wikipedia lookup failed: {e}"
    return render(request, "wiki.html", series=s, hits=hits, q=q, lang=lang, langs=wiki.LANGS, error=error)


@app.post("/series/{series_id}/wiki")
def series_wiki_apply(series_id: SeriesRef, title: str = Form(...), lang: str = Form("en"),
                      overwrite: str = Form("")):
    s = _series(series_id)
    if lang not in wiki.LANGS:
        raise HTTPException(400, "no such Wikipedia")
    try:
        data = wiki.fetch(title, lang)
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        raise HTTPException(502, f"Wikipedia lookup failed: {e}")
    sets = {f: v for f, v in data.items() if v and (overwrite or not s[f])}
    if sets:
        con().execute(f"UPDATE series SET {', '.join(f + '=?' for f in sets)} WHERE id=?",
                      list(sets.values()) + [series_id])
        con().commit()
    return RedirectResponse(series_url(series_id), status_code=303)


@app.post("/series/{series_id}/dates")
def series_dates(request: Request, series_id: SeriesRef, anchor_issue: int = Form(...), anchor_year: int = Form(...),
                 anchor_month: int = Form(...), per_year: float = Form(12), first: str = Form(""),
                 last: str = Form(""), only_empty: str = Form(""), apply: str = Form("")):
    s = _series(series_id)
    items = con().execute(f"SELECT * FROM item WHERE series_id=? AND missing=0 ORDER BY {ITEM_ORDER}",
                          (series_id,)).fetchall()
    if not (1 <= anchor_month <= 12 and 1 <= per_year <= 60):
        raise HTTPException(400, "bad input")
    rows = meta.derive_dates(items, anchor_issue, anchor_year, anchor_month, per_year,
                             int(first) if first.strip() else None, int(last) if last.strip() else None)
    if only_empty:
        rows = [r for r in rows if not r[0]["year"]]
    if apply:
        for it, y, m in rows:
            meta.set_fields(con(), it["id"], {"year": y, "month": m}, keep_auto=False)
        con().commit()
        return RedirectResponse(series_url(series_id), status_code=303)
    form = {"anchor_issue": anchor_issue, "anchor_year": anchor_year, "anchor_month": anchor_month,
            "per_year": per_year, "first": first, "last": last, "only_empty": only_empty}
    return _series_view(request, series_id, derived=rows, form=form)


@app.get("/gaps")
def gaps(request: Request, lib: int | None = None):
    libs = libraries()
    lib_row = next((l for l in libs if l["id"] == lib), libs[0])
    out, offers = [], []
    for s in con().execute("SELECT * FROM series WHERE library_id=? ORDER BY language, name COLLATE NOCASE",
                           (lib_row["id"],)).fetchall():
        items = con().execute("SELECT issue, volume, year, kind FROM item WHERE series_id=? AND missing=0",
                              (s["id"],)).fetchall()
        if items:
            missing = sources.compare(con(), s["id"])["missing"]
            out.append((s, len(items), meta.series_gaps(items), len(missing)))
            offers += download.takeable(con(), s["id"], missing)
    checked = con().execute(   # the magazine that was looked up longest ago
        "SELECT MIN(at) FROM (SELECT MAX(seen_at) AS at FROM source_item JOIN series ON series.id=series_id"
        " WHERE library_id=? GROUP BY series_id)", (lib_row["id"],)).fetchone()[0]
    return render(request, "gaps.html", lib=lib_row, rows=out, checked=checked, every=download.totals(offers),
                  can_search=lib_row["kind"] == "magazines" and bool(source_search.enabled(con())))


@app.post("/gaps/search")
def gaps_search(request: Request, lib: int | None = Form(None), series: int | None = Form(None)):
    """Look for missing issues of one magazine, or of all in a library, at the sources now."""
    gapsearch.start(con(), library_id=lib, series_id=series)
    return back(request, series_url(series, "available") if series else "/gaps")


@app.post("/gaps/search/stop")
def gaps_search_stop(request: Request):
    gapsearch.stop()
    return back(request, "/gaps")


@app.get("/api/gaps/search")
def gaps_search_status(series: int | None = None):
    """`found`: what can be downloaded of the new issues (of one magazine), once the search is over."""
    s = gapsearch.status()
    s["new"] = [{**m, "url": series_url(m["id"], "available")} for m in s["new"]]
    if s["new"] and (series not in s["waiting"] if series else not s["running"]):
        s["found"] = download.totals([o for offers in gapsearch.found(con(), series).values() for o in offers])
    return s


@app.post("/gaps/download")
def gaps_download(what: str = Form(...), lib: int | None = Form(None), series: int | None = Form(None)):
    """Queue the best copy of every issue the last search found (`what`=new), or of all that is available for one
    magazine or for those of a library (`what`=all)."""
    if what == "new":
        wanted = gapsearch.found(con(), series)
    elif what == "all" and (series or lib):
        wanted = {s["id"]: download.takeable(con(), s["id"]) for s in sources.library_series(con())
                  if (s["id"] == series if series else s["library_id"] == lib)}
    else:
        raise HTTPException(400, "nothing to download")
    for series_id, offers in wanted.items():
        download.enqueue(con(), series_id, [(o["source"], o["ident"], o["file"]) for o in offers])
    return RedirectResponse("/jobs#downloads", status_code=303)


@app.get("/available/{series_id}")
def available(request: Request, series_id: SeriesRef):
    """Issues other sites offer that the library lacks."""
    series = con().execute("SELECT * FROM series WHERE id=?", (series_id,)).fetchone()
    if not series:
        raise HTTPException(404, "no such series")
    states = download.states(con(), series_id)

    def active(offers):
        return any((d := states.get((o["source"], o["ident"], o["file"]))) and d["status"] in ("queued", "running")
                   for o in offers)
    checked = con().execute("SELECT MAX(seen_at) FROM source_item WHERE series_id=?", (series_id,)).fetchone()[0]
    kind = con().execute("SELECT kind FROM library WHERE id=?", (series["library_id"],)).fetchone()[0]
    return render(request, "available.html", series=series, downloads=states, active=active, checked=checked,
                  can_search=kind == "magazines" and bool(source_search.enabled(con())),
                  busy_count=sum(d["status"] in ("queued", "running") for d in states.values()),
                  best_offer=download.best_offer, can_download=download.can_download, **sources.compare(con(), series_id))


@app.post("/available/{series_id}/download")
async def available_download(request: Request, series_id: SeriesRef):
    """Queue the chosen offers: `one` (a Download button) or else every checked `pick`."""
    form = await request.form()
    download.enqueue(con(), series_id, _picks(form.getlist("one") or form.getlist("pick")))
    return back(request, series_url(series_id, "available"))


def _picks(values) -> list:
    """Offers from a form: JSON lists [source, ident, file]."""
    try:
        picks = [json.loads(v) for v in values]
        if not all(isinstance(p, list) and len(p) == 3 and all(isinstance(x, str) for x in p) for p in picks):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "bad selection")
    return picks


def pick_context() -> dict:
    """What the pages with outside offers need to let the user download them (_pick_bar.html, _offer_card.html)."""
    return {"is_set": source_search.is_set, "can_download": download.can_download, "downloads": download.states(con()),
            "series_names": source_search.series_names(con()), "LANGS": languages.enabled(con())}


@app.post("/downloads")
async def downloads_add(request: Request):
    """Queue the picked offers under a series or a new magazine: {'queued', 'skipped', 'name', 'new'}."""
    form = await request.form()
    picks = _picks(form.getlist("pick"))
    try:   # may ask archive.org about an item, so not on the event loop
        return await anyio.to_thread.run_sync(lambda: download.enqueue_offers(
            con(), picks, str(form.get("name") or ""), str(form.get("language") or "")))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/downloads/cancel-queued")
def downloads_cancel_queued(request: Request):
    download.cancel_queued(con())
    return back(request, "/jobs")


@app.post("/downloads/remove-failed")
def downloads_remove_failed(request: Request):
    download.remove_failed(con(), "download")
    return back(request, "/jobs")


@app.post("/downloads/{download_id}/remove")
def download_remove(request: Request, download_id: int):
    download.remove_failed(con(), "download", download_id)
    return back(request, "/jobs")


@app.post("/downloads/{download_id}/cancel")
def download_cancel(request: Request, download_id: int):
    download.cancel(con(), download_id)
    return back(request, "/jobs")


@app.post("/downloads/{download_id}/retry")
def download_retry(request: Request, download_id: int):
    download.retry(con(), download_id)
    return back(request, "/jobs")


@app.get("/find")
def find_page(request: Request, q: str = "", source: str = "", language: str = "", year: str = "", hide: int = 0,
              live: int = 0):
    """Search other sites for any magazine."""
    res, error = None, None
    if q.strip():
        try:
            res = source_search.find(con(), q, source, language, source_search.parse_years(year), bool(hide),
                                     bool(live))
        except ValueError as e:
            error = str(e)
    return render(request, "find.html", fq=q, source=source, language=language, year=year, hide=hide, live=live, res=res,
                  error=error, SOURCES=source_search.enabled(con()), LANGUAGES=source_search.language_options(con()),
                  **pick_context())


@app.get("/find/set/{ident}")
def find_set(request: Request, ident: str):
    """The issues inside one archive.org item."""
    if not re.fullmatch(r"[\w.@\-]+", ident):
        raise HTTPException(404, "no such item")
    if archive_org.NAME not in source_search.enabled(con()):
        return RedirectResponse("/settings#sources", status_code=303)
    try:
        res, error = source_search.list_set(con(), ident), None
    except Exception as e:
        res, error = {"title": ident, "rows": [], "series": [], "magazine": ident}, str(e) or type(e).__name__
    languages = source_search.archive_hit(ident).languages if res["rows"] else []
    return render(request, "find_set.html", ident=ident, error=error, **res, **pick_context(),
                  file_as=source_search.file_as(res["magazine"], res["series"], languages))


@app.get("/browse")
def browse_page(request: Request, genre: str = "", language: str = "", q: str = "", sort: str = "views", few: int = 0,
                page: int = 1, all: int = 0, letter: str = ""):
    """What the outside sources list: genres, or the magazines of one genre, of a search, or all of them."""
    on, langs, adult = source_search.enabled(con()), languages.enabled(con()), db.get_setting(con(), "adult", True)
    language, letter = language if language in langs else "", letter if letter in browse.INITIALS else ""
    ctx = {"genre": genre, "language": language, "bq": q.strip(), "sort": sort if sort in browse.SORTS else "views",
           "few": few, "page": max(page, 1), "all": int(bool(all)), "letter": letter, "adult": adult,
           "listing": bool(genre or q.strip() or all or letter), "INITIALS": browse.INITIALS, "LANGS": langs, "sources": on, "SORTS": browse.SORTS, "FEW": browse.FEW,
           "ready": browse.ensure(), "genres": [], "mags": [], "total": 0, "pages": 1, "mine": {}}
    if on and ctx["listing"]:
        ctx["mags"], ctx["total"] = browse.magazines(on, genre, language, q, sort, bool(few), page, letter, langs, adult)
        ctx["pages"] = max(1, -(-ctx["total"] // browse.PER_PAGE))
        ctx["mine"] = source_search.library_names(con())
    elif on:
        ctx["genres"] = browse.genres(on, language, bool(few), langs, adult)
    return render(request, "browse.html", **ctx)


@app.post("/browse/adult")
def browse_adult(request: Request, on: int = Form(0)):
    """Show or hide adult magazines in the browser (remembered)."""
    db.set_setting(con(), "adult", bool(on))
    return back(request, "/browse")


@app.get("/browse/title/{key:path}")
def browse_title(request: Request, key: str, year: str = "", page: int = 1):
    """The issues of one magazine at the outside sources."""
    on = source_search.enabled(con())
    browse.ensure()
    res = browse.magazine(on, key, year, page) if on else None
    if not res:
        raise HTTPException(404, "not listed at the sources that are switched on")
    rows, series = source_search.check(con(), res.pop("hits"))
    return render(request, "browse_title.html", rows=rows, series=series, **res, **pick_context(),
                  file_as=source_search.file_as(res["mag"]["name"], series, [res["mag"]["language"]]))


@app.get("/review")
def review(request: Request, page: int = 0, all: bool = False):
    per = 60
    found = [dict(r) for r in con().execute(
        "SELECT item.*, series.name AS series_name, suggestion.data AS sdata, suggestion.conflict"
        " FROM suggestion JOIN item ON item.id=suggestion.item_id JOIN series ON series.id=item.series_id"
        " WHERE suggestion.source='cover' AND suggestion.conflict IS NOT NULL AND item.missing=0"
        " ORDER BY series.name COLLATE NOCASE, item.id")]
    misread = {}
    for sid in {r["series_id"] for r in found}:
        misread |= meta.disproved(con().execute(
            "SELECT item.id, item.issue, item.year, item.month, item.kind, suggestion.data AS sdata FROM item"
            " LEFT JOIN suggestion ON suggestion.item_id=item.id AND suggestion.source='cover'"
            " WHERE item.series_id=? AND item.missing=0", (sid,)).fetchall())
    rows = []
    for r in found:
        r["fields"] = [f for f in json.loads(r["conflict"]) if all or f not in misread.get(r["id"], ())]
        if r["fields"]:
            rows.append(r)
    hidden = len(found) - len(rows)
    rows = rows[page * per:(page + 1) * per + 1]
    stats = con().execute(
        "SELECT COUNT(*) AS n, SUM(conflict IS NOT NULL) AS c FROM suggestion WHERE source='cover'").fetchone()
    todo = con().execute(
        "SELECT COUNT(*) FROM item JOIN library ON library.id=item.library_id WHERE library.kind='magazines'"
        " AND item.missing=0 AND item.id NOT IN (SELECT item_id FROM suggestion WHERE source='cover')").fetchone()[0]
    return render(request, "review.html", rows=rows[:per], more=len(rows) > per, page=page, stats=stats,
                  todo=todo, hidden=hidden, all=all)


# ---------- duplicate scans ----------

@app.get("/duplicates")
def duplicates_page(request: Request):
    chosen, open_, decided = duplicates.choices(con()), [], []
    for g in duplicates.groups(con()):
        ids = [it["id"] for it in g]
        row = {"scans": g, "ids": ids, "info": duplicates.compare(con(), g), "chosen": chosen}
        (decided if all(i in chosen for i in ids) else open_).append(row)
    return render(request, "duplicates.html", open=open_, decided=decided, state=duplicates.state(),
                  todo=len(duplicates.todo(con())), remove=duplicates.to_remove(con()))


@app.post("/duplicates/read")
def duplicates_read():
    """Read the pages of all duplicates in the background, to line them up."""
    duplicates.start()
    return RedirectResponse("/duplicates", status_code=303)


@app.post("/duplicates/choose")
async def duplicates_choose(request: Request):
    form = await request.form()
    try:
        ids, keep = [int(i) for i in form.getlist("id")], [int(i) for i in form.getlist("keep")]
        if form.get("undo"):
            duplicates.undo(con(), ids)
        else:
            duplicates.choose(con(), ids, ids if form.get("all") else keep)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return RedirectResponse("/duplicates", status_code=303)


@app.get("/api/duplicates/remove")
def duplicates_remove():
    """What scripts/apply_duplicates.py should take out of the library."""
    return duplicates.to_remove(con())


@app.get("/api/duplicates/state")
def duplicates_state():
    return duplicates.state()


# ---------- cover vision worker API (LAN only, like the rest) ----------

@app.get("/api/vision/next")
def vision_next(n: int = 5, order: str = "id", skip: str = ""):
    """Magazine items that have a cover thumbnail but no cover suggestion yet."""
    n = max(1, min(n, 20))
    skipped = {int(x) for x in skip.split(",") if x.strip().isdigit()}
    rows = con().execute(
        "SELECT item.id, item.relpath, item.issue, item.year, item.month, series.name AS series"
        " FROM item JOIN library ON library.id=item.library_id JOIN series ON series.id=item.series_id"
        " WHERE library.kind='magazines' AND item.missing=0"
        " AND item.id NOT IN (SELECT item_id FROM suggestion WHERE source='cover')"
        f" ORDER BY {'random()' if order == 'random' else 'item.id'}").fetchall()
    out = []
    for r in rows:
        if r["id"] not in skipped and pages.thumb_path(r["id"]).exists():
            out.append(dict(r))
            if len(out) >= n:
                break
    return out


@app.get("/api/vision/hires/{item_id}")
async def vision_hires(item_id: int, width: int = 1400):
    """Page 0 at high resolution for re-reading fine print (worker --hires)."""
    def work():
        item = item_or_404(item_id)
        try:
            return pages.cover_image(con(), item, item_path(item), max(600, min(width, 2400)))
        except pages.PageError as e:
            raise HTTPException(404, str(e))
    data = await anyio.to_thread.run_sync(work, limiter=_cover_limit)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/vision/result")
async def vision_result(request: Request):
    """Store cover reads. A high-res read ("hires": true) replaces the earlier thumbnail read
    and clears its dismissed date/issue conflicts, since those were about the old values."""
    body = await request.json()
    hires = bool(body.get("hires"))
    done = 0
    for r in body.get("results", []):
        item_id = r.pop("id", None)
        if not isinstance(item_id, int) or not con().execute("SELECT 1 FROM item WHERE id=?", (item_id,)).fetchone():
            continue
        if hires:
            r["hires"] = True
            # Keep a dismissed title conflict: resolution doesn't change the title.
            con().execute("UPDATE suggestion SET dismissed=CASE WHEN dismissed LIKE '%\"magazine\"%'"
                          " THEN '[\"magazine\"]' END WHERE item_id=? AND source='cover'", (item_id,))
        meta.add_suggestion(con(), item_id, "cover", r, body.get("model"))
        done += 1
    con().commit()
    return {"stored": done}


# ---------- OCR & summaries ----------

@app.post("/item/{item_id}/ocr")
def item_ocr(request: Request, item_id: int, force: int = Form(0), summary: int = Form(0)):
    item_path(item_or_404(item_id))  # 404/410 before queueing
    jobs.enqueue(con(), [item_id], "ocr", bool(force))
    if summary:
        jobs.enqueue(con(), [item_id], "summary", bool(force))
    return back(request, f"/item/{item_id}")


@app.post("/item/{item_id}/summary")
def item_summary(request: Request, item_id: int, force: int = Form(0)):
    item_or_404(item_id)
    jobs.enqueue(con(), [item_id], "summary", bool(force))
    return back(request, f"/item/{item_id}")


def _job_sig(item_id):
    st = ocr.status(con(), item_id) or {}
    pend = jobs.pending(con(), item_id)
    return "|".join([st.get("status") or ""] + [f"{k}:{v['status']}" for k, v in sorted(pend.items())])


@app.get("/api/jobs/item/{item_id}")
def item_jobs(item_id: int):
    return {"sig": _job_sig(item_id), "ocr": ocr.status(con(), item_id)}


@app.get("/api/jobs/status")
def jobs_status():
    return jobs.overview(con())


@app.get("/jobs")
def jobs_page(request: Request):
    jobs.fail_orphan_summaries(con())
    return render(request, "jobs.html", jobs=jobs.listing(con(), 200), left=jobs.remaining(con()), downloads=download.listing(con()),
                  waiting=download.overview(con())["queued"], schedule=schedule.overview())


@app.get("/jobs/log/{name}")
def job_log(request: Request, name: str, run: str = ""):
    """The log of one run of a scheduled job, the last one unless `run` says otherwise."""
    if name not in schedule.JOBS:
        raise HTTPException(404)
    title, often, about, _ = schedule.JOBS[name]
    runs = schedule.runs(name)
    chosen = next((r for r in runs if r["id"] == run), None) if run else next(iter(runs), None)
    if run and not chosen:
        raise HTTPException(404)
    return render(request, "job_log.html", title=title, often=often, about=about, runs=runs, run=chosen,
                  lines=schedule.log(chosen["id"]) if chosen else [], max_lines=schedule.MAX_LINES)


@app.post("/jobs/remove-failed")
def jobs_remove_failed(request: Request):
    download.remove_failed(con(), "job")
    return back(request, "/jobs")


@app.post("/jobs/{job_id}/remove")
def job_remove(request: Request, job_id: int):
    download.remove_failed(con(), "job", job_id)
    return back(request, "/jobs")


@app.post("/jobs/{job_id}/retry")
def job_retry(request: Request, job_id: int):
    jobs.retry(con(), job_id)
    return back(request, "/jobs")


@app.post("/jobs/{job_id}/cancel")
def job_cancel(request: Request, job_id: int):
    jobs.cancel(con(), job_id)
    return back(request, "/jobs")


@app.get("/api/jobs/summary/next", include_in_schema=False)
def summary_next_old(request: Request):
    """For a worker started before 2026-12-26, which claims with GET. Remove once none runs any more."""
    if not request.headers.get("user-agent", "").startswith("Python-urllib/"):
        raise HTTPException(405, "claiming a job takes a POST", {"Allow": "POST"})
    return summary_next()


@app.post("/api/jobs/summary/next")
def summary_next():
    """Claim the next summary job (worker/summarize.py --queue); {} when there is none."""
    jobs.fail_orphan_summaries(con())
    job = jobs.claim_summary(con())
    return {"job": job["id"], "item_id": job["item_id"], "force": job["force"]} if job else {}


@app.post("/api/jobs/{job_id}/release")
def job_release(job_id: int):
    jobs.release(con(), job_id)
    return {"ok": 1}


@app.post("/api/jobs/{job_id}/done")
def job_done(job_id: int):
    jobs.finish(con(), job_id)
    return {"ok": 1}


@app.post("/api/jobs/{job_id}/error")
async def job_error(request: Request, job_id: int):
    body = await request.json()
    jobs.summary_failed(con(), job_id, body.get("error"))
    return {"ok": 1}


@app.get("/api/ocr/{item_id}")
def ocr_status(item_id: int):
    return ocr.status(con(), item_id) or {}


@app.get("/item/{item_id}/text")
def item_text(request: Request, item_id: int):
    item = item_or_404(item_id)
    s = con().execute("SELECT * FROM series WHERE id=?", (item["series_id"],)).fetchone()
    rows = con().execute("SELECT page, text FROM page_text WHERE item_id=? ORDER BY page", (item_id,)).fetchall()
    return render(request, "text.html", item=item, series=s, rows=rows)


@app.get("/api/text/{item_id}")
def api_text(item_id: int, info: int = 0):
    """Full OCR text with page markers (for worker/summarize.py); ?info=1 for a JSON overview."""
    item = item_or_404(item_id)
    if info:
        s = con().execute("SELECT name FROM series WHERE id=?", (item["series_id"],)).fetchone()
        label = " ".join(str(x) for x in (s["name"], f"#{item['issue']}" if item["issue"] else "",
                                         item["date_label"] or "") if x)
        return {"title": label or item["title"],
                "pages": con().execute("SELECT COUNT(*) FROM page_text WHERE item_id=?", (item_id,)).fetchone()[0],
                "has_summary": bool(con().execute("SELECT 1 FROM item_summary WHERE item_id=?", (item_id,)).fetchone())}
    return PlainTextResponse(ocr.full_text(con(), item_id))


@app.post("/api/summary/{item_id}")
async def api_summary(request: Request, item_id: int):
    body = await request.json()
    item_or_404(item_id)
    if not isinstance(body.get("data"), dict) or not body["data"].get("summary"):
        raise HTTPException(400, "data.summary missing")
    con().execute("INSERT INTO item_summary (item_id, data, model) VALUES (?,?,?) ON CONFLICT(item_id) DO UPDATE"
                  " SET data=excluded.data, model=excluded.model, created_at=datetime('now')",
                  (item_id, json.dumps(body["data"], ensure_ascii=False), body.get("model")))
    con().commit()
    jobs.summary_done(con(), item_id)
    return {"stored": 1}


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


@app.get("/epub/{item_id}/{path:path}")
def epub_file(item_id: int, path: str):
    """A chapter, picture or stylesheet inside an EPUB."""
    item, full = page_ready(item_or_404(item_id))
    if item["format"] != "epub":
        raise HTTPException(404, "not an EPUB")
    try:
        with epub.Book(full) as book:
            data, mime = book.file(path)
    except KeyError:
        raise HTTPException(404, "no such file in the book")
    return Response(data, media_type=mime, headers={"Content-Security-Policy": epub.CSP, "X-Content-Type-Options": "nosniff",
                                                    "Cache-Control": "private, max-age=3600"})


@app.post("/api/warm/{item_id}")
def warm(item_id: int, start: int = 0):
    """Called by the reader on open: prepare the rest of the issue in the background."""
    item, path = page_ready(item_or_404(item_id))
    pages.warm(item, path, start)
    return {"ok": 1}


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
    listed, on = browse.listings(), source_search.enabled(con())
    outside = [{"name": n, "url": getattr(s, "base", "https://archive.org/details/magazine_rack"), "on": n in on,
                "downloads": download.can_download(n), "n": listed.get(n, (0, None))[0],
                "read_at": listed.get(n, (0, None))[1]} for n, s in source_search.SOURCES.items()]
    return render(request, "settings.html", scan=_scan, last=last, outside=outside,
                  languages=list(languages.KNOWN), base_languages=languages.BASE, wanted=languages.enabled(con()),
                  auto_delete=languages.auto_delete(con()), keep_days=trash.KEEP_DAYS)


@app.post("/settings/languages")
async def save_languages(request: Request):
    form = await request.form()
    languages.enable(con(), form.getlist("language"))
    db.set_setting(con(), "auto_delete_languages", bool(form.get("auto_delete")))
    return RedirectResponse("/settings#languages", status_code=303)


@app.post("/settings/sources")
async def save_sources(request: Request):
    form = await request.form()
    sources.switch(con(), set(form.getlist("on")), list(source_search.SOURCES))
    return RedirectResponse("/settings#sources", status_code=303)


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


# OPDS catalog (imports this module, so registered last)
from . import opds  # noqa: E402
app.include_router(opds.router)
