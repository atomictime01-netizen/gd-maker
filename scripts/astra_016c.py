"""TASK-016C: learn to predict movement from structural prefixes, with boundary context."""
import sys, json, time, collections
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from astra_016b import L,M,E,CS,RUN
OUT=ROOT/'runs/astra/task016c'
OUT.mkdir(parents=True,exist_ok=True)
SEED=16032026
N=96

def support(s):
    # Only the incoming edge. Never read the length of a supporting surface as a feature.
    feet=s['spawn_y']-105
    if abs(feet)<1:return 0
    return 1 if any(a<0<=c and abs(d-feet)<1 for a,b,c,d in s['rects']) else 2

def motion(s):
    _,built,eng=E.engine_for(s)
    result=[]
    for jump in (False,True):
        state=eng.initial()
        for k in range(80):
            state=eng.step(state,jump and k<4)
            v=eng.view(state)
            if v['dead']:break
        dy=v['y']-s['spawn_y']
        result.append(0 if v['dead'] else 1 if v['on_ground'] else 2 if dy<-10 else 3 if dy<10 else 4)
    return result

def prepare():
    L.frozen()
    types=E.load_types()
    source=[r for r in E.lines(RUN/'cohort.jsonl') if r['words'] and r['part'] in ('fit','dev')]
    data=[]
    for part,n in [('fit',900),('dev',120)]:
        rows=sorted([r for r in source if r['part']==part],key=lambda r:M.rank('016C'+str(r['key'])))
        count=0
        for r in rows:
            if count==n:break
            words=r['words']
            # Stop at a complete phrase so simulation targets depend only on the prefix.
            ends=[i for i,w in enumerate(words) if i>=M.HEADER+1 and (w=='END' or w.startswith(('O:','S:'))) and i<=N]
            if not ends:continue
            words=words[:max(ends)]
            try:
                s=CS.render(words+['END'],types,CS.CHOSEN)
                label=motion(s)
            except (KeyError,ValueError,IndexError,OverflowError):continue
            data.append(dict(part=part,key=r['key'],band=r['band'],level=r['level'],ctx=support(s),motion=label,words=words))
            count+=1
            if count%150==0:print(part,count,flush=True)
    (OUT/'probes.json').write_text(json.dumps(data))
    print(collections.Counter(r['part'] for r in data),collections.Counter(tuple(r['motion']) for r in data))

def dataset(data,v,aux):
    out=[]
    for r in data:
        e=M.Example(tuple(r['key']),r['band'],r['level'],'',r['words'],v)
        e.cond+=9*r['ctx']
        # Structure target stops before query. Neither outcome is ever fed back.
        ids,features,c,y,mask=M.piece(e,0,len(e.ids)-1,M.HEADER)
        q=np.array([v.at['PROBE'],v.at['JUMP']])
        end=np.array([e.ids[-1],*q])
        n=len(v)-10
        labels=[0,n+r['motion'][0],n+5+r['motion'][1]]
        out.append((np.r_[ids,end],np.vstack([features,np.tile(e.feats[-1,:3],(3,1))]),
                    c,np.r_[y,labels],np.r_[mask,False,aux,aux]))
    return out

def measure(p,cfg,pieces):
    loss=total=right=0
    for j in range(0,len(pieces),10):
        part=pieces[j:j+10]
        b=M.collate(part)
        h=M.forward(p,cfg,b['ids'],b['feats'],b['cond'])
        if isinstance(h,tuple):h=h[0]
        for i,item in enumerate(part):
            size=len(item[0])
            z=h[i,:size]@p['emb'].T+p['bias']
            for k in [0,1]:
                sl=slice(-10,None) if k==0 else slice(-5,None)
                right+=int(np.argmax(z[-2+k,sl][:5])==item[3][-2+k]-len(p['bias'])+10-5*k)
            a=z[M.HEADER-1:-3,:-12]
            a-=a.max(1,keepdims=True)
            loss+=float((np.log(np.exp(a).sum(1))-a[np.arange(len(a)),item[3][M.HEADER-1:-3]]).sum())
            total+=len(a)
    return dict(nll=loss/total,movement=right/(2*len(pieces)))

def train():
    data=json.loads((OUT/'probes.json').read_text())
    for aux,name in [(True,'physics'),(False,'context')]:
        p,cfg,v,_=M.load(RUN/'lm_100.npz')
        v=M.Vocab(v.words+['PROBE','JUMP']+['OUT'+str(i) for i in range(10)])
        cfg['n_words']=len(v)
        p['cond']=np.tile(p['cond'],(3,1))
        rng=np.random.default_rng(SEED)
        p['emb']=np.vstack([p['emb'],rng.normal(0,p['emb'].std(),(12,cfg['d'])).astype('f')])
        p['bias']=np.r_[p['bias'],np.zeros(12,dtype='f')]
        trainrows,dev=[dataset([r for r in data if r['part']==part],v,aux) for part in ('fit','dev')]
        opt=M.Adam(p,0.)
        history=[]
        print(name,measure(p,cfg,dev),flush=True)
        for epoch in range(3):
            losses=[]
            for ids in np.array_split(rng.permutation(len(trainrows)),60):
                b=M.collate([trainrows[i] for i in ids])
                loss,g=M.loss_and_grads(p,cfg,b,0.03,rng)
                assert np.isfinite(loss)
                # The first nine conditioning rows are copied for the three entry contexts.
                g['cond']*=3
                opt.step(p,g,0.00013)
                losses.append(loss)
            info=measure(p,cfg,dev)
            history.append(info)
            print(name,epoch+1,np.mean(losses),info,flush=True)
            M.save(OUT/(name+'.npz'),p,cfg,v,dict(history=history,seed=SEED,epochs=epoch+1))

if __name__=='__main__':
    if not (OUT/'probes.json').exists():
        prepare()
    train()
