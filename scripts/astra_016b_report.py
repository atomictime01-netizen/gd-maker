"""Audit the paired runs, including near-copies and actual raised landings."""
import json
from astra_016b import OUT, L, M, E, CS, RUN

def landing(sec,r):
    _,built,eng=E.engine_for(sec)
    inputs=E.unpack(r['route'],r['ticks'])
    route=E.run(eng,built,inputs,sec['length'])
    taps=E.acting_taps(route,inputs)
    assert taps is not None
    state=eng.initial()
    airborne=False
    raised=False
    for k in range(len(taps)+4801):
        v=eng.view(state)
        assert not v['dead']
        if v['on_ground'] and airborne and v['mode']=='cube' and not v['upside_down']:
            feet=v['y']-90-(9 if v['mini'] else 15)
            if feet>2 and L.floor_under(sec['rects'],v['x'],feet)>0:
                raised=True
        airborne=not v['on_ground']
        if v['x']>=sec['length']:
            return raised
        state=eng.step(state,bool(k<len(taps) and taps[k]))
    raise AssertionError('goal missed')

def summarize():
    types=E.load_types()
    fit={tuple(r['key']) for r in E.lines(RUN/'cohort.jsonl') if r['part']=='fit'}
    pics={E.key(r):L.A.windows(r) for r in L.A.load_index() if E.key(r) in fit}
    assert len(pics)==3244
    rows=list(E.lines(OUT/'rows.jsonl'))
    rows+=list(E.lines(OUT/'verified.jsonl'))
    rows+=list(E.lines(OUT/'combined.jsonl'))
    assert len(rows)==len({(a['arm'],a['i'],a['attempt']) for a in rows})==192
    out={}
    detail=[]
    for a in rows:
        r=a['result']
        good=L.good(r)
        copy=False
        if good:
            sec=CS.render(a['tokens'],types,CS.CHOSEN)
            w=L.A.windows({**sec,'x0':int(a['tokens'][6][6:])*CS.UNIT})
            copy=any(L.A.is_near_duplicate(w,v) for v in pics.values())
        ids=good and r['content']['checked_objects']==r['content']['objects']
        timed=good and r['tightest_ms']>=70
        clean=timed and ids and not copy
        landed=good and landing(sec,r)
        detail.append(dict(arm=a['arm'],i=a['i'],k=a['attempt'],route=r['playable'],active_taps=good,
                           landing=landed,screened_landing=landed and clean,
                           near_copy=copy,platform=a['platform'],timed=timed,checked=ids,
                           screened=clean,screened_platform=clean and a['platform'],
                           resampled=a['given']>M.HEADER,timeout=r.get('search')=='timeout',
                           seconds=a['elapsed'],words=len(a['tokens'])))
    for arm in ['retry','guided','verified','combined']:
        sub=[d for d in detail if d['arm']==arm]
        res={k:[sum(d[k] for d in sub),sorted({d['i'] for d in sub if d[k]})] for k in list(sub[0])[3:-2]}
        res.update(seconds=round(sum(d['seconds'] for d in sub),2),words=sum(d['words'] for d in sub))
        out[arm]=res
    (OUT/'summary.json').write_text(json.dumps(dict(summary=out,details=detail),indent=2))
    print(out)
if __name__=='__main__':summarize()

