"""OPDS 1.2 catalog with Page Streaming Extension (PSE 1.1) for reader apps (Panels, Chunky, KyBook,
Moon+ Reader, Librera, Tachiyomi/Mihon...). Root: /opds.

- /opds                      navigation: libraries
- /opds/lib/{id}             navigation: series (magazines) or top folders (books)
- /opds/series/{id}[?dir=]   acquisition feed: issues newest first (magazines) / one folder (books),
                             100 entries per page; each entry links the file, the cover and a PSE stream
- /opds/reading/{now|later}  acquisition feed: continue reading / read later
- /opds/search?q=            acquisition feed of matching issues; /opds/search.xml is the OpenSearch description
Registered at the bottom of app.py.
"""
import os
import urllib.parse
from datetime import datetime, timezone
from xml.sax.saxutils import escape, quoteattr

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from . import app as A
from . import reading
from .parse import natural_key

router = APIRouter()
PAGE = 100
NAV = "application/atom+xml;profile=opds-catalog;kind=navigation"
ACQ = "application/atom+xml;profile=opds-catalog;kind=acquisition"
MIME = {"zip": "application/vnd.comicbook+zip", "rar": "application/vnd.comicbook-rar",
        "7z": "application/x-cb7", "pdf": "application/pdf", "epub": "application/epub+zip"}
EXT_MIME = {".cbz": MIME["zip"], ".zip": "application/zip", ".cbr": MIME["rar"], ".rar": MIME["rar"],
            ".cb7": MIME["7z"], ".pdf": MIME["pdf"], ".epub": MIME["epub"]}


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _q(s):
    return urllib.parse.quote(s, safe="")


def feed(fid, title, entries, kind=NAV, self_href="", links=()):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opds="http://opds-spec.org/2010/catalog"'
           ' xmlns:pse="http://vaemendis.net/opds-pse/ns" xmlns:dcterms="http://purl.org/dc/terms/">',
           f"<id>{escape(fid)}</id><title>{escape(title)}</title><updated>{_now()}</updated>",
           "<author><name>magazine-index</name></author>",
           f'<link rel="self" href={quoteattr(self_href)} type={quoteattr(kind)}/>',
           f'<link rel="start" href="/opds" type="{NAV}"/>',
           '<link rel="search" href="/opds/search.xml" type="application/opensearchdescription+xml"/>']
    out += [f'<link rel="{rel}" href={quoteattr(href)} type={quoteattr(typ)}/>' for rel, href, typ in links]
    out += entries
    out.append("</feed>")
    return Response("\n".join(out), media_type=kind)


def nav_entry(eid, title, href, content="", kind=NAV, cover=None):
    img = (f'<link rel="http://opds-spec.org/image" href="{A.cover_url(cover)}" type="image/webp"/>'
           f'<link rel="http://opds-spec.org/image/thumbnail" href="{A.cover_url(cover)}" type="image/webp"/>'
           if cover else "")
    return (f"<entry><title>{escape(title)}</title><id>{escape(eid)}</id><updated>{_now()}</updated>"
            f"<content type=\"text\">{escape(content)}</content>{img}"
            f'<link rel="subsection" href={quoteattr(href)} type={quoteattr(kind)}/></entry>')


