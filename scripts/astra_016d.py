"""Local TASK-016D. Learn short-horizon outcomes at states along entire Cube routes."""
import sys,json,time,collections
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from astra_016c_motion import E,L,M,CS,RUN,raster,infer
OUT=ROOT/'runs/astra/task016d'
OUT.mkdir(parents=True,exist_ok=True)
SEED=16042026
def stage(s,eng,st,held):
    v=eng.view(st)
    x=v['x']
    local=dict(spawn_y=v['y'],rects=[[a-x,b,c-x,d] for a,b,c,d in s['rects'] if a<x+220 and c>x-30],
               objects=[[o[0],o[1]-x,o[2]] for o in s['objects'] if x-30<o[1]<x+220])
    meta=[v['on_ground'],v['upside_down'],v['mini'],held,v['speed'],np.clip(v['y_vel']/15,-2,2),
          min(1,(s['length']-x)/180),min(2,(v['y']-90)/120)]
    return np.concatenate([raster(local),np.asarray(meta,dtype='f')])

def probe(s,eng,st):
    y=[]
    for start in [999,0,24]:
        q=st
        flying=not eng.on_ground(q)
        landed=False
        for t in range(120):
            q=eng.step(q,start<=t<start+4)
            x,dead,_=eng.info(q)
            if dead or x>=s['length']:break
            if t%4==3:
                ground=eng.on_ground(q)
                landed|=ground and flying
                flying=not ground
        y.append([not dead,landed and not dead])
    return np.array(y,dtype='f').T.ravel()

def collect(part,n):
    types=E.load_types()
    rng=np.random.default_rng(SEED)
    data=sorted([r for r in E.lines(RUN/'cohort.jsonl') if r['part']==part and r['words']],key=lambda r:M.rank('016d'+str(r['key'])))
    keys=[];xs=[];ys=[];idx=[];progress=[]
    skips=collections.Counter()
    for r in data:
        try:
            s=CS.render(r['words'],types,CS.CHOSEN)
            _,_,eng=E.engine_for(s)
            res=eng.s.find_path(goal_x=s['length'],input_period=4,max_frontier=256,time_limit=.5)
        except (KeyError,IndexError,ValueError,OverflowError):
            skips['invalid']+=1
            continue
        if not res.passed or len(res.inputs)<40:
            skips['unresolved']+=1
            continue
        st=eng.initial()
        trace=[]
        at=set(np.linspace(0,len(res.inputs)-20,10,dtype=int))
        for t,u in enumerate(res.inputs):
            if t in at:
                x,dead,mode=eng.info(st)
                if not dead and mode=='cube':
                    trace.append((st,t>0 and res.inputs[t-1]))
                    if t%3==0:
                        q=st
                        tap=rng.choice([0,999])
                        for j in range(36):
                            q=eng.step(q,tap<=j<tap+4)
                            pos,dead,mode=eng.info(q)
                            if dead or pos>=s['length']:break
                        if not dead and mode=='cube' and pos<s['length']:
                            trace.append((q,False))
            st=eng.step(st,u)
        if eng.info(st)[1] or not trace:
            skips['replay']+=1
            continue
        for q,h in trace:
            xs.append(stage(s,eng,q,h))
            ys.append(probe(s,eng,q))
            progress.append(eng.info(q)[0]/s['length'])
            idx.append(len(keys))
        keys.append(r['key'])
        if len(keys)%50==0:print(part,len(keys),len(xs),flush=True)
        if len(keys)>=n:break
    np.savez(OUT/(part+'.npz'),x=np.array(xs),y=np.array(ys),keys=keys,idx=idx,progress=progress)
    print(part,len(keys),skips,flush=True)

def train():
    L.frozen()
    for part,num in [('fit',450),('dev',90)]:
        if not (OUT/(part+'.npz')).exists():collect(part,num)
    rng=np.random.default_rng(SEED)
    fit,dev=[np.load(OUT/(k+'.npz')) for k in ('fit','dev')]
    x,y=fit['x'],fit['y']
    p={'a':rng.normal(0,.04,(x.shape[1],80)).astype('f'),'b':np.zeros(80,'f'),
       'c':rng.normal(0,.1,(80,6)).astype('f'),'d':np.zeros(6,'f')}
    opt=M.Adam(p)
    for epoch in range(18):
        for ix in np.array_split(rng.permutation(len(x)),80):
            h,z=infer(p,x[ix])
            dz=(z-y[ix])/z.size
            dh=(dz@p['c'].T)*(h>0)
            opt.step(p,dict(a=x[ix].T@dh,b=dh.sum(0),c=h.T@dz,d=dz.sum(0)),.002)
    np.savez(OUT/'movement.npz',**p)
    z=infer(p,dev['x'])[1]
    for mask in [dev['progress']>=0,dev['progress']>=.5]:
        for sl in [slice(3),slice(3,6)]:
            a=dev['y'][mask,sl];b=z[mask,sl];c=y[:,sl].mean(0)
            print(len(a),sl,'accuracy',((b>.5)==a).mean(),((c>.5)==a).mean(),'Brier',np.mean((b-a)**2),np.mean((c-a)**2))
if __name__=='__main__':train()
