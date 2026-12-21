"""Use only generated tokens, short-tap rollouts and optional learned guidance for ranking."""
from astra_016d import *
from astra_016c_report import score as opening_score
C=OUT.parent/'task016c'
STEP,WIDTH=(12,4) if '--wide' in sys.argv else (24,2)
SUFFIX='_wide' if '--wide' in sys.argv else ''
def branch(eng,q,action,goal):
    st,raised,actions=q
    airborne=not eng.on_ground(st)
    for t in range(STEP):
        st=eng.step(st,action and t<4)
        x,dead,mode=eng.info(st)
        if dead:return None
        ground=eng.on_ground(st)
        if airborne and ground:
            v=eng.view(st)
            if mode=='cube' and not v['upside_down'] and v['y']>107:raised=True
        airborne=not ground
        if x>=goal:break
    return st,raised,actions+str(int(action))

def guided_score(p,s,eng,states):
    f=np.stack([stage(s,eng,st,False) for st,_,_ in states])
    z=infer(p,f)[1]
    return np.max(z[:,:3]+.2*z[:,3:],axis=1)

def rollout(s,p,seed):
    _,_,eng=E.engine_for(s)
    goal=s['length']
    rng=np.random.default_rng(seed)
    init=(eng.initial(),False,'')
    frontier=[init]
    best=0
    for tick in range(0,int(goal)+2400,STEP):
        children={}
        for q in frontier:
            for act in (False,True):
                node=branch(eng,q,act,goal)
                if node is None:continue
                st,landed,path=node
                v=eng.view(st)
                if v['x']>=goal:
                    if v['mode']=='cube':return dict(done=True,reach=1.,raised=landed,path=path)
                    continue
                best=max(best,v['x']/goal)
                key=(round(v['x']),round(v['y']),round(v['y_vel'],2),v['on_ground'],v['mode'],v['upside_down'],v['mini'],tuple(sorted(v['activated'])))
                children.setdefault(key,node)
        if not children:break
        frontier=list(children.values())
        if len(frontier)>WIDTH:
            scores=rng.random(len(frontier)) if p is None else guided_score(p,s,eng,frontier)
            frontier=[frontier[i] for i in np.argsort(-scores)[:WIDTH]]
    return dict(done=False,reach=best,raised=False,path='')

def assess(tokens,types,p,seed):
    try:s=CS.render(tokens,types,CS.CHOSEN)
    except (ValueError,CS.TokenError,KeyError,IndexError):return None
    if s['length']<=0:return None
    _,built,eng=E.engine_for(s)
    passive=E.run(eng,built,[],s['length'])['alive']
    out={'passive':passive}
    for arm,params in [('blind',None),('guided',p)]:
        res=rollout(s,params,seed)
        if res['done']:
            inputs=[bit=='1' and t<4 for bit in res['path'] for t in range(STEP)]
            trace=E.run(eng,built,inputs,s['length'])
            assert trace['alive'] and trace['end']['mode']=='cube'
        out[arm]=res
    return out

def rank(a,arm):
    if a is None:return (-1,)
    r=a[arm]
    return (int(r['done']),int(not a['passive']),int(r['raised']),r['reach'])

def pools(name):
    rows=list(E.lines(OUT/'fresh.jsonl')) if name=='fresh' else list(E.lines(C/'original.jsonl'))+list(E.lines(C/'pool.jsonl'))
    groups=[[s for s in rows if s['n']==i] for i in range(18 if name=='fresh' else 30)]
    assert all(len(g)==3 and len({tuple(s['tokens'][:M.HEADER]) for s in g})==1 for g in groups)
    return groups

def main(name):
    L.frozen()
    p=np.load(OUT/'movement.npz')
    old=np.load(C/'movement.npz')
    types=E.load_types()
    dest=OUT/(name+SUFFIX+'_rollouts.jsonl')
    done={r['i'] for r in E.lines(dest)} if dest.exists() else set()
    with dest.open('a') as f:
        for i,g in enumerate(pools(name)):
            if i in done:continue
            tests=[assess(s['tokens'],types,p,[SEED,i,k]) for k,s in enumerate(g)]
            sel={'first':next((k for k,r in enumerate(tests) if r is not None),0),
                 'opening':int(np.argmax([opening_score({'tokens':s['tokens']},old,types) for s in g]))}
            for arm in ['blind','guided']:
                sel[arm]=max(range(3),key=lambda k:rank(tests[k],arm))
            print(json.dumps(dict(i=i,tests=tests,selected=sel)),file=f,flush=True)
            if i%5==4:print(name,i+1,flush=True)
if __name__=='__main__':
    for name in sys.argv[1:]:
        if name!='--wide':main(name)
