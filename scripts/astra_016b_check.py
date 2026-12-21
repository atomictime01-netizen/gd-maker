"""Verify trial pairing and draw before/after examples from recorded model outputs."""
from astra_016b import OUT, L, E, M, CS, cut
import cube_struct_lm_report as R

def check():
    data={(r['arm'],r['i'],r['attempt']):r for r in E.lines(OUT/'rows.jsonl')}
    assert len(data)==96
    examples=[]
    for i in range(12):
        for k in range(4):
            a,b=data['retry',i,k],data['guided',i,k]
            assert a['key']==b['key'] and a['tokens'][:M.HEADER]==b['tokens'][:M.HEADER]
            assert a['result']['supplied_by_code']==b['result']['supplied_by_code']==0
            if b['given']==M.HEADER:
                assert a['tokens']==b['tokens']
                continue
            prev=data['guided',i,k-1]
            assert prev['result']['search']=='no_route'
            assert b['tokens'][:b['given']]==prev['tokens'][:b['given']]
            assert b['tokens'][b['given']].startswith(('O:','S:','END'))
            examples.append((b['platform'],L.good(b['result']),i,k,prev,b))
    types=E.load_types()
    items=[]
    seen=set()
    for _,_,i,k,prev,b in sorted(examples,reverse=True):
        if i in seen: continue
        seen.add(i)
        if len(seen)>3:break
        for label,rec in [('Before',prev),('Resampled',b)]:
            r=rec['result']
            s=CS.render(rec['tokens'],types,CS.CHOSEN) if r['valid'] else None
            label=f"Request {i+1} / {label} / "+R.verdict(r)
            items.append((label,s,R.replay(s,r) if s else None,L.good(r)))
    print(len(examples),'resampled continuations, all pairing checks passed')
    R.panels(items,'Normal Cube   /   Model-generated continuations','Selected examples, successful continuations first. Green shows the simulator route. Object shapes are simplified.',OUT/'comparison.png')
    import json
    detail=json.loads((OUT/'summary.json').read_text())['details']
    items=[]
    seen=set()
    for name in ('verified','combined'):
        for a in E.lines(OUT/(name+'.jsonl')):
            i,k=a['i'],a['attempt']
            assert a['key']==data['retry',i,k]['key']
            assert a['tokens'][:M.HEADER]==data['retry',i,k]['tokens'][:M.HEADER]
            if name=='combined' and a['given']>M.HEADER:
                assert prev['result']['search']=='no_route' and prev['tokens'][:a['given']]==a['tokens'][:a['given']]
            prev=a
            d=next(x for x in detail if (x['arm'],x['i'],x['k'])==(name,i,k))
            if not d['screened_landing'] or tuple(a['tokens']) in seen:continue
            seen.add(tuple(a['tokens']))
            s=CS.render(a['tokens'],types,CS.CHOSEN)
            r=a['result']
            label=f"Request {i+1}  /  draw {k+1}  /  {name}  /  tightest measured window {r['tightest_ms']:.0f} ms"
            items.append((label,s,R.replay(s,r),True))
    R.panels(items,'Normal Cube   /   Raised landings','Distinct candidates passing the extra screen. Green shows the simulator route. Simplified symbols. No in-game testing.',OUT/'landings.png')
if __name__=='__main__':
    check()
