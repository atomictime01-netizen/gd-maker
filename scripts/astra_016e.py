"""TASK-016E. Local simulator feedback on samples from fit creators only."""
from pathlib import Path
import json,sys,collections,time
import numpy as np
from astra_016d import ROOT,L,E,CS,M,RUN
from astra_016b_report import landing
OUT=ROOT/'runs/astra/task016e'
OUT.mkdir(parents=True,exist_ok=True)
SEED=16052026
def requests(part):
    _,ex=L.load((part,))
    pool=[e for e in ex[part] if e.band=='normal' and len(e.ids)<=L.CAP]
    if part=='fit':
        return L.headers(pool,'astra016e_fit',16)
    assert part=='val'
    used={tuple(r['header_of']) for r in E.lines(RUN/'samples.jsonl')}
    for f in ['task016b/rows.jsonl','task016c/original.jsonl','task016d/fresh.jsonl']:
        used.update(tuple(r['key']) for r in E.lines(OUT.parent/f))
    return sorted([e for e in pool if e.key not in used],key=lambda e:M.rank('016e'+str(e.key)))

def draw(name):
    L.frozen()
    part='fit' if name=='feedback' else 'val'
    heads=requests(part)
    p,cfg,v,_=M.load(RUN/'lm_100.npz' if name in ('feedback','original') else OUT/(name+'.npz'))
    types=E.load_types()
    path=OUT/(name+'.jsonl')
    done={(r['n'],r['draw']) for r in E.lines(path)} if path.exists() else set()
    print(name,len(heads),collections.Counter(e.level for e in heads),flush=True)
    with path.open('a') as f:
        for i,e in enumerate(heads):
            for k in range(2):
                if (i,k) in done:continue
                g=M.write(M.lm_writer(p,cfg,v,e.cond),v.decode(e.ids[:M.HEADER]),v,
                          np.random.default_rng([SEED,int(part=='fit'),i,k]),1.,.95,L.CAP)
                r=L.judge(dict(g,arm=name,n=i,band=e.band,level=e.level),types,15)
                raised=False
                if L.good(r):
                    raised=landing(CS.render(g['tokens'],types,CS.CHOSEN),r)
                print(json.dumps(dict(n=i,draw=k,key=e.key,tokens=g['tokens'],result=r,raised=raised)),file=f,flush=True)
            if (i+1)%4==0:print(name,i+1,flush=True)
if __name__=='__main__':
    for arg in sys.argv[1:]:draw(arg)

