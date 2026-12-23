# Usage: del_ident.py list.tsv [--apply]. Columns: hash, id, lib, size, delete_path, keep_path (LXC paths).
# LOG_ROOT (env): library root as written in sort-deletes.tsv, the full path of ~/mnt/6tb on the PC.
import os, sys, csv
SRC, DST, LOGP = '/srv/storage/6tb', '/media/External-6TB', os.environ['LOG_ROOT']
apply = '--apply' in sys.argv
log = open(DST + '/! Magazines/sort-deletes.tsv', 'a') if apply else None
def chunks(p, size, n=16, k=65536):
    with open(p, 'rb') as f:
        out = []
        for i in range(n):
            f.seek(max(0, (size - k) * i // (n - 1))); out.append(f.read(k))
        return out
ok = bad = 0
for h, iid, lib, size, d, keep in csv.reader(open(sys.argv[1]), delimiter='\t'):
    d, keep, size = d.replace(SRC, DST, 1), keep.replace(SRC, DST, 1), int(size)
    try:
        same = os.path.getsize(d) == os.path.getsize(keep) == size and chunks(d, size) == chunks(keep, size)
    except OSError as e:
        print('ERR', e); bad += 1; continue
    if not same:
        print('DIFF', d); bad += 1; continue
    ok += 1
    if apply:
        os.remove(d); log.write(d.replace(DST, LOGP, 1) + '\n'); log.flush()
print('ok', ok, 'bad', bad, 'applied' if apply else 'dry run')
