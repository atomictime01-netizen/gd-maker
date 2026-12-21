"""Exploratory matched draw with verified object vocabulary only."""
from astra_016b import OUT, L, E, CS, M, RUN, SEED, np, json, time, used_platform

def main():
    L.frozen()
    types=E.load_types()
    vocab, ex=L.load(('val',))
    used={tuple(r['header_of']) for r in E.lines(RUN/'samples.jsonl')}
    heads=L.headers([e for e in ex['val'] if e.band=='normal' and e.key not in used and len(e.ids)<=L.CAP],'astra016b',4)
    blocked=[i for i,w in enumerate(vocab.words) if w.startswith('O:') and not types.table.get(w[2:],{}).get('verified')]
    assert blocked
    p,cfg,_,_=M.load(RUN/'lm_100.npz')
    path=OUT/'verified.jsonl'
    done={(r['i'],r['attempt']) for r in E.lines(path)} if path.exists() else set()
    with path.open('a') as f:
        for i,e in enumerate(heads):
            for k in range(4):
                if (i,k) in done:continue
                t=time.monotonic()
                read=M.lm_writer(p,cfg,vocab,e.cond)
                def allowed(words,walk):
                    probs=read(words,walk)
                    probs[blocked]=0
                    return probs/probs.sum()
                g=M.write(allowed,vocab.decode(e.ids[:M.HEADER]),vocab,np.random.default_rng([SEED,i,k]),1.,.95,L.CAP)
                sample=dict(g,arm='verified',n=i,band=e.band,level=e.level)
                r=L.judge(sample,types,15)
                used_floor=used_platform(sample,r,types)
                if r['valid']:assert r['content']['checked_objects']==r['content']['objects']
                row=dict(arm='verified',i=i,attempt=k,key=e.key,tokens=g['tokens'],given=M.HEADER,
                         platform=used_floor,result=r,elapsed=time.monotonic()-t)
                print(json.dumps(row),file=f,flush=True)
            print(i,flush=True)
if __name__=='__main__':
    main()
