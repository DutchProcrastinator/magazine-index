"""Dump text of the first N and last M pages of PDFs listed on stdin (relpaths) as JSON lines.

Used to read printed dates and issue numbers from text layers. Run on the app host:
  python -I pdftext.py "/srv/storage/6tb/! Magazines/" 6 2 < list > out.jsonl
"""
import json, sys, pypdfium2 as p
root, first, last = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
for rel in sys.stdin.read().splitlines():
    try:
        d = p.PdfDocument(root + rel)
        n = len(d)
        idx = sorted(set(list(range(min(first, n))) + list(range(max(0, n - last), n))))
        pages = {i: d[i].get_textpage().get_text_range() for i in idx}
        print(json.dumps({"rel": rel, "n": n, "pages": pages}, ensure_ascii=False), flush=True)
        d.close()
    except Exception as e:
        print(json.dumps({"rel": rel, "err": str(e)}), flush=True)