def item_entry(it, label, at_page=None):
    ext = os.path.splitext(it["relpath"])[1].lower()
    mime = EXT_MIME.get(ext) or MIME.get(it["format"] or "", "application/octet-stream")
    cover = A.cover_url(it["id"])
    summary = " · ".join(x for x in (it["date_label"], it["cover_story"]) if x)
    pse = (f'<link rel="http://vaemendis.net/opds-pse/stream" type="image/jpeg" pse:count="{it["page_count"]}"'
           + (f' pse:lastRead="{at_page + 1}"' if at_page else "") +
           f' href="/page/{it["id"]}/{{pageNumber}}"/>' if it["page_count"] and it["format"] != "epub" else "")
    return (f"<entry><title>{escape(label)}</title><id>urn:magindex:item:{it['id']}</id>"
            f"<updated>{_now()}</updated>"
            + (f"<dcterms:issued>{it['year']}-{it['month'] or 1:02d}</dcterms:issued>" if it["year"] else "")
            + (f'<summary type="text">{escape(summary)}</summary>' if summary else "")
            + f'<link rel="http://opds-spec.org/image" href="{cover}" type="image/webp"/>'
            f'<link rel="http://opds-spec.org/image/thumbnail" href="{cover}" type="image/webp"/>'
            f'<link rel="http://opds-spec.org/acquisition" href="/file/{it["id"]}" type="{mime}"'
            f' length="{it["size"]}"/>{pse}</entry>')


def issue_label(series_name, it):
    if it["issue"]:
        return f"{series_name} #{it['issue']}" + (f" ({it['date_label']})" if it["date_label"] else "")
    return it["title"] if series_name.lower() in it["title"].lower() else f"{series_name}: {it['title']}"


def _paged(entries, page, base, extra=()):
    """Slice entries into pages of PAGE; returns (entries, links)."""
    links = list(extra)
    sep = "&" if "?" in base else "?"
    if page > 0:
        links.append(("previous", f"{base}{sep}page={page - 1}", ACQ))
    if (page + 1) * PAGE < len(entries):
        links.append(("next", f"{base}{sep}page={page + 1}", ACQ))
    return entries[page * PAGE:(page + 1) * PAGE], links


@router.get("/opds")
def root():
    libs = A.con().execute("SELECT l.*, (SELECT COUNT(*) FROM item WHERE library_id=l.id AND missing=0) AS n"
                           " FROM library l ORDER BY id").fetchall()
    return feed("urn:magindex:root", "magazine-index",
                [nav_entry(f"urn:magindex:lib:{l['id']}", l["name"], f"/opds/lib/{l['id']}", f"{l['n']} items")
                 for l in libs]
                + [nav_entry(f"urn:magindex:reading:{k}", name, f"/opds/reading/{k}", kind=ACQ)
                   for k, name in SHELVES.items()], self_href="/opds")


SHELVES = {"now": "Continue reading", "later": "Read later"}


@router.get("/opds/reading/{shelf}")
def reading_list(shelf: str):
    if shelf not in SHELVES:
        raise HTTPException(404)
    return feed(f"urn:magindex:reading:{shelf}", SHELVES[shelf],
                [item_entry(it, issue_label(it["series_name"], it), it["at_page"] if shelf == "now" else None)
                 for it in reading.shelf(A.con(), shelf)], ACQ, f"/opds/reading/{shelf}")


@router.get("/opds/lib/{lib_id}")
def library(lib_id: int):
    lib = A.con().execute("SELECT * FROM library WHERE id=?", (lib_id,)).fetchone()
    if not lib:
        raise HTTPException(404)
    rows = A.con().execute(f"""
        SELECT s.id, s.name, s.language, s.genres, COUNT(i.id) AS n, MIN(i.year) AS y0, MAX(i.year) AS y1,
               (SELECT id FROM item WHERE series_id=s.id AND missing=0 ORDER BY {A.LATEST_ORDER} LIMIT 1) AS cover
        FROM series s JOIN item i ON i.series_id=s.id AND i.missing=0
        WHERE s.library_id=? GROUP BY s.id ORDER BY s.language, s.name COLLATE NOCASE""", (lib_id,)).fetchall()
    entries = []
    for s in rows:
        years = f"{s['y0']}–{s['y1']}" if s["y0"] and s["y1"] != s["y0"] else str(s["y0"] or "")
        info = " · ".join(x for x in (f"{s['n']} items", years, s["language"], s["genres"]) if x)
        entries.append(nav_entry(f"urn:magindex:series:{s['id']}", s["name"], f"/opds/series/{s['id']}", info,
                                 ACQ, s["cover"]))
    return feed(f"urn:magindex:lib:{lib_id}", lib["name"], entries, self_href=f"/opds/lib/{lib_id}")


