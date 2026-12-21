"""Integrity checks for the TASK-016E feedback objective and the three paired arms."""
from astra_016e_train import *
def main():
    L.frozen()
    for d in [-1,-.1,0,.5,1]:
        h=1.e-5
        assert abs((objective(d+h)[0]-objective(d-h)[0])/(2*h)+objective(d)[1])<1.e-6
    for e in requests('fit'):
        for pos in [None,M.HEADER,len(e.ids)//2,len(e.ids)-1]:
            b=crop(e,pos)
            assert b[-1].sum()>0 and len(b[0])<=320
            assert (b[0][1:]==b[3][:-1]).all()
    base=list(E.lines(OUT/'original.jsonl'))
    assert len(base)==46
    for label in ['learned','imitation']:
        p,cfg,v,info=M.load(OUT/(label+'.npz'))
        assert info['steps']==140 and all(np.isfinite(a).all() for a in p.values())
        records=list(E.lines(OUT/(label+'.jsonl')))
        assert len(records)==len(base)
        for a,b in zip(base,records):
            assert (a['key'],a['draw'])==(b['key'],b['draw'])
            assert a['tokens'][:M.HEADER]==b['tokens'][:M.HEADER]
            assert b['result']['supplied_by_code']==0
            if b['raised']:assert L.good(b['result'])
        # Repeat a sample from the saved weights, starting from header only.
        h=records[0]
        z=M.write(M.lm_writer(p,cfg,v,M.condition('normal',h['result']['level'])),h['tokens'][:M.HEADER],
                  v,np.random.default_rng([SEED,0,0,0]),1.,.95,L.CAP)
        assert z['tokens']==h['tokens']
    print('Frozen hashes, loss gradient, causal crops, weights, paired requests, provenance and seeded regeneration passed.')
if __name__=='__main__':main()
