"""EPUB access: chapters in reading order, table of contents, cover, files and plain text.

A chapter (spine document) takes the place of a page elsewhere in the app: item.pages lists the
chapter files and item.page_count counts them. The files keep their paths inside the book
(/epub/{item}/{path}), so links to pictures, styles and fonts work as they are.
"""
import html
import html.entities
import mimetypes
import posixpath
import re
import urllib.parse
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

CHAPTER_EXTS = (".xhtml", ".html", ".htm", ".xml")
MIME = {".xhtml": "application/xhtml+xml", ".html": "text/html", ".htm": "text/html", ".css": "text/css",
        ".ttf": "font/ttf", ".otf": "font/otf", ".svg": "image/svg+xml", ".webp": "image/webp"}
# Books can hold scripts and point to other sites; neither is needed to read them.
CSP = ("default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:;"
       " media-src 'self'; form-action 'none'; base-uri 'none'")


def _xml(data: bytes):
    return ElementTree.fromstring(data)


def _local(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _all(root, name):
    return [e for e in root.iter() if _local(e) == name]


def _join(base: str, href: str) -> str:
    """Path inside the book of a link in the file `base`, without the #fragment."""
    href = urllib.parse.unquote(href.split("#", 1)[0])
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), href)) if href else base


class Book:
    def __init__(self, path: str):
        self.zip = zipfile.ZipFile(path)
        try:
            self._names = {n.lower(): n for n in self.zip.namelist()}
            root = _all(_xml(self.read("META-INF/container.xml")), "rootfile")[0]
            self.opf = urllib.parse.unquote(root.get("full-path"))
            self.package = _xml(self.read(self.opf))
        except (KeyError, IndexError, TypeError, ElementTree.ParseError) as e:
            self.zip.close()
            raise ValueError(f"not a readable EPUB: {e}") from e
        self.manifest = {i.get("id"): i for i in _all(self.package, "item") if i.get("href")}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.zip.close()

    def name(self, path: str) -> str:
        """The name in the zip; some books differ from their own links in upper and lower case."""
        return self._names[path.lower()]

    def read(self, path: str) -> bytes:
        return self.zip.read(self.name(path))

    def href(self, item) -> str:
        return _join(self.opf, item.get("href"))

    def chapters(self) -> list[str]:
        out = []
        for ref in _all(self.package, "itemref"):
            item = self.manifest.get(ref.get("idref"))
            if item is not None and self.href(item).lower() in self._names:
                out.append(self.name(self.href(item)))
        return list(dict.fromkeys(out))

    def toc(self) -> list[dict]:
        """[{'label', 'chapter' (index), 'frag', 'level'}] from the EPUB 3 nav or the NCX; [] without one."""
        chapters = {c: i for i, c in enumerate(self.chapters())}
        try:
            entries = self._nav() or self._ncx()
        except (KeyError, ElementTree.ParseError):
            return []
        out = []
        for label, base, href, level in entries:
            try:
                n = chapters.get(self.name(_join(base, href)))
            except KeyError:
                continue
            if n is not None and label:
                out.append({"label": label, "chapter": n, "level": level,
                            "frag": urllib.parse.unquote(href.partition("#")[2])})
        return out

    def _nav(self):
        item = next((i for i in self.manifest.values() if "nav" in (i.get("properties") or "").split()), None)
        if item is None:
            return []
        base, out = self.href(item), []
        root = _xml(_numeric(self.read(base)).encode())
        navs = _all(root, "nav")
        nav = next((n for n in navs if any(k.endswith("type") and v == "toc" for k, v in n.attrib.items())),
                   navs[0] if navs else None)

        def walk(el, level):
            for c in el:
                if _local(c) == "a" and c.get("href"):
                    out.append((" ".join("".join(c.itertext()).split()), base, c.get("href"), level))
                walk(c, level + (_local(c) == "ol"))
        if nav is not None:
            walk(nav, -1)
        return out

    def _ncx(self):
        item = next((i for i in self.manifest.values() if i.get("media-type") == "application/x-dtbncx+xml"
                     or i.get("href").lower().endswith(".ncx")), None)
        if item is None:
            return []
        base, out = self.href(item), []

        def walk(el, level):
            for p in (c for c in el if _local(c) == "navPoint"):
                label = next((" ".join("".join(c.itertext()).split()) for c in p if _local(c) == "navLabel"), "")
                src = next((c.get("src") for c in p if _local(c) == "content"), None)
                if src:
                    out.append((label, base, src, level))
                walk(p, level + 1)
        for m in _all(_xml(self.read(base)), "navMap"):
            walk(m, 0)
        return out

    def cover(self) -> bytes | None:
        """The cover picture: as declared, else from the first chapters. Logos and rules don't count."""
        import io

        from PIL import Image
        for data in self._pictures():
            try:
                w, h = Image.open(io.BytesIO(data)).size
            except OSError:
                continue
            if w >= 200 and h >= w * 0.8:
                return data
        return None

    def _pictures(self):
        meta = next((m.get("content") for m in _all(self.package, "meta") if m.get("name") == "cover"), None)
        declared = [self.manifest.get(meta)] + [i for i in self.manifest.values()
                                                if "cover-image" in (i.get("properties") or "").split()]
        pages = [_join(self.opf, r.get("href")) for r in _all(self.package, "reference")
                 if r.get("type") == "cover" and r.get("href")] + self.chapters()[:3]
        for path in [self.href(i) for i in declared if i is not None] + pages:
            try:
                if not path.lower().endswith(CHAPTER_EXTS):
                    yield self.read(path)
                    continue
                m = re.search(r"<(?:img|image)\b[^>]*?(?:src|href)\s*=\s*[\"']([^\"']+)", _text(self.read(path)), re.I)
                if m:
                    yield self.read(_join(path, html.unescape(m.group(1))))
            except KeyError:
                continue

    def file(self, path: str) -> tuple[bytes, str]:
        """(content, mime type) of one file. Chapters go out as XHTML when they are well-formed: read as HTML,
        an empty <title/> or <a id="x"/> would swallow the text after it."""
        path = self.name(path)
        data, ext = self.read(path), posixpath.splitext(path)[1].lower()
        if ext not in CHAPTER_EXTS:
            return data, MIME.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        text = _numeric(data)
        try:
            if _local(_xml(text.encode())) == "html":
                return text.encode(), "application/xhtml+xml; charset=utf-8"
        except ElementTree.ParseError:
            pass
        return text.encode(), "text/html; charset=utf-8"

    def text(self, path: str) -> str:
        p = _Text()
        p.feed(_text(self.read(path)))
        p.close()
        lines = (" ".join(line.split()) for line in "".join(p.out).splitlines())
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _text(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    m = re.search(rb"(?:encoding|charset)\s*=\s*[\"']?([\w-]+)", data[:1000])
    try:
        return data.decode(m.group(1).decode() if m else "utf-8-sig")
    except (LookupError, UnicodeDecodeError):
        return data.decode("cp1252", "replace")


def _numeric(data: bytes) -> str:
    """As text without an encoding declaration, with &nbsp; and the like as numbers, which XML knows without a DTD."""
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", _text(data).lstrip("\ufeff"))

    def number(m):
        c = html.entities.html5.get(m.group(1) + ";")
        return m.group() if c is None or m.group(1) in ("amp", "lt", "gt", "quot", "apos") else "".join(
            f"&#{ord(x)};" for x in c)
    return re.sub(r"&(\w+);", number, text)


class _Text(HTMLParser):
    BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "section", "hr"}
    SKIP = {"script", "style", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip = tag
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_startendtag(self, tag, attrs):   # <title/> has no text to skip
        if tag in self.BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data.replace("\n", " "))
