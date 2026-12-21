"""Matched fourth arm. Reuse recorded verified draws whenever the prefix is unchanged."""
from astra_016b import OUT,L,E,CS,M,RUN,SEED,np,json,time,used_platform,cut
def main():
    L.frozen()
    types=E.load_types()
    p,cfg,vocab,_=M.load(RUN/'lm_100.npz')
    blocked=[i for i,w in enumerate(vocab.words) if w.startswith('O:') and not types.table.get(w[2:],{}).get('verified')]
    with (OUT/'combined.jsonl').open('w') as f:
        for base in E.lines(OUT/'verified.jsonl'):
            i,k=base['i'],base['attempt']
            head=base['tokens'][:M.HEADER]
            if k==0 or prefix==head:
                row={**base,'arm':'combined','shared':True}
            else:
                t=time.monotonic()
                read=M.lm_writer(p,cfg,vocab,M.condition('normal',base['result']['level']))
                def allowed(words,walk):
                    probs=read(words,walk)
                    probs[blocked]=0
                    return probs/probs.sum()
                g=M.write(allowed,prefix,vocab,np.random.default_rng([SEED,i,k]),1.,.95,L.CAP)
                sample=dict(g,arm='combined',n=i,band='normal',level=base['result']['level'])
                r=L.judge(sample,types,15)
                if r['valid']:assert r['content']['checked_objects']==r['content']['objects']
                row=dict(arm='combined',i=i,attempt=k,key=base['key'],tokens=g['tokens'],given=len(prefix),
                         platform=used_platform(sample,r,types),result=r,elapsed=time.monotonic()-t)
            print(json.dumps(row),file=f,flush=True)
            prefix=head
            r=row['result']
            if r.get('search')=='no_route':
                sec=CS.render(row['tokens'],types,CS.CHOSEN)
                prefix=row['tokens'][:cut(row['tokens'],r['reached']*sec['length'])]
if __name__=='__main__':main()
