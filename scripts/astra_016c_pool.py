"""Paired first, first-readable and learned selection over the same three model samples."""
from astra_016c_motion import *
def draw():
    p,cfg,v,_=M.load(RUN/'lm_100.npz')
    types=E.load_types()
    path=OUT/'pool.jsonl'
    done={(a['n'],a['draw']) for a in E.lines(path)} if path.exists() else set()
    with path.open('a') as f:
        for i,(e,head,ctx) in enumerate(headers()):
            for k in (1,2):
                if (i,k) in done:continue
                g=M.write(M.lm_writer(p,cfg,v,e.cond),head,v,np.random.default_rng([SEED,i,9,k]),1.,.95,L.CAP)
                sample=dict(g,arm='pool',n=i,band=e.band,level=e.level)
                r=L.judge(sample,types,15)
                raised=L.good(r) and landing(CS.render(g['tokens'],types,CS.CHOSEN),r)
                print(json.dumps(dict(n=i,key=e.key,ctx=ctx,draw=k,raised=raised,result=r,tokens=g['tokens'])),file=f,flush=True)
            if i%5==4:print(i+1,flush=True)
if __name__=='__main__':draw()