@router.get("/opds/series/{series_id}")
def series(series_id: int, dir: str = "", page: int = 0):
    s = A._series(series_id)
    lib = A.con().execute("SELECT kind FROM library WHERE id=?", (s["library_id"],)).fetchone()
    base = f"/opds/series/{series_id}" + (f"?dir={_q(dir)}" if dir else "")
    if lib["kind"] != "books":
        items = A.con().execute(f"SELECT * FROM item WHERE series_id=? AND missing=0 ORDER BY {A.SORTS['date'][2]}",
                                (series_id,)).fetchall()
        entries, links = _paged([item_entry(it, issue_label(s["name"], it)) for it in items], page, base)
        return feed(f"urn:magindex:series:{series_id}:{page}", s["name"], entries, ACQ, base, links)
    cur = [p for p in dir.split("/") if p]
    folders, files = {}, []
    for it in A.con().execute("SELECT * FROM item WHERE series_id=? AND missing=0", (series_id,)):
        f = A.item_folder(it["relpath"])
        if f[:len(cur)] != cur:
            continue
        if len(f) == len(cur):
            files.append(it)
        else:
            d = folders.setdefault(f[len(cur)], [0, None])
            d[0] += 1
            d[1] = d[1] or it["id"]
    files.sort(key=lambda it: natural_key(it["title"]))
    entries = [nav_entry(f"urn:magindex:series:{series_id}:{'/'.join(cur + [name])}", f"{name}/",
                         f"/opds/series/{series_id}?dir={_q('/'.join(cur + [name]))}", f"{n} items", ACQ, cover)
               for name, (n, cover) in sorted(folders.items(), key=lambda kv: natural_key(kv[0]))]
    entries += [item_entry(it, it["title"]) for it in files]
    entries, links = _paged(entries, page, base)
    title = s["name"] + (" / " + "/".join(cur) if cur else "")
    return feed(f"urn:magindex:series:{series_id}:{dir}:{page}", title, entries, ACQ, base, links)


@router.get("/opds/search.xml")
def opensearch():
    return Response('<?xml version="1.0" encoding="UTF-8"?>'
                    '<OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">'
                    "<ShortName>magazine-index</ShortName><Description>Search magazines and books</Description>"
                    f'<Url type="{ACQ}" template="/opds/search?q={{searchTerms}}"/></OpenSearchDescription>',
                    media_type="application/opensearchdescription+xml")


@router.get("/opds/search")
def search(q: str = "", page: int = 0):
    rows = []
    if q.strip():
        like = "%" + "%".join(q.split()) + "%"
        rows = A.con().execute(
            f"SELECT item.*, series.name AS series_name FROM item JOIN series ON series.id=item.series_id"
            f" WHERE item.missing=0 AND (item.title LIKE ? OR series.name LIKE ? OR item.cover_story LIKE ?"
            f" OR item.tags LIKE ? OR series.genres LIKE ?)"
            f" ORDER BY series.name COLLATE NOCASE, {A.ITEM_ORDER} LIMIT 1000", (like,) * 5).fetchall()
    entries, links = _paged([item_entry(it, issue_label(it["series_name"], it)) for it in rows], page,
                            f"/opds/search?q={_q(q)}")
    return feed(f"urn:magindex:search:{q}:{page}", f"Search: {q}", entries, ACQ, f"/opds/search?q={_q(q)}", links)


@router.get("/file/{item_id}")
def download(item_id: int):
    """The original file (OPDS acquisition link and a download link on the issue page)."""
    item = A.item_or_404(item_id)
    path = A.item_path(item)
    ext = os.path.splitext(path)[1].lower()
    return FileResponse(path, media_type=EXT_MIME.get(ext, "application/octet-stream"),
                        filename=os.path.basename(path))
