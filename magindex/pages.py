"""Page access for CBZ/CBR/CB7/PDF: page lists, page images, cover thumbnails.

- zip: entries read directly with zipfile.
- rar/7z: libarchive; reading a page extracts the whole archive once into the
  page cache (RAR is sequential, so random access per page would be slow).
- pdf: pages rendered with pypdfium2 to JPEG and cached.
"""
import io
import json
import mimetypes
import os
import shutil
import threading
import time
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from . import epub
from .db import CACHE_DIR
from .parse import natural_key

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".avif", ".jxl", ".jp2", ".j2k"}
# Browsers can't show these: converted to JPEG when served.
CONVERT_EXTS = {".jp2", ".j2k"}
THUMB_WIDTH = 360
PDF_WIDTH = 1800
RAW_CACHE_MAX = int(os.environ.get("MAGINDEX_RAW_CACHE_MB", "6000")) * 1024 * 1024
PDF_CACHE_MAX = int(os.environ.get("MAGINDEX_PDF_CACHE_MB", "3000")) * 1024 * 1024

_locks = defaultdict(threading.Lock)
_pdf_lock = threading.Lock()  # pdfium is not thread-safe
_urgent = 0                   # reader requests waiting for pdfium; covers yield to them
_urgent_lock = threading.Lock()


@contextmanager
def _pdfium(urgent: bool):
    """Serialise pdfium use; urgent (reader) callers go before cover rendering."""
    global _urgent
    if urgent:
        with _urgent_lock:
            _urgent += 1
        try:
            _pdf_lock.acquire()
        finally:
            with _urgent_lock:
                _urgent -= 1
    else:
        while True:
            _pdf_lock.acquire()
            if _urgent == 0:
                break
            _pdf_lock.release()
            time.sleep(0.05)
    try:
        yield
    finally:
        _pdf_lock.release()


class PageError(Exception):
    pass


def sniff(path: str) -> str:
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"PK"):
        return "epub" if path.lower().endswith(".epub") else "zip"
    if head.startswith(b"Rar!"):
        return "rar"
    if head.startswith(b"7z\xbc\xaf"):
        return "7z"
    if head.startswith(b"%PDF"):
        return "pdf"
    ext = os.path.splitext(path)[1].lower()
    return {".cbz": "zip", ".zip": "zip", ".cbr": "rar", ".rar": "rar", ".cb7": "7z", ".pdf": "pdf"}.get(ext, "zip")


