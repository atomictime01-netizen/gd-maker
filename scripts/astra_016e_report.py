"""Paired evaluation of the untouched, imitation-only and feedback checkpoints."""
from astra_016e_train import *
import cube_struct_lm_report as R

def main():
    L.frozen()
    types=E.load_types()
    cohort={tuple(s['key']):s for s in E.lines(RUN/'cohort.jsonl')}
    train={k for k,s in cohort.items() if s['part']=='fit'}
    db={E.key(s):L.A.windows(s) for s in L.A.load_index() if E.key(s) in train}
    assert len(db)==3244
    val=requests('val')
    assert all(tuple(s['key']) in train for s in E.lines(OUT/'feedback.jsonl'))
    assert not {cohort[k]['creator'] for k in train}&{e.creator for e in val}
    arms=['original','imitation','learned']
    records={}
    outs={}
    for name in arms:
        rows=list(E.lines(OUT/(name+'.jsonl')))
        assert len(rows)==2*len(val)==len({(a['n'],a['draw']) for a in rows})
        counts=collections.Counter()
        details=[]
        for a in rows:
            r=a['result'];i=a['n']
            assert tuple(a['key'])==val[i].key and not r['supplied_by_code']
            if name!='original':
                assert a['tokens'][:M.HEADER]==records['original'][i*2+a['draw']]['tokens'][:M.HEADER]
            good=L.good(r)
            timed=good and r['tightest_ms']>=70
            copy=False
            if good:
                sec=CS.render(a['tokens'],types,CS.CHOSEN)
                w=L.A.windows({**sec,'x0':int(a['tokens'][6][6:])*CS.UNIT})
                copy=any(L.A.is_near_duplicate(w,v) for v in db.values())
            safe=timed and not copy and r['content']['checked_objects']==r['content']['objects']
            flags=dict(decoded=r['valid'],plays=r['playable'],passive=r['playable'] and not r['active'],
                good=good,raised=a['raised'],timed=timed,rich=qualify(a),safe=safe,rich_safe=safe and qualify(a),
                copied=copy,early=r.get('reached',1)<.1,timeout=r.get('search')=='timeout')
            counts.update(flags)
            details.append(dict(i=i,k=a['draw'],**flags))
        records[name]=rows
        success=[a['result'] for a in rows if L.good(a['result'])]
        def med(f):return float(np.median([f(r) for r in success])) if success else None
        outs[name]=dict(counts=dict(counts),requests={k:len(set(r['i'] for r in details if r[k])) for k in flags},
            median_press=med(lambda r:len(r['windows_ms'])),median_shapes=med(lambda r:r['content']['structures']),
            median_height_range=med(lambda r:r['floors']['span_blocks']),details=details)
        print(name,dict(counts),outs[name]['median_press'],outs[name]['median_shapes'],flush=True)
    for metric in ['good','rich']:
        for other in arms[:2]:
            print(metric,other,collections.Counter(int(a[metric])-int(b[metric]) for a,b in zip(outs['learned']['details'],outs[other]['details'])))
    (OUT/'report.json').write_text(json.dumps(outs,indent=2))
    items=[]
    for i,a in enumerate(records['learned']):
        if not qualify(a):continue
        for name in ['original','learned']:
            s=records[name][i]
            r=s['result']
            sec=CS.render(s['tokens'],types,CS.CHOSEN) if r['valid'] else None
            items.append((f"Request {s['n']+1} / draw {s['draw']+1} / {name} / "+R.verdict(r),sec,R.replay(sec,r) if sec else None,L.good(r)))
        if len(items)>=8:break
    if items:R.panels(items,'Learning from simulator feedback   /   Normal Cube','First qualifying feedback layouts paired with the same original requests and seeds. Green is the simulator path. Simplified objects.',OUT/'comparison.png')
    items=[]
    for i,a in enumerate(records['original']):
        if not qualify(a) or qualify(records['learned'][i]):continue
        for name in ['original','learned']:
            s=records[name][i]
            r=s['result']
            sec=CS.render(s['tokens'],types,CS.CHOSEN) if r['valid'] else None
            items.append((f"Request {s['n']+1} / draw {s['draw']+1} / {name} / "+R.verdict(r),sec,R.replay(sec,r) if sec else None,L.good(r)))
        if len(items)>=8:break
    if items:R.panels(items,'Where feedback lost a qualifying section','First four regressions. Same original requests and seeds. Green is the simulator route. Simplified object symbols.',OUT/'regressions.png')
if __name__=='__main__':main()

