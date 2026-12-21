"""Length-normalized preference updates localized around failed searches.
The feedback branch and imitation-only control share the original checkpoint,
fit examples, optimizer, batch order and number of updates.
"""
from astra_016e import *
from pathlib import Path
from astra_016b import cut
BETA=3.
def qualify(row):
    r=row['result']
    return L.good(r) and row['raised'] and len(r['windows_ms'])>=2 and r['tightest_ms']>=70

def crop(e,pos=None):
    # Include causal history up to the loss window, never outcome tokens.
    stop=len(e.ids)-1 if pos is None else min(len(e.ids)-1,pos+72)
    a=max(0,stop-320)
    first=max(a+1,stop-159 if pos is None else pos-40)
    return M.piece(e,a,stop,first)

def objective(delta):
    # log(1+exp(-beta*delta))/beta, derivative wrt preferred NLL is positive.
    return float(np.logaddexp(0.,-BETA*delta)/BETA),float(1/(1+np.exp(np.clip(BETA*delta,-60,60))))

def feedback_pairs(v,types):
    src=requests('fit')
    data=list(E.lines(OUT/'feedback.jsonl'))
    assert len(data)==len({(a['n'],a['draw']) for a in data})==96
    real={tuple(r['key']):r for r in E.lines(RUN/'cohort.jsonl') if r['part']=='fit'}
    labels=collections.Counter()
    pairs=[]
    for i,e in enumerate(src):
        group=[r for r in data if r['n']==i]
        assert all(tuple(a['key'])==e.key and a['tokens'][:M.HEADER]==v.decode(e.ids[:M.HEADER]) for a in group)
        def as_example(row):
            return M.Example(e.key,e.band,e.level,e.creator,row['tokens'],v)
        best=next((s for s in group if qualify(s)),None)
        for row in group:
            r=row['result']
            if qualify(row):
                labels['generated_success']+=1
                continue
            if r.get('search')=='no_route':
                reason='blocked'
            elif r['valid'] and r['playable'] and not r['active']:
                reason='passive'
            elif r['valid'] and r['playable'] and not r['taps']:
                reason='hold'
            elif best and r['valid'] and r['playable']:
                reason='weaker'
            else:
                labels['skipped']+=1
                continue
            labels[reason]+=1
            bad=as_example(row)
            winner=as_example(best) if best else e
            labels['self' if best else 'human']+=1
            pbad=pwin=None
            if reason=='blocked':
                length=CS.render(row['tokens'],types,CS.CHOSEN)['length']
                x=r['reached']*length
                pbad=cut(row['tokens'],x+90)
                pwin=cut(best['tokens'] if best else real[e.key]['words'],x+90)
            pairs.append((crop(winner,pwin),crop(bad,pbad),crop(e,pwin)))
    return pairs,dict(labels)

def fit():
    L.frozen()
    p,cfg,v,_=M.load(RUN/'lm_100.npz')
    types=E.load_types()
    pairs,labels=feedback_pairs(v,types)
    print(labels,flush=True)
    # One matched preference per optimizer update. Frozen scores prevent
    # already-preferred examples from dominating repeated updates.
    frozen=M.log_probs(p,cfg,[piece for row in pairs for piece in row[:2]])
    refs=[float(frozen[2*i][0].mean()-frozen[2*i+1][0].mean()) for i in range(len(pairs))]
    dev=[e for e in L.load(('dev',))[1]['dev'] if e.band=='normal']
    def metric():
        return float(-np.concatenate([a[0] for a in M.score(p,cfg,dev)]).mean())
    base=metric()
    print('development',len(dev),base,flush=True)
    for name in ['learned','imitation']:
        p,cfg,v,_=M.load(RUN/'lm_100.npz')
        opt=M.Adam(p,0.)
        rng=np.random.default_rng(SEED)
        hist=[]
        for epoch in range(2):
            losses=[]
            for j in rng.permutation(len(pairs)):
                win,bad,anchor=pairs[j]
                la,ga=M.loss_and_grads(p,cfg,M.collate([anchor]))
                if name=='learned':
                    lw,gw=M.loss_and_grads(p,cfg,M.collate([win]))
                    lb,gb=M.loss_and_grads(p,cfg,M.collate([bad]))
                    pref,weight=objective(lb-lw-refs[j])
                    for k in ga:ga[k]+=weight*(gw[k]-gb[k])
                    losses.append(pref)
                opt.step(p,ga,1.8e-5)
            hist.append(dict(dev=metric(),pref=float(np.mean(losses)) if losses else None))
            print(name,epoch,hist[-1],flush=True)
        M.save(OUT/(name+'.npz'),p,cfg,v,dict(seed=SEED,labels=labels,history=hist,steps=len(pairs)*2,base=base))
        draw(name)
if __name__=='__main__':fit()
