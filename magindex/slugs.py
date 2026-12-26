"""Names in the addresses of series: /series/edge. When names are the same, the one with the most issues has the plain
name, the others are edge-2, edge-3. Worked out from the DB, not stored, so it follows new issues and names."""
import re
import unicodedata


def slugify(name: str) -> str:
    # Only the accents of Latin letters go: the marks of other scripts make other letters.
    plain = unicodedata.normalize("NFC", re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", name.lower())))
    plain = re.sub(r"['’`]", "", plain).replace("&", " and ").replace("+", " plus ")
    return re.sub(r"[\W_]+", "-", plain).strip("-") or "untitled"


def build(con) -> dict[int, str]:
    """{series id: slug}, all different."""
    groups = {}
    for sid, name in con.execute("SELECT s.id, s.name FROM series s LEFT JOIN item i ON i.series_id=s.id AND i.missing=0"
                                 " GROUP BY s.id ORDER BY COUNT(i.id) DESC, s.id"):
        groups.setdefault(slugify(name), []).append(sid)
    out = {ids[0]: slug for slug, ids in groups.items()}
    taken = set(groups)     # a magazine that is really called "Edge 2" keeps edge-2
    for slug, ids in groups.items():
        n = 2
        for sid in ids[1:]:
            while f"{slug}-{n}" in taken:
                n += 1
            out[sid] = f"{slug}-{n}"
            taken.add(out[sid])
    return out


class Slugs:
    """The slugs as one connection sees them, worked out again only after the DB changed."""

    def __init__(self, con):
        self.con, self.state = con, None

    def _fresh(self):
        state = (self.con.execute("PRAGMA data_version").fetchone()[0], self.con.total_changes)
        if state != self.state:
            self.by_id = build(self.con)
            self.by_slug = {slug: sid for sid, slug in self.by_id.items()}
            self.state = state

    def slug(self, series_id) -> str:
        self._fresh()
        return self.by_id.get(series_id, str(series_id))

    def find(self, slug: str) -> int | None:
        self._fresh()
        return self.by_slug.get(slug)
