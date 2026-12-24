"""Item metadata layers, editing, collection gaps and date derivation.

Each item field has up to three sources, applied in this order of precedence:
  1. manual edit (item_edit row; NULL value = explicitly empty)
  2. filename parse (parse.parse_path)
  3. suggestion from the cover (LLM, suggestion.source='cover')
The item table holds the effective values, so browsing and sorting stay simple.
apply() recomputes them; scans, reparses, edits and new suggestions call it.
"""
import datetime as dt
import json
import re

from .parse import MONTH_NAMES, MONTH_RE, MONTHS, parse_path

PARSED = ("issue", "volume", "year", "month")
EXTRA = ("kind", "cover_story", "cover_lines", "tags", "notes")
EDITABLE = PARSED + EXTRA
INTS = {"volume", "year", "month"}
KINDS = ("regular", "special", "annual", "supplement")


def norm(field, value):
    """Normalise a raw value (form text, JSON, parse output) for storage."""
    if value is None:
        return None
    if field == "cover_lines":
        if isinstance(value, str):
            value = [l.strip() for l in value.splitlines()]
        value = [str(l).strip() for l in value if str(l).strip()]
        return json.dumps(value, ensure_ascii=False) if value else None
    value = str(value).strip()
    if not value:
        return None
    if field in INTS:
        m = re.search(r"\d+", value)
        if not m:
            return None
        n = int(m.group())
        if field == "month" and not 1 <= n <= 12:
            return None
        if field == "year" and not 1950 <= n <= 2100:
            return None
        return n
    if field == "issue":
        m = re.fullmatch(r"#?\s*0*(\d+[A-Za-z]?)", value)
        return m.group(1) if m else value
    if field == "kind":
        return value.lower() if value.lower() in KINDS else None
    if field == "tags":
        return ", ".join(dict.fromkeys(t.strip() for t in value.split(",") if t.strip())) or None
    return value


def cover_values(data: dict) -> dict:
    """Map an LLM cover answer to item fields.
    Year and month only count when the printed date the model quoted backs them up:
    fine print on small covers invites made-up dates."""
    m = re.search(r"\d+", str(data.get("issue") or ""))
    printed = str(data.get("cover_date") or "")
    year, month = norm("year", data.get("year")), norm("month", data.get("month"))
    if year is None or str(year) not in printed:
        year = month = None
    pm = MONTH_RE.search(printed)
    if month is not None and (not pm or MONTHS[pm.group(1).lower()] != month):
        month = None
    return {
        "issue": str(int(m.group())) if m else None,
        "volume": norm("volume", data.get("volume")),
        "year": year,
        "month": month,
        "cover_story": norm("cover_story", data.get("cover_story")),
        "cover_lines": norm("cover_lines", data.get("cover_lines") or []),
    }


def layers(con, item_id, relpath):
    parsed = parse_path(relpath)
    manual = {r["field"]: r["value"] for r in con.execute(
        "SELECT field, value FROM item_edit WHERE item_id=?", (item_id,))}
    manual = {f: norm(f, v) for f, v in manual.items()}
    row = con.execute("SELECT data, dismissed FROM suggestion WHERE item_id=? AND source='cover'",
                      (item_id,)).fetchone()
    sugg = cover_values(json.loads(row["data"])) if row else {}
    dismissed = set(json.loads(row["dismissed"] or "[]")) if row else set()
    return parsed, manual, sugg, dismissed


def compute(parsed, manual, sugg):
    """Effective values plus the 'auto' values (what you'd get without manual edits)."""
    auto = {}
    for f in PARSED:
        pv = norm(f, getattr(parsed, f))
        auto[f] = pv if pv is not None else sugg.get(f)
    # A suggested month only makes sense for the suggested year.
    if norm("month", parsed.month) is None and auto["year"] != sugg.get("year"):
        auto["month"] = None
    for f in EXTRA:
        auto[f] = sugg.get(f)
    if parsed.kind:  # filename/folder says special/annual/supplement
        auto["kind"] = parsed.kind
    eff = {f: (manual[f] if f in manual else auto[f]) for f in EDITABLE}
    if (eff["year"], eff["month"]) == (norm("year", parsed.year), norm("month", parsed.month)):
        eff["date_label"] = parsed.date_label
    elif eff["year"]:
        eff["date_label"] = f"{MONTH_NAMES[eff['month']]} {eff['year']}" if eff["month"] else str(eff["year"])
    else:
        eff["date_label"] = None
    return eff, auto


