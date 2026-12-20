import csv, collections, re, sys
g = collections.defaultdict(list)
for r in csv.reader(open('/tmp/ident.tsv'), delimiter='\t'):
    g[r[3]].append(dict(id=r[0], lib=r[1], root=r[2], size=int(r[4]), rel=r[5]))
def score(x):
    rel, name = x['rel'], x['rel'].rsplit('/', 1)[-1]
    s = []
    s.append(x['lib'] == 'Magazines' and 'Strategy' not in rel and False)  # placeholder
    s = [
        x['lib'] != 'Guides' and any(y['lib'] == 'Guides' for y in grp),          # guides belong in Guides
        rel.startswith('Prima Guides Gathering Project 2009/'),                     # keep Calibre copy
        '/Electronic Gaming Monthly/Sega Force/' in rel,                             # keep ! English/Sega Force
        bool(re.search(r'/PC Gamer \d{4}-', rel)),                                   # keep "Issue NNN" names
        '/Electronic Gaming Monthly/' in rel and 'Supplement' in name and '/EGM Supplements/' not in rel,
        '…' in name or '.net' in name,
        bool(re.search(r' \(\d+\)\.\w+$', name)),
        '  ' in name,
        -len(name), name,
    ]
    return s
out = csv.writer(sys.stdout, delimiter='\t')
for h, grp in g.items():
    grp.sort(key=score)
    for d in grp[1:]:
        out.writerow([h, d['id'], d['lib'], d['size'], d['root'] + '/' + d['rel'], grp[0]['root'] + '/' + grp[0]['rel']])
