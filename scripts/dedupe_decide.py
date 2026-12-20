import json, csv, sys
m = {r[0]: (int(r[1]), int(r[2])) for r in csv.reader(open('/tmp/dedupe/measure.tsv'), delimiter='\t')}
out = csv.writer(open('/tmp/dedupe/scan-del.tsv', 'w'), delimiter='\t')
amb = []
for c in json.load(open('/tmp/dedupe/groups.json')):
    for x in c:
        x['w'], x['h'] = m[x['id']]; x['area'] = x['w'] * x['h']; x['pages'] = int(x['pages']); x['size'] = int(x['size'])
    maxp = max(x['pages'] for x in c)
    full = [x for x in c if x['pages'] >= .93 * maxp]
    best = max(full, key=lambda x: (x['area'], x['size']))
    # areas within 10%: prefer bigger file
    near = [x for x in full if x['area'] >= .9 * best['area']]
    best = max(near, key=lambda x: (x['pages'], x['size'] // 10**6, 'Issue' in x['rel']))
    ok = best['pages'] >= .97 * maxp
    for x in c:
        if x is best: continue
        if x['area'] > 1.6 * best['area'] or x['area'] == 0 or best['area'] == 0:
            ok = False
    if not ok:
        amb.append(c); continue
    for x in c:
        if x is not best:
            out.writerow([x['id'], x['size'], '/srv/storage/6tb/! Magazines/' + x['rel'], '/srv/storage/6tb/! Magazines/' + best['rel'],
                          f"{x['pages']}p {x['w']}x{x['h']} {x['size']//10**6}MB", f"{best['pages']}p {best['w']}x{best['h']} {best['size']//10**6}MB"])
print('AMBIGUOUS')
for c in amb:
    for x in c: print(f"  {x['pages']}p {x['w']}x{x['h']} {x['size']//10**6}MB  {x['rel']}")
    print()
