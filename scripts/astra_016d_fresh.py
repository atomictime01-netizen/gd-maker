"""Fresh Normal generation requests with no overlap with previous 016/B/C generation cases."""
from astra_016d import *
from astra_016b_report import landing
def main():
    L.frozen()
    C=OUT.parent/'task016c'
    used={tuple(r['header_of']) for r in E.lines(RUN/'samples.jsonl')}
    used.update(tuple(r['key']) for f in [OUT.parent/'task016b/rows.jsonl',C/'original.jsonl'] for r in E.lines(f))
    types=E.load_types()
    p,cfg,v,_=M.load(RUN/'lm_100.npz')
    _,ex=L.load(('val',))
    heads=L.headers([e for e in ex['val'] if e.band=='normal' and e.key not in used and len(e.ids)<=L.CAP],'astra016d',6)
    assert len(heads)==18
    path=OUT/'fresh.jsonl'
    done={(r['n'],r['draw']) for r in E.lines(path)} if path.exists() else set()
    with path.open('a') as f:
        for i,e in enumerate(heads):
            for k in range(3):
                if (i,k) in done:continue
                g=M.write(M.lm_writer(p,cfg,v,e.cond),v.decode(e.ids[:M.HEADER]),v,np.random.default_rng([SEED,i,k]),1.,.95,L.CAP)
                r=L.judge(dict(g,arm='fresh',n=i,band=e.band,level=e.level),types,15)
                raised=L.good(r) and landing(CS.render(g['tokens'],types,CS.CHOSEN),r)
                print(json.dumps(dict(n=i,draw=k,key=e.key,tokens=g['tokens'],result=r,raised=raised)),file=f,flush=True)
            print(i,flush=True)
if __name__=='__main__':main()
