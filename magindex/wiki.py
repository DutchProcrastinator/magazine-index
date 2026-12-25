"""Series metadata from Wikipedia: search candidates, then fill empty series fields
from the chosen article's summary and infobox (English or Dutch Wikipedia)."""
import json
import re
import urllib.parse
import urllib.request

UA = "magazine-index/0.1 (personal magazine library)"
# infobox key -> series field, for English and Dutch magazine infoboxes
KEYS = {
    "publisher": "publisher", "company": "publisher", "uitgeverij": "publisher", "uitgever": "publisher",
    "country": "country", "landen": "country", "land": "country",
    "frequency": "frequency", "frequentie": "frequency", "verschijning": "frequency",
    "firstdate": "first", "first_issue": "first", "founded": "first", "eerste editie": "first",
    "finaldate": "last", "final_issue": "last", "final_date": "last", "laatste editie": "last",
}


LANGS = ("en", "nl")


def _get(lang, params):
    if lang not in LANGS:   # it becomes part of the host name
        raise ValueError(f"no such Wikipedia: {lang}")
    url = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({**params, "format": "json",
                                                                              "formatversion": 2})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=15) as r:
        return json.load(r)


def search(name, lang="en", limit=5):
    word = "tijdschrift" if lang == "nl" else "magazine"
    res = _get(lang, {"action": "query", "list": "search", "srsearch": f"{name} {word}", "srlimit": limit})
    return [{"title": h["title"], "snippet": re.sub(r"<[^>]+>", "", h.get("snippet", ""))}
            for h in res["query"]["search"]]


MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def _date(m):
    parts = [p.strip() for p in m.group(1).split("|") if "=" not in p and p.strip()]
    if len(parts) >= 2 and parts[1].isdigit() and 1 <= int(parts[1]) <= 12:
        return f"{MONTHS[int(parts[1])]} {parts[0]}"
    return parts[0] if parts else ""


def clean(v):
    v = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", v, flags=re.S)
    v = re.sub(r"<br\s*/?>", "; ", v)
    v = re.sub(r"<[^>]+>", "", v)
    # date templates like {{start date|1993|7}} -> "1993 7"
    v = re.sub(r"\{\{(?:start|end)[ _]date(?: and age)?\|([^}]*)\}\}", _date, v, flags=re.I)
    v = re.sub(r"\{\{(?:plainlist|ubl|unbulleted list|flatlist)\|?", "", v, flags=re.I)
    v = re.sub(r"\{\{[^{}]*\}\}", "", v)
    v = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", v)
    v = v.replace("}}", "").replace("'''", "").replace("''", "")
    v = re.sub(r"\s*\n\s*\*\s*", "; ", v)
    return re.sub(r"\s+", " ", v).strip(" ;,")


def infobox(wikitext):
    m = re.search(r"\{\{\s*Infobox", wikitext, re.I)
    if not m:
        return {}
    # take the balanced {{...}} block
    depth, i = 0, m.start()
    while i < len(wikitext):
        if wikitext.startswith("{{", i):
            depth, i = depth + 1, i + 2
        elif wikitext.startswith("}}", i):
            depth, i = depth - 1, i + 2
            if depth == 0:
                break
        else:
            i += 1
    out = {}
    for line in re.split(r"\n\s*\|", wikitext[m.start():i]):
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        field = KEYS.get(k.strip().lower())
        v = clean(v)
        if field and v and field not in out:
            out[field] = v
    return out


def fetch(title, lang="en"):
    """Series fields from one article."""
    page = _get(lang, {"action": "query", "prop": "extracts|info", "exintro": 1, "explaintext": 1,
                       "inprop": "url", "redirects": 1, "titles": title})["query"]["pages"][0]
    text = _get(lang, {"action": "parse", "page": page["title"], "prop": "wikitext",
                       "redirects": 1})["parse"]["wikitext"]
    box = infobox(text)
    run = None
    if box.get("first"):
        run = f"{box['first']} – {box.get('last', '')}".strip()
    extract = (page.get("extract") or "").strip()
    return {"description": extract[:1500] or None, "url": page.get("fullurl"), "publisher": box.get("publisher"),
            "country": box.get("country"), "frequency": box.get("frequency"), "run": run}
