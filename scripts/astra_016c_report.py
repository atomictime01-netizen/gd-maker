"""Evaluate using only predicted survival for selection, then unblind simulator labels."""
from astra_016c_motion import *
import cube_struct_lm_report as R

def score(row,p,types):
    # No access to search results or press annotations.
    try:
        s=CS.render(row['tokens'],types,CS.CHOSEN)
    except (ValueError,CS.TokenError,KeyError,IndexError):
        return -1.
    return float(infer(p,raster(s)[None])[1].mean())

def main():
    L.frozen()
    types=E.load_types()
    p=np.load(OUT/'movement.npz')
    cohort=list(E.lines(RUN/'cohort.jsonl'))
    creators={k:{r['creator'] for r in cohort if r['part']==k} for k in ('fit','dev','val')}
    assert not creators['fit']&(creators['val']|creators['dev'])
    trainkeys={tuple(r['key']) for r in cohort if r['part']=='fit'}
    pics={E.key(r):L.A.windows(r) for r in L.A.load_index() if E.key(r) in trainkeys}
    assert len(pics)==3244
    arms={k:list(E.lines(OUT/(k+'.jsonl'))) for k in ('original','context','physics')}
    pool=list(E.lines(OUT/'pool.jsonl'))
    assert len(pool)==60 and all(len(v)==30 for v in arms.values())
    trials=[]
    for i,r in enumerate(arms['original']):
        items=[r]+[s for s in pool if s['n']==i]
        assert [s.get('draw',0) for s in items]==[0,1,2]
        for s in items+[arms[k][i] for k in ('physics','context')]:
            assert s['key']==r['key'] and s['tokens'][:M.HEADER]==r['tokens'][:M.HEADER]
            assert not s['result']['supplied_by_code']
        scores=[score(s,p,types) for s in items]
        trials.append(dict(scores=scores,selected=int(np.argmax(scores))))
        arms.setdefault('first_decoded',[]).append(next((s for s,q in zip(items,scores) if q>=0),r))
        arms.setdefault('movement_choice',[]).append(items[int(np.argmax(scores))])
    report={}
    cache={}
    for k,rows in arms.items():
        counts=collections.Counter()
        for s in rows:
            r=s['result']
            good=L.good(r)
            timed=good and r['tightest_ms']>=70
            verified=good and r['content']['checked_objects']==r['content']['objects']
            if good and tuple(s['tokens']) not in cache:
                sec=CS.render(s['tokens'],types,CS.CHOSEN)
                w=L.A.windows({**sec,'x0':int(s['tokens'][6][6:])*CS.UNIT})
                cache[tuple(s['tokens'])]=any(L.A.is_near_duplicate(w,v) for v in pics.values())
            copy=good and cache[tuple(s['tokens'])]
            counts.update(dict(decoded=r['valid'],route=r['playable'],active=good,raised=s['raised'],
                  timed=timed,raised_timed=s['raised'] and timed,verified=verified,near_copy=copy,
                  strict=timed and verified and not copy,early=r.get('reached',1)<.1,timeout=r.get('search')=='timeout'))
        report[k]=dict(counts)
        print(k,dict(counts))
    for k in ('original','first_decoded'):
        for test in (lambda s:s['result']['playable'],lambda s:L.good(s['result']),lambda s:s['raised']):
            print(k,collections.Counter(int(test(a))-int(test(b)) for a,b in zip(arms['movement_choice'],arms[k])))
    (OUT/'report.json').write_text(json.dumps(dict(summary=report,choices=trials),indent=2))
    examples=[]
    for i,(a,b) in enumerate(zip(arms['original'],arms['movement_choice'])):
        if a==b or not b['raised']:continue
        for key,s in [('First draw',a),('Movement choice',b)]:
            r=s['result']
            sec=CS.render(s['tokens'],types,CS.CHOSEN) if r['valid'] else None
            examples.append((f"Request {i+1} / {key} / "+R.verdict(r),sec,R.replay(sec,r) if sec else None,L.good(r)))
        if len(examples)>=6:break
    if examples:R.panels(examples,'Normal Cube   /   Player movement experiment','Selected raised landings where the choice changed. Green is a simulator route. Simplified object symbols.',OUT/'examples.png')
if __name__=='__main__':main()

