"""Second experiment: predict the results of movement probes from player-relative geometry."""
from astra_016c import *
from gdmaker.ir import taxonomy
from astra_016c_eval import headers,landing
from pathlib import Path

def raster(s):
    # 15-unit cells, relative to spawn. No IDs or designer-defined obstacle patterns.
    x=np.arange(-15,196,15)[None,:]
    y=np.arange(-180,181,15)[:,None]+s['spawn_y']-90
    img=np.zeros((4,y.size,x.size),np.float32)
    img[0]=y<0
    for a,b,c,d in s['rects']:
        if c>=-30 and a<=210:
            img[0][(x>=a)&(x<c)&(y>=b)&(y<d)]=1
    for oid,a,b,*rest in s['objects']:
        category=taxonomy.category(int(oid))
        layer=1 if category=='hazard' else 2 if category in ('orb','pad') else 3
        img[layer][(abs(x-a)<=8)&(abs(y-b)<=8)]=1
    return img.ravel()

def probe(s):
    _,b,eng=E.engine_for(s)
    labels=[]
    for start in (999,0,15,30,45,60):
        st=eng.initial()
        for t in range(120):
            st=eng.step(st,start<=t<start+4)
            v=eng.view(st)
            if v['dead']:break
        labels.append(float(not v['dead']))
    return labels

def collect():
    rng=np.random.default_rng(SEED)
    types=E.load_types()
    for part,num in [('fit',2000),('dev',180)]:
        rows=sorted((r for r in E.lines(RUN/'cohort.jsonl') if r['part']==part and r['words']),key=lambda r:M.rank('raster'+str(r['key'])))
        x=[];y=[];keys=[]
        for row in rows:
            try:
                s=CS.render(row['words'],types,CS.CHOSEN)
                if s['length']<200:continue
                shifted=dict(s,spawn_y=max(105,s['spawn_y']+int(rng.choice([-90,-60,-30,30,60,90]))))
                labels=[probe(s),probe(shifted)]
            except (ValueError,KeyError,IndexError,OverflowError):continue
            keys.append(row['key'])
            x.extend([raster(s),raster(shifted)])
            y.extend(labels)
            if len(keys)==num:break
        print(part,len(keys),np.mean(y),flush=True)
        np.savez(OUT/(part+'_probe.npz'),keys=keys,x=np.array(x),y=np.array(y,dtype='f'))

def infer(p,x):
    h=np.maximum(0,x@p['a']+p['b'])
    return h,1/(1+np.exp(-np.clip(h@p['c']+p['d'],-30,30)))

def train_head():
    rng=np.random.default_rng(SEED)
    fit=np.load(OUT/'fit_probe.npz')
    dev=np.load(OUT/'dev_probe.npz')
    assert not set(map(tuple,fit['keys']))&set(map(tuple,dev['keys']))
    x,y=fit['x'],fit['y']
    p={'a':rng.normal(0,0.04,(x.shape[1],64)).astype('f'),'b':np.zeros(64,'f'),
       'c':rng.normal(0,0.1,(64,6)).astype('f'),'d':np.zeros(6,'f')}
    opt=M.Adam(p)
    for epoch in range(16):
        for ix in np.array_split(rng.permutation(len(x)),64):
            h,z=infer(p,x[ix])
            dz=(z-y[ix])/z.size
            dh=(dz@p['c'].T)*(h>0)
            opt.step(p,dict(a=x[ix].T@dh,b=dh.sum(0),c=h.T@dz,d=dz.sum(0)),.002)
    np.savez(OUT/'movement.npz',**p)
    for sl in [slice(None,None,2),slice(1,None,2)]:
        _,pred=infer(p,dev['x'][sl])
        actual=dev['y'][sl]
        print('dev',sl,'accuracy',((pred>.5)==actual).mean(),'baseline',((y[sl].mean(0)>.5)==actual).mean(),'Brier',np.mean((pred-actual)**2),np.mean((y[sl].mean(0)-actual)**2),flush=True)

if __name__=='__main__':
    collect()
    train_head()
