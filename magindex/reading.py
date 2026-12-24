"""Reading state per item: last page, finished, read later. One reader, all devices (table `reading`).

`done` is set once the last pages are reached and stays set when an issue is opened again, until it is
marked unread. Times are milliseconds from the reader's clock; an older report never replaces a newer one,
so a device that was offline can hand in its progress late."""
import time

DONE_SHARE = 0.95   # the last pages are mostly ads


def now() -> int:
    return int(time.time() * 1000)


def save(con, item_id: int, page: int, total: int, pos: float = 0, at: int | None = None) -> bool:
    """Store progress (0-based page). False when the item doesn't exist or a newer report is stored."""
    item = con.execute("SELECT format FROM item WHERE id=?", (item_id,)).fetchone()
    if total < 1 or not item:
        return False
    at = min(at or now(), now())
    page, pos = max(0, min(page, total - 1)), max(0.0, min(pos, 1.0))
    # A page on screen counts as read; an EPUB chapter counts for as far as it was scrolled.
    share = (page + (pos if item["format"] == "epub" else 1)) / total
    done = share >= DONE_SHARE and (total > 1 or pos > 0)
    cur = con.execute(
        "INSERT INTO reading (item_id, page, total, pos, share, done, updated_at) VALUES (?,?,?,?,?,?,?)"
        " ON CONFLICT (item_id) DO UPDATE SET page=excluded.page, total=excluded.total, pos=excluded.pos,"
        " share=excluded.share,"
        " done=MAX(done, excluded.done), later=CASE WHEN excluded.done THEN 0 ELSE later END,"
        " updated_at=excluded.updated_at WHERE excluded.updated_at >= reading.updated_at",
        (item_id, page, total, pos, share, int(done), at))
    return cur.rowcount > 0


def mark(con, item_ids, what: str) -> None:
    """what: read | unread | later | notlater. Unread also forgets the page."""
    sql = {"read": ("done=1, later=0", 1, 0), "unread": ("done=0, page=0, pos=0, share=0", 0, 0),
           "later": ("later=1", 0, 1), "notlater": ("later=0", 0, 0)}[what]
    for i in item_ids:
        con.execute(f"INSERT INTO reading (item_id, done, later, updated_at) SELECT id, ?, ?, ? FROM item WHERE id=?"
                    f" ON CONFLICT (item_id) DO UPDATE SET {sql[0]}, updated_at=excluded.updated_at",
                    (sql[1], sql[2], now(), i))
    con.execute("DELETE FROM reading WHERE done=0 AND later=0 AND page=0 AND pos=0")


def states(con) -> dict:
    """item id -> row, for the progress bars on cards."""
    return {r["item_id"]: r for r in con.execute("SELECT * FROM reading")}


ROWS = ("SELECT item.*, series.name AS series_name, library.kind AS lib_kind, reading.page AS at_page,"
        " reading.total AS at_total, reading.updated_at AS read_at FROM reading JOIN item ON item.id=reading.item_id"
        " JOIN series ON series.id=item.series_id JOIN library ON library.id=item.library_id WHERE item.missing=0 AND ")


def shelf(con, name: str, limit: int = 200):
    where = {"now": "done=0 AND (page>0 OR pos>0)", "later": "later=1", "done": "done=1"}[name]
    return con.execute(ROWS + where + " ORDER BY reading.updated_at DESC LIMIT ?", (limit,)).fetchall()
