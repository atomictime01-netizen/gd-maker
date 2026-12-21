"""Cross-check replay, held-out splits, originality and matched selection."""
from astra_016d_beam import *
import cube_struct_lm_report as R
def main():
    L.frozen()
    types=E.load_types()
    cohort={tuple(r['key']):r for r in E.lines(RUN/'cohort.jsonl')}
    fit=np.load(OUT/'fit.npz')
    dev=np.load(OUT/'dev.npz')
    for part,ds in [('fit',fit),('dev',dev)]:
        assert all(cohort[tuple(k)]['part']==part for k in ds['keys'])
        assert np.isfinite(ds['x']).all() and np.isfinite(ds['y']).all()
    creators={k:{r['creator'] for r in cohort.values() if r['part']==k} for k in ('fit','dev','val')}
    assert not creators['fit']&(creators['dev']|creators['val'])
    assert not creators['dev']&creators['val']
    db={E.key(r):L.A.windows(r) for r in L.A.load_index() if E.key(r) in cohort and cohort[E.key(r)]['part']=='fit'}
    assert len(db)==3244
    report={}
    z=infer(np.load(OUT/'movement.npz'),dev['x'])[1]
    for label,mask in [('all',dev['progress']>=0),('latter',dev['progress']>=.5)]:
        for key,sl in [('survive',slice(3)),('land',slice(3,6))]:
            a,b,c=dev['y'][mask,sl],z[mask,sl],fit['y'][:,sl].mean(0)
            report[label+'_'+key]=dict(states=len(a),accuracy=float(((b>.5)==a).mean()),base=float(((c>.5)==a).mean()),brier=float(((b-a)**2).mean()),base_brier=float(((c-a)**2).mean()))
    items=[]
    keys=set()
    for name in ['fresh','prior']:
        groups=pools(name)
        metrics={}
        for i,g in enumerate(groups):
            k=tuple(g[0]['key'])
            assert k not in keys and cohort[k]['part']=='val'
            keys.add(k)
            for j,s in enumerate(g):
                r=s['result']
                assert not r['supplied_by_code']
                good=L.good(r)
                copy=False
                if good:
                    sec=CS.render(s['tokens'],types,CS.CHOSEN)
                    w=L.A.windows({**sec,'x0':int(s['tokens'][6][6:])*CS.UNIT})
                    copy=any(L.A.is_near_duplicate(w,v) for v in db.values())
                timed=good and r['tightest_ms']>=70
                clean=timed and r['content']['objects']==r['content']['checked_objects'] and not copy
                metrics[i,j]=dict(route=r['playable'],active=good,raised=s['raised'],timed=timed,raised_timed=timed and s['raised'],screened=clean,copy=copy,timeout=r.get('search')=='timeout')
        for suffix,step in [('',24),('_wide',12)]:
            data=list(E.lines(OUT/(name+suffix+'_rollouts.jsonl')))
            assert len(data)==len(groups)
            summary={}
            for arm in ['first','opening','blind','guided']:
                counts=collections.Counter()
                for row in data:
                    i=row['i'];j=row['selected'][arm]
                    counts.update(metrics[i,j])
                summary[arm]=dict(counts)
            summary['available']={m:sum(any(metrics[i,j][m] for j in range(3)) for i in range(len(groups))) for m in metrics[0,0]}
            for arm in ['blind','guided']:
                reached=active=0
                for row in data:
                    i=row['i']
                    for j,test in enumerate(row['tests']):
                        if not test or not test[arm]['done']:continue
                        path=test[arm]['path']
                        s=CS.render(groups[i][j]['tokens'],types,CS.CHOSEN)
                        _,b,eng=E.engine_for(s)
                        trace=E.run(eng,b,[x=='1' and t<4 for x in path for t in range(step)],s['length'])
                        assert trace['alive'] and trace['end']['x']>=s['length'] and trace['end']['mode']=='cube'
                        reached+=1
                        active+=int(not test['passive'])
                summary[arm].update(paths=reached,nonpassive=active)
            print(name,suffix,summary,flush=True)
            report[name+suffix]=summary
            if name=='fresh' and not suffix:
                for row in data:
                    i=row['i'];j=row['selected']['guided']
                    if not metrics[i,j]['raised']:continue
                    s=groups[i][j];r=s['result']
                    sec=CS.render(s['tokens'],types,CS.CHOSEN)
                    items.append((f"Request {i+1}   /   draw {j+1}   /   tightest measured window {r['tightest_ms']:.0f} ms",sec,R.replay(sec,r),True))
    (OUT/'results.json').write_text(json.dumps(report,indent=2))
    R.panels(items,'Cube   /   Whole-section movement evaluation','All fresh guided selections with raised landings. Green is the independent simulator route. Simplified objects, no in-game test.',OUT/'landings.png')
if __name__=='__main__':main()
