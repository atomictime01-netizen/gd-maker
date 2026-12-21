"""Matched free generation: same headers, seeds and physics checks for all arms."""
from astra_016c import *
from astra_016b_report import landing

def headers():
    used={tuple(r['header_of']) for r in E.lines(RUN/'samples.jsonl')}
    used.update(tuple(r['key']) for r in E.lines(ROOT/'runs/astra/task016b/rows.jsonl'))
    vocab,ex=L.load(('val',))
    heads=L.headers([e for e in ex['val'] if e.band=='normal' and e.key not in used and len(e.ids)<=L.CAP],'astra016c',10)
    assert len(heads)==30 and len(set(e.key for e in heads))==30
    data={tuple(r['key']):r for r in E.lines(RUN/'cohort.jsonl') if r['part']=='val'}
    types=E.load_types()
    return [(e,vocab.decode(e.ids[:M.HEADER]),support(CS.render(data[e.key]['words'],types,CS.CHOSEN))) for e in heads]

def run(name):
    L.frozen()
    types=E.load_types()
    p,cfg,v,info=M.load(RUN/'lm_100.npz' if name=='original' else OUT/(name+'.npz'))
    if name!='original':assert info['epochs']==3
    path=OUT/(name+'.jsonl')
    done={r['n'] for r in E.lines(path)} if path.exists() else set()
    with path.open('a') as f:
        for i,(e,header,ctx) in enumerate(headers()):
            if i in done:continue
            read=M.lm_writer(p,cfg,v,e.cond+(9*ctx if name!='original' else 0))
            def predict(words,walk):
                probs=read(words,walk)
                if name!='original':
                    probs[-12:]=0
                    probs/=probs.sum()
                return probs
            g=M.write(predict,header,v,np.random.default_rng([SEED,i,9]),1.,.95,L.CAP)
            sample=dict(g,arm=name,n=i,band=e.band,level=e.level)
            result=L.judge(sample,types,15)
            raised=False
            if L.good(result):
                sec=CS.render(g['tokens'],types,CS.CHOSEN)
                raised=landing(sec,result)
            print(json.dumps(dict(n=i,key=e.key,ctx=ctx,raised=raised,result=result,tokens=g['tokens'])),file=f,flush=True)
            if i%5==4:print(name,i+1,flush=True)
if __name__=='__main__':
    for name in sys.argv[1:]:run(name)

