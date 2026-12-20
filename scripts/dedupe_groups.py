import csv, collections, sys, json
rows = [dict(zip('id ser issue vol year month size pages fmt rel'.split(), r)) for r in csv.reader(open('/tmp/dedupe/cand.tsv'), delimiter='\t')]
g = collections.defaultdict(list)
for r in rows: g[(r['ser'], r['issue'], r['vol'])].append(r)
EXCL = ('SCROLL', 'Dreamcast Magazine')
groups = []
for k, rs in g.items():
    if k[0] in EXCL: continue
    rs = [r for r in rs if r['fmt'] and int(r['pages'] or 0) > 0]   # skip unreadable (GamePro 073 .zip)
    # cluster by year/month: same year and month within 1 (or unknown)
    used = set()
    for a in rs:
        if a['id'] in used: continue
        cl = [a]
        for b in rs:
            if b is a or b['id'] in used: continue
            if a['year'] == b['year'] and (not a['month'] or not b['month'] or abs(int(a['month']) - int(b['month'])) <= 1):
                cl.append(b)
        if len(cl) > 1:
            used |= {c['id'] for c in cl}; groups.append(cl)
json.dump(groups, open('/tmp/dedupe/groups.json', 'w'))
print(len(groups), 'groups', sum(len(c) for c in groups), 'files')
for c in groups:
    if c[0]['ser'] not in ('GamePro','Electronic Gaming Monthly','PC Gamer USA','PC Zone','Computer Gaming World','EDGE'):
        print(' | '.join(x['rel'].split('/')[-1] for x in c))
