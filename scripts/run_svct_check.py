# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
"""Prior-art-style service-time baseline (SVC-T) on the main-study UEs, paired with stored EPHEMO runs.
Usage: python scripts/run_svct_check.py  (needs results/metrics_per_ue.csv)"""
import sys,csv,argparse,numpy as np
sys.path.insert(0,'scripts');sys.path.insert(0,'.')
import run_experiments as R
from ephemo6g import ServiceTimePolicy
from concurrent.futures import ProcessPoolExecutor
from scipy.stats import wilcoxon
K=['rlf_per_min','meas_energy_mj_per_min','handovers_per_min','ping_pong_pct','gap_load_pct']
def run(t):
    cfg,tr=R._tracks(t['duration'],t['eph_err'],t['track_seed']);sky=R.make_skyline(t['scenario'],np.random.default_rng(t['sky_seed']))
    ctx=R.build_ue_context(R.WalkerDelta(),cfg,R.LINKS[t['link']],sky,t['lat'],t['lon'],*tr,seed=t['ctx_seed'])
    m=R.run_policy(ctx,ServiceTimePolicy(),seed=t['run_seed']); return t['scenario'],t['ue'],{k:float(m[k]) for k in K}
if __name__=='__main__':
    a=argparse.Namespace(ues=100,ka_ues=40,sweep_ues=40,duration=1800.0,seed=2026)
    T=[t for t in R.build_tasks(a) if t['study']=='main']
    with ProcessPoolExecutor(2) as ex: res=list(ex.map(run,T,chunksize=4))
    st={}
    for r in csv.DictReader(open('results/metrics_per_ue.csv')):
        if r['study']=='main': st[(r['scenario'],int(r['ue']),r['label'])]={k:float(r[k]) for k in K}
    import json
    json.dump([{'scenario':r[0],'ue':r[1],**r[2]} for r in res],open('results/svct_main.json','w'))
    for sc in R.SCENARIOS:
        rs=sorted([r for r in res if r[0]==sc],key=lambda r:r[1])
        print(sc,'SVC-T',{k:round(np.mean([r[2][k] for r in rs]),3) for k in K})
        for lab in ['PRED-K','EPHEMO','EPHEMO-A']:
            print('   ',lab,{k:round(np.mean([st[(sc,r[1],lab)][k] for r in rs]),3) for k in K})
        for e,k in [(e,k) for e in ('EPHEMO','EPHEMO-A') for k in ('rlf_per_min','meas_energy_mj_per_min')]:
            d=np.array([st[(sc,r[1],e)][k]-r[2][k] for r in rs])
            p=1.0 if np.allclose(d,0) else wilcoxon(d,zero_method='pratt').pvalue
            bs=np.random.default_rng(1).choice(d,(5000,d.size)).mean(1)
            print('   ',e,'- SVC-T',k,round(d.mean(),4),[round(np.percentile(bs,2.5),4),round(np.percentile(bs,97.5),4)],'p=%.2g'%p)
