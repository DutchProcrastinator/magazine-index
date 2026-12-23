# Usage: del_scans.py list.tsv [--apply]. Columns: id, size, delete_path, keep_path, ... (LXC paths).
# LOG_ROOT (env): library root as written in sort-deletes.tsv, the full path of ~/mnt/6tb on the PC.
import os, sys, csv
SRC, DST, LOGP = '/srv/storage/6tb', '/media/External-6TB', os.environ['LOG_ROOT']
apply = '--apply' in sys.argv
log = open(DST + '/! Magazines/sort-deletes.tsv', 'a') if apply else None
ok = bad = 0
for row in csv.reader(open(sys.argv[1]), delimiter='\t'):
    d, keep = row[2].replace(SRC, DST, 1), row[3].replace(SRC, DST, 1)
    if not (os.path.isfile(d) and os.path.isfile(keep) and os.path.getsize(d) == int(row[1]) and d != keep):
        print('SKIP', d, os.path.isfile(keep)); bad += 1; continue
    ok += 1
    if apply:
        os.remove(d); log.write(d.replace(DST, LOGP, 1) + '\n'); log.flush()
print('ok', ok, 'bad', bad, 'applied' if apply else 'dry run')
