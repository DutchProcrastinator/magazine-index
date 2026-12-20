# Run on LXC 305 with the app venv. Prints id<TAB>width<TAB>height of a page ~40% into each file.
import json, sys, zipfile, io, re
from PIL import Image
import libarchive, pypdfium2 as pdfium
ROOT = '/srv/storage/6tb/! Magazines/'
IMG = re.compile(r'\.(jpe?g|png|gif|webp|bmp|tiff?|jp2|j2k)$', re.I)
def zipsize(p):
    with zipfile.ZipFile(p) as z:
        names = sorted(n for n in z.namelist() if IMG.search(n) and '__MACOSX' not in n)
        with z.open(names[int(len(names) * .4)]) as f:
            return Image.open(io.BytesIO(f.read())).size
def rarsize(p, n):
    target = int(n * .4); i = 0
    with libarchive.file_reader(p) as a:
        for e in a:
            if not e.isfile or not IMG.search(e.pathname): continue
            if i == target:
                return Image.open(io.BytesIO(b''.join(e.get_blocks()))).size
            i += 1
def pdfsize(p):
    doc = pdfium.PdfDocument(p)
    page = doc[int(len(doc) * .4)]
    best = (0, 0)
    for o in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        w, h = o.get_px_size()
        if w * h > best[0] * best[1]: best = (w, h)
    return best
for c in json.load(open(sys.argv[1])):
    for x in c:
        p = ROOT + x['rel']
        try:
            sz = zipsize(p) if x['fmt'] == 'zip' else pdfsize(p) if x['fmt'] == 'pdf' else rarsize(p, int(x['pages']))
        except Exception as e:
            sz = None; print(x['id'], 'ERR', repr(e)[:100], file=sys.stderr)
        print(x['id'], *(sz or (0, 0)), sep='\t', flush=True)
