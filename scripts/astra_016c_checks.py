from astra_016c_motion import *
from astra_016c_report import score
L.frozen()
d=json.loads((OUT/'probes.json').read_text())
by={tuple(x['key']):x for x in E.lines(RUN/'cohort.jsonl')}
assert len(d)==1020
for r in d:
    assert by[tuple(r['key'])]['part']==r['part']!='val'
    assert r['words']==by[tuple(r['key'])]['words'][:len(r['words'])]
    assert all(0<=n<=4 for n in r['motion'])
for k in ['fit','dev']:
    a=np.load(OUT/(k+'_probe.npz'))
    assert all(by[tuple(x)]['part']==k for x in a['keys'])
    assert np.isfinite(a['x']).all()
p=np.load(OUT/'movement.npz')
types=E.load_types()
for s in E.lines(OUT/'original.jsonl'):
    assert score(s,p,types)==score({'tokens':s['tokens']},p,types)
for name in ['physics','context']:
    p,c,v,meta=M.load(OUT/(name+'.npz'))
    assert meta['epochs']==3
    assert all(np.isfinite(x).all() for x in p.values())
    for row in E.lines(OUT/(name+'.jsonl')):
        assert not set(row['tokens']).intersection(v.words[-12:])
print('Hashes, splits, causal input, finite weights, hidden-label isolation and ranking checks passed')