def conflicts(eff, sugg, dismissed, series_name=None, magazine=None):
    out = []
    for f in ("issue", "year", "month"):
        if sugg.get(f) is None or eff[f] is None or f in dismissed:
            continue
        if f == "month" and eff["year"] != sugg.get("year"):
            continue
        # "7" on a July issue is the month (often the barcode's), not the number.
        if f == "issue" and eff["month"] and str(sugg[f]) == str(eff["month"]):
            continue
        if str(eff[f]) != str(sugg[f]):
            out.append(f)
    if magazine and series_name and "magazine" not in dismissed:
        a, b = (re.sub(r"[^a-z0-9]", "", re.sub(r"[&+]", " and ", x.lower())) for x in (magazine, series_name))
        if a and b and a not in b and b not in a and not re.fullmatch(r"null|none|(www)?retromags(com)?", a):
            out.append("magazine")
    return out


def apply(con, item_id) -> dict:
    """Recompute and store the effective values of one item."""
    item = con.execute("SELECT item.relpath, series.name AS series_name FROM item"
                       " JOIN series ON series.id=item.series_id WHERE item.id=?", (item_id,)).fetchone()
    parsed, manual, sugg, dismissed = layers(con, item_id, item["relpath"])
    eff, _ = compute(parsed, manual, sugg)
    cols = list(EDITABLE) + ["date_label"]
    con.execute(f"UPDATE item SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                [eff[c] for c in cols] + [item_id])
    if sugg:
        data = json.loads(con.execute("SELECT data FROM suggestion WHERE item_id=? AND source='cover'",
                                      (item_id,)).fetchone()["data"])
        # Specials, annuals and supplements carry their own titles: no title conflict for them.
        mag = data.get("magazine") if eff["kind"] in (None, "regular") else None
        c = conflicts(eff, sugg, dismissed, item["series_name"], mag)
        con.execute("UPDATE suggestion SET conflict=? WHERE item_id=? AND source='cover'",
                    (json.dumps(c) if c else None, item_id))
    return eff


def edit_state(con, item_id):
    """(effective, auto, manual) for the edit form."""
    relpath = con.execute("SELECT relpath FROM item WHERE id=?", (item_id,)).fetchone()["relpath"]
    parsed, manual, sugg, _ = layers(con, item_id, relpath)
    eff, auto = compute(parsed, manual, sugg)
    return eff, auto, manual


def set_fields(con, item_id, values: dict, *, keep_auto=True):
    """Store manual values. A value equal to the auto value removes the edit instead,
    so typing the automatic value back (or leaving a field untouched) reverts it."""
    _, auto, _ = edit_state(con, item_id)
    for f, raw in values.items():
        if f not in EDITABLE:
            continue
        v = norm(f, raw)
        if keep_auto and v == auto[f]:
            con.execute("DELETE FROM item_edit WHERE item_id=? AND field=?", (item_id, f))
        else:
            con.execute("INSERT INTO item_edit (item_id, field, value) VALUES (?,?,?)"
                        " ON CONFLICT (item_id, field) DO UPDATE SET value=excluded.value,"
                        " edited_at=datetime('now')", (item_id, f, None if v is None else str(v)))
    return apply(con, item_id)


def clear_edits(con, item_id):
    con.execute("DELETE FROM item_edit WHERE item_id=?", (item_id,))
    return apply(con, item_id)


def add_suggestion(con, item_id, source, data: dict, model=None):
    con.execute("INSERT INTO suggestion (item_id, source, data, model) VALUES (?,?,?,?)"
                " ON CONFLICT (item_id, source) DO UPDATE SET data=excluded.data, model=excluded.model,"
                " created_at=datetime('now')", (item_id, source, json.dumps(data, ensure_ascii=False), model))
    return apply(con, item_id)


def dismiss(con, item_id, field):
    row = con.execute("SELECT dismissed FROM suggestion WHERE item_id=? AND source='cover'", (item_id,)).fetchone()
    if row:
        d = set(json.loads(row["dismissed"] or "[]")) | {field}
        con.execute("UPDATE suggestion SET dismissed=? WHERE item_id=? AND source='cover'",
                    (json.dumps(sorted(d)), item_id))
        apply(con, item_id)


def accept(con, item_id, field):
    """Take the cover's value for a conflicting field as a manual edit."""
    row = con.execute("SELECT data FROM suggestion WHERE item_id=? AND source='cover'", (item_id,)).fetchone()
    if row:
        v = cover_values(json.loads(row["data"])).get(field)
        set_fields(con, item_id, {field: v}, keep_auto=False)
        if field == "year":  # the cover's month belongs with its year
            m = cover_values(json.loads(row["data"])).get("month")
            if m:
                set_fields(con, item_id, {"month": m}, keep_auto=False)


def disproved(items) -> dict[int, set]:
    """Cover-read issue numbers and years that the neighbouring issues contradict, as item id -> fields.

    items: rows of one series with id, issue, year, month, kind and sdata (cover JSON or None).
    An item counts as confirmed when its own number and date fall strictly between those of the
    issues before and after it. Then a cover value outside that range must be a misread (small
    print, or a per-volume number). Months are left alone: a whole run can be off by one."""
    def span(y, m):      # first and last month it can be
        return (y * 12 + m - 1,) * 2 if m else (y * 12, y * 12 + 11)

    at = {}
    for it in items:
        if it["kind"] in (None, "regular") and it["year"] and str(it["issue"] or "").isdigit():
            at.setdefault(int(it["issue"]), []).append(it)
    out, nums = {}, sorted(at)
    for before, n, after in zip(nums, nums[1:], nums[2:]):
        lo = max(span(x["year"], x["month"])[1] for x in at[before])
        hi = min(span(x["year"], x["month"])[0] for x in at[after])
        for it in at[n]:
            first, last = span(it["year"], it["month"])
            if not it["sdata"] or not lo < first <= last < hi:
                continue
            c = cover_values(json.loads(it["sdata"]))
            wrong = set()
            if str(c.get("issue") or "").isdigit() and not before < int(c["issue"]) < after:
                wrong.add("issue")
            if c.get("year") and c["year"] != it["year"]:
                cfirst, clast = span(c["year"], c.get("month"))
                near = cfirst - 2 <= last and clast + 2 >= first   # December/January: a month's shift, not a misread
                if (clast <= lo or cfirst >= hi) and not near:
                    wrong.add("year")
            if wrong:
                out[it["id"]] = wrong
    return out


# ---------- collection gaps ----------

def ranges(nums):
    out, start, prev = [], None, None
    for n in sorted(nums):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append((start, prev))
            start = prev = n
    if start is not None:
        out.append((start, prev))
    return ", ".join(f"{a}" if a == b else f"{a}–{b}" for a, b in out)


def series_gaps(items):
    """items: rows with issue, volume, year, kind. Returns a summary dict."""
    nums = {}
    no_issue = unknown_year = 0
    for it in items:
        if it["kind"] in ("special", "annual", "supplement"):
            continue
        if not it["year"]:
            unknown_year += 1
        if it["issue"] and it["issue"].isdigit():
            nums.setdefault(int(it["issue"]), []).append(it)
        else:
            no_issue += 1
    if not nums:
        return {"have": 0, "first": None, "last": None, "missing": [], "missing_text": "",
                "dupes": [], "no_issue": no_issue, "unknown_year": unknown_year}
    lo, hi = min(nums), max(nums)
    missing = [n for n in range(lo, hi + 1) if n not in nums]
    # Same number in different volumes is normal (numbering restarts), not a dupe.
    dupes = [n for n, its in sorted(nums.items()) if len(its) > len({i["volume"] for i in its})]
    return {"have": len(nums), "first": lo, "last": hi, "missing": missing, "missing_text": ranges(missing),
            "dupes": dupes, "no_issue": no_issue, "unknown_year": unknown_year}


# ---------- dates from issue numbers ----------

def derive_dates(items, anchor_issue, anchor_year, anchor_month, per_year, first=None, last=None):
    """Spread issues over time from one known issue: (item, year, month) per numbered item.
    per_year: issues per year (12 monthly, 13 four-weekly, 6 bimonthly, ...)."""
    base = dt.date(anchor_year, anchor_month, 15)
    step = 365.2425 / per_year
    out = []
    for it in items:
        if not (it["issue"] and it["issue"].isdigit()):
            continue
        n = int(it["issue"])
        if (first is not None and n < first) or (last is not None and n > last):
            continue
        d = base + dt.timedelta(days=round((n - anchor_issue) * step))
        out.append((it, d.year, d.month))
    return out
