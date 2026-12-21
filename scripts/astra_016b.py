"""TASK-016B. Frozen model, paired whole draws versus collision-guided suffix resampling."""
import json, sys, time
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
import cube_struct_lm_eval as L
from cube_struct_lm_eval import E, M, CS, RUN
OUT = ROOT/'runs/astra/task016b'
SEED = 16022026

def cut(tokens, stop):
    # Back up before the blocking region. A later object can extend left,
    # so always recheck the entire section from its true spawn.
    walk = M.Walk()
    for w in tokens[:M.HEADER]:
        walk.push(w)
    pos = M.HEADER
    for phrase in M.phrases(tokens):
        if phrase[0] == 'END':
            break
        for w in phrase:
            walk.push(w)
        if walk.x >= stop - 90:
            break
        pos += len(phrase)
    return pos

def used_platform(row, result, types):
    if not L.good(result):
        return False
    sec = CS.render(row['tokens'], types, CS.CHOSEN)
    _, built, eng = E.engine_for(sec)
    inputs = E.unpack(result['route'], result['ticks'])
    trace = E.run(eng,built,inputs,sec['length'])
    taps = E.acting_taps(trace,inputs)
    assert taps is not None
    t = E.run(eng,built,taps,sec['length'])
    assert t['alive']
    stays = L.A.stands(t['x'],[y-15 for y in t['y']],sec['rects'])
    return any(z>1 and b-a>=10 and a>1 for a,b,z in stays)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    L.frozen()
    types = E.load_types()
    vocab, ex = L.load(('val',))
    used = {tuple(r['header_of']) for r in E.lines(RUN/'samples.jsonl')}
    pool = [e for e in ex['val'] if e.band=='normal' and e.key not in used and len(e.ids)<=L.CAP]
    heads = L.headers(pool,'astra016b',4)
    assert len(heads)==12, len(heads)
    p,cfg,_,_=M.load(RUN/'lm_100.npz')
    file=OUT/'rows.jsonl'
    done={(r['arm'],r['i'],r['attempt']):r for r in E.lines(file)} if file.exists() else {}
    with file.open('a') as f:
        for i,e in enumerate(heads):
            head=vocab.decode(e.ids[:M.HEADER])
            for arm in ['retry','guided']:
                prefix=head
                for k in range(4):
                    key=(arm,i,k)
                    if key not in done:
                        if arm=='guided' and prefix==head:
                            row={**done['retry',i,k],'arm':arm,'shared':True}
                        else:
                            t=time.monotonic()
                            nxt=M.lm_writer(p,cfg,vocab,e.cond)
                            g=M.write(nxt,prefix,vocab,np.random.default_rng([SEED,i,k]),1.,.95,L.CAP)
                            sample=dict(g,arm=arm,n=i,band=e.band,level=e.level)
                            result=L.judge(sample,types,15)
                            platform=used_platform(sample,result,types)
                            row=dict(arm=arm,i=i,attempt=k,key=e.key,tokens=g['tokens'],given=len(prefix),
                                     platform=platform,result=result,elapsed=time.monotonic()-t)
                        print(json.dumps(row),file=f,flush=True)
                        done[key]=row
                    row=done[key]
                    r=row['result']
                    prefix=head
                    if arm=='guided' and r.get('search')=='no_route':
                        sec=CS.render(row['tokens'],types,CS.CHOSEN)
                        j=cut(row['tokens'],r['reached']*sec['length'])
                        prefix=row['tokens'][:j]
                print(i,arm,flush=True)
if __name__=='__main__':
    main()