def is_page(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return (os.path.splitext(name)[1].lower() in IMAGE_EXTS and not base.startswith(".")
            and "__MACOSX" not in name)


def _mime(name: str) -> str:
    return mimetypes.guess_type(name)[0] or "image/jpeg"


# ---------- page lists ----------

def _zip_pages(path):
    with zipfile.ZipFile(path) as z:
        return sorted((n for n in z.namelist() if is_page(n)), key=natural_key)


def _libarchive_scan(path):
    """One streaming pass: all page names + bytes of the naturally-first page."""
    import libarchive
    names, best, best_data = [], None, None
    with libarchive.file_reader(path) as arc:
        for entry in arc:
            name = entry.pathname
            if not entry.isfile or not is_page(name):
                continue
            names.append(name)
            if best is None or natural_key(name) < natural_key(best):
                best, best_data = name, b"".join(entry.get_blocks())
    return sorted(names, key=natural_key), best_data


def _pdf_count(path, urgent=True):
    import pypdfium2 as pdfium
    with _pdfium(urgent):
        doc = pdfium.PdfDocument(path)
        try:
            return len(doc)
        finally:
            doc.close()


def ensure_pages(con, item, path, urgent=True) -> dict:
    """Fill format/pages/page_count for an item row if unknown. Returns updated dict."""
    item = dict(item)
    if item["page_count"] is not None and item["format"]:
        return item
    fmt = sniff(path)
    pages = None
    try:
        if fmt == "zip":
            pages = _zip_pages(path)
            count = len(pages)
        elif fmt == "epub":
            with epub.Book(path) as book:
                pages = book.chapters()
            count = len(pages)
        elif fmt in ("rar", "7z"):
            pages, cover = _libarchive_scan(path)
            count = len(pages)
            if cover:
                img = _thumb_image(cover)
                if not is_filler(img):  # else get_thumb looks further
                    _write_thumb(item["id"], img)
        else:
            count = _pdf_count(path, urgent)
    except Exception as e:  # corrupt archive, unsupported RAR5 variant, ...
        raise PageError(f"cannot read {fmt} file: {e}") from e
    con.execute("UPDATE item SET format=?, pages=?, page_count=? WHERE id=?",
                (fmt, json.dumps(pages) if pages is not None else None, count, item["id"]))
    con.commit()
    item.update(format=fmt, pages=json.dumps(pages) if pages is not None else None, page_count=count)
    return item


# ---------- single pages ----------

def _prune(dirpath: Path, max_bytes: int, keep: Path):
    """Drop least-recently-used item dirs under dirpath until under max_bytes."""
    if not dirpath.exists():
        return
    entries = []
    total = 0
    for d in dirpath.iterdir():
        size = sum(f.stat().st_size for f in d.iterdir()) if d.is_dir() else 0
        entries.append((d.stat().st_mtime, size, d))
        total += size
    for _, size, d in sorted(entries):
        if total <= max_bytes:
            break
        if d != keep and d.name not in {str(k) for k in _extractions}:
            shutil.rmtree(d, ignore_errors=True)
            total -= size


_extractions: dict[int, threading.Thread] = {}


def _extract_worker(item_id, path, pages, dest: Path):
    import libarchive
    tmp = dest / ".partial"
    try:
        index = {n: i for i, n in enumerate(pages)}
        with libarchive.file_reader(path) as arc:
            for entry in arc:
                i = index.get(entry.pathname)
                if i is None or not entry.isfile:
                    continue
                ext = os.path.splitext(entry.pathname)[1].lower()
                with open(tmp, "wb") as f:
                    for block in entry.get_blocks():
                        f.write(block)
                tmp.rename(dest / f"{i:05d}{ext}")  # appear atomically
        (dest / ".complete").touch()
    except Exception as e:
        (dest / ".failed").write_text(repr(e))
    finally:
        _extractions.pop(item_id, None)
    _prune(CACHE_DIR / "raw", RAW_CACHE_MAX, dest)


def _archive_page(item, path, pages, n, timeout=180) -> Path:
    """Page n of a rar/7z, extracting the archive in the background (in archive order)."""
    dest = CACHE_DIR / "raw" / str(item["id"])
    out = dest / f"{n:05d}{os.path.splitext(pages[n])[1].lower()}"
    if out.exists():
        os.utime(dest)
        return out
    with _locks[("raw", item["id"])]:
        if not (dest / ".complete").exists() and item["id"] not in _extractions:
            shutil.rmtree(dest, ignore_errors=True)
            dest.mkdir(parents=True)
            t = threading.Thread(target=_extract_worker, args=(item["id"], path, pages, dest), daemon=True)
            _extractions[item["id"]] = t
            t.start()
    deadline = time.time() + timeout
    while not out.exists():
        if (dest / ".complete").exists() or (dest / ".failed").exists() or time.time() > deadline:
            raise PageError(f"page {n + 1} not available")
        time.sleep(0.1)
    return out


def _render_pdf(item, path, n, width=PDF_WIDTH, urgent=True) -> Path:
    import pypdfium2 as pdfium
    dest = CACHE_DIR / "pdf" / str(item["id"])
    out = dest / f"{n:05d}-{width}.jpg"
    if out.exists():
        return out
    dest.mkdir(parents=True, exist_ok=True)
    with _pdfium(urgent):
        doc = pdfium.PdfDocument(path)
        try:
            page = doc[n]
            w = page.get_width()
            img = page.render(scale=width / w if w else 2).to_pil()
            page.close()
        finally:
            doc.close()
    tmp = out.with_suffix(".tmp")
    img.convert("RGB").save(tmp, "JPEG", quality=85)
    tmp.rename(out)
    if width == PDF_WIDTH:
        _prune(CACHE_DIR / "pdf", PDF_CACHE_MAX, dest)
    return out


_warm_gen = {"n": 0, "item": None}


def warm(item, path, start=0):
    """Prepare a whole issue in the background when the reader opens it: PDFs are rendered page by
    page from `start` on (low pdfium priority, so page requests go first), rar/7z start their full
    extraction. Opening another issue stops the previous warm-up. zip pages are read directly."""
    fmt, n = item["format"], item["page_count"] or 0
    if fmt in ("rar", "7z") and n:
        dest = CACHE_DIR / "raw" / str(item["id"])
        with _locks[("raw", item["id"])]:
            if not (dest / ".complete").exists() and item["id"] not in _extractions:
                shutil.rmtree(dest, ignore_errors=True)
                dest.mkdir(parents=True)
                t = threading.Thread(target=_extract_worker, args=(item["id"], path, json.loads(item["pages"]), dest),
                                     daemon=True)
                _extractions[item["id"]] = t
                t.start()
        return
    if fmt != "pdf" or not n or _warm_gen["item"] == item["id"]:
        return
    _warm_gen["n"] += 1
    gen = _warm_gen["n"]
    _warm_gen["item"] = item["id"]
    order = list(range(max(0, start), n)) + list(range(0, max(0, start)))

    def work():
        try:
            for i in order:
                if _warm_gen["n"] != gen:
                    return
                _render_pdf(item, path, i, urgent=False)
        except Exception as e:  # noqa: BLE001 - a warm-up failure only costs speed
            print(f"warm {item['id']}: {e!r}")
        finally:
            if _warm_gen["n"] == gen:
                _warm_gen["item"] = None

    threading.Thread(target=work, daemon=True, name=f"warm-{item['id']}").start()


def get_page(item, path, n):
    """Return (bytes_or_Path, mimetype) for 0-based page n."""
    if n < 0 or n >= (item["page_count"] or 0):
        raise PageError("page out of range")
    fmt = item["format"]
    if fmt == "epub":
        raise PageError("an EPUB has chapters, not page images")
    if fmt == "pdf":
        return _render_pdf(item, path, n), "image/jpeg"
    pages = json.loads(item["pages"])
    name = pages[n]
    if fmt == "zip":
        with zipfile.ZipFile(path) as z:
            data = z.read(name)
    else:
        data = _archive_page(item, path, pages, n)
    if os.path.splitext(name)[1].lower() in CONVERT_EXTS:
        return _to_jpeg(data), "image/jpeg"
    return data, _mime(name)


def _to_jpeg(data) -> bytes:
    from PIL import Image
    if isinstance(data, Path):
        data = data.read_bytes()
    buf = io.BytesIO()
    Image.open(io.BytesIO(data)).convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


def cover_image(con, item, path, width=1400) -> bytes:
    """Page 0 as a JPEG about `width` px wide, for high-res cover reads. Not cached; low priority.
    rar/7z: streams only up to the first page instead of extracting the archive."""
    from PIL import Image
    item = ensure_pages(con, item, path, urgent=False)
    if not item["page_count"]:
        raise PageError("no pages")
    if item["format"] == "pdf":
        import pypdfium2 as pdfium
        with _pdfium(False):
            doc = pdfium.PdfDocument(path)
            try:
                page = doc[0]
                w = page.get_width()
                img = page.render(scale=width / w if w else 2).to_pil()
                page.close()
            finally:
                doc.close()
    else:
        first = json.loads(item["pages"])[0]
        data = None
        if item["format"] == "zip":
            with zipfile.ZipFile(path) as z:
                data = z.read(first)
        else:
            cached = list((CACHE_DIR / "raw" / str(item["id"])).glob("00000.*"))
            if cached:
                data = cached[0].read_bytes()
            else:
                import libarchive
                with libarchive.file_reader(path) as arc:
                    for entry in arc:
                        if entry.pathname == first:
                            data = b"".join(entry.get_blocks())
                            break
        if data is None:
            raise PageError("first page not found")
        img = Image.open(io.BytesIO(data))
        if img.width > width:
            img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


# ---------- thumbnails ----------

def thumb_path(item_id) -> Path:
    return CACHE_DIR / "thumbs" / f"{item_id}.webp"


# dHashes of first pages that aren't covers: RetroMags credit pages (black and blue
# versions) and the Digital Storm ad that opens PC Gamer PDFs. Found by clustering all
# thumbnails; real covers are >= 11 bits away from these, matches <= 4.
FILLER_HASHES = (0xd0b2f0e8e0c0f020, 0xf0b2e0e8e0d0ecb8, 0x9414f0d460cccc17, 0x7486664c5c5ccc1c)
FILLER_MAX_BITS = 8
FILLER_SKIP = 3  # look at most this many pages further for a real cover


def _thumb_image(data: bytes):
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.draft("RGB", (THUMB_WIDTH * 2, THUMB_WIDTH * 3))
    img = img.convert("RGB")
    if img.width > THUMB_WIDTH:
        img = img.resize((THUMB_WIDTH, round(img.height * THUMB_WIDTH / img.width)), Image.LANCZOS)
    return img


def _title_card(title: str):
    """A plain cover with the title, for books without a cover picture."""
    import textwrap

    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (THUMB_WIDTH, THUMB_WIDTH * 4 // 3), "#2e323a")
    draw = ImageDraw.Draw(img)
    draw.rectangle((12, 12, img.width - 13, img.height - 13), outline="#e0a526", width=2)
    draw.multiline_text((img.width // 2, img.height // 2), textwrap.fill(title, 20), fill="#e6e6e6", anchor="mm",
                        align="center", font=ImageFont.load_default(28), spacing=8)
    return img


def dhash(img) -> int:
    px = img.convert("L").resize((9, 8)).tobytes()
    return sum(1 << i for i in range(64) if px[(i // 8) * 9 + i % 8] > px[(i // 8) * 9 + i % 8 + 1])


def is_filler(img) -> bool:
    h = dhash(img)
    return any(bin(h ^ f).count("1") <= FILLER_MAX_BITS for f in FILLER_HASHES)


def _write_thumb(item_id, img):
    out = thumb_path(item_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    img.save(tmp, "WEBP", quality=80)
    tmp.rename(out)


def forget(item_id) -> None:
    """Drop the cover and the cached pages of an item whose file was replaced."""
    thumb_path(item_id).unlink(missing_ok=True)
    for kind in ("raw", "pdf"):
        shutil.rmtree(CACHE_DIR / kind / str(item_id), ignore_errors=True)


def get_thumb(con, item, path) -> Path:
    out = thumb_path(item["id"])
    if out.exists():
        return out
    with _locks[("thumb", item["id"])]:
        if out.exists():
            return out
        item = ensure_pages(con, item, path, urgent=False)
        if out.exists():  # rar/7z scan writes the thumb as a side effect
            return out
        if item["page_count"] == 0:
            raise PageError("no pages")
        if item["format"] == "epub":
            with epub.Book(path) as book:
                data = book.cover()
            _write_thumb(item["id"], _thumb_image(data) if data else _title_card(item["title"]))
            return out
        for n in range(min(item["page_count"], FILLER_SKIP + 1)):
            if item["format"] == "pdf":
                data = _render_pdf(item, path, n, width=THUMB_WIDTH * 2, urgent=False).read_bytes()
            else:
                data, _ = get_page(item, path, n)
                if isinstance(data, Path):
                    data = data.read_bytes()
            img = _thumb_image(data)
            if n == 0:
                first = img
            if not is_filler(img):
                break
        else:
            img = first  # nothing better found: keep page 0
        _write_thumb(item["id"], img)
    return out
