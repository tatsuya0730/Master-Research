"""User-fixed round HP settings. Same combat, faster verified continuation loop."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import copy
import json
import random
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
import RPG_20261124 as legacy
from RPG_1013 import Actor
from RPG_20261125_ofat import OFATBattle, indicators
from RPG_20261125_hp_matched import config
from RPG_20261124_analysis import read, fit, predict

ROOT=(PROJECT_ROOT / 'out/2026-11-25/RPG_20261125_hp_round')
HP={1:3600,2:2400,3:1800}
FEATURES={'hp':['hp'],'ltd2':['ltd2'],'time':['time']}
SOURCE_OFFSET=1_500_000_000

class FastBattle(OFATBattle):
    def step(self):
        assert self.config['kind']=='intermediate' and self.config['enemy_tier']==0
        self.turn+=1
        aa,ee=self.teams()
        for a in aa:
            live_e=[e for e in ee if e.hp>0]
            if not live_e or not any(x.hp>0 for x in aa):return
            if a.hp<=0:continue
            if a.id=='priest' and a.mp>=8:
                injured=[x for x in aa if 0<x.hp<x.max_hp]
                if injured:
                    t=min(injured,key=lambda x:x.hp/x.max_hp)
                    if t.hp/t.max_hp<.55:
                        a.mp-=8;t.hp=min(t.max_hp,t.hp+95);continue
            t=min(live_e,key=lambda x:(x.hp,x.id))
            if a.id=='mage' and a.mp>=10:
                a.mp-=10;damage=110
            else:damage=a.attack
            if self.rng.random()<.9:t.hp=max(0,t.hp-damage)
        for e in ee:
            live_a=[a for a in aa if a.hp>0]
            if not live_a or not any(x.hp>0 for x in ee):return
            if e.hp<=0:continue
            t=self.rng.choice(live_a)
            if self.rng.random()<.9:t.hp=max(0,t.hp-e.attack)

    def load(self,saved,seed):
        self.turn=saved['turn'];self.charges=saved['charges'].copy()
        self.actors={k:Actor(**{**v,'buffs':v['buffs'].copy()}) for k,v in saved['actors'].items()}
        self.rng.seed(seed)

class MainBattle(FastBattle):
    def __init__(self,c,seed,policy='rule'):
        super().__init__(c,seed+SOURCE_OFFSET,policy)

def verify():
    turns=restores=0
    for n in (1,2,3):
        c=config(n,HP[n]*n)
        for seed in range(100):
            a=OFATBattle(c,seed);b=FastBattle(c,seed)
            while not a.outcome() and a.turn<100:
                assert a.save()==b.save() and a.rng.getstate()==b.rng.getstate()
                saved=a.save();frozen=copy.deepcopy(saved)
                if a.turn%7==0:
                    aa=OFATBattle(c,0);bb=FastBattle(c,0)
                    aa.load(saved,7000+seed);bb.load(saved,7000+seed)
                    aa.step();bb.step()
                    assert aa.save()==bb.save() and aa.rng.getstate()==bb.rng.getstate()
                    assert saved==frozen
                    restores+=1
                a.step();b.step();turns+=1
            assert a.save()==b.save() and a.outcome()==b.outcome()
    result={'source_trajectories':300,'turns_compared':turns,
            'continuation_restores_compared':restores,'state_and_rng_exact_parity':True}
    (ROOT/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('VERIFIED',result,flush=True)

def analyze(n,folder,reused):
    folder=Path(folder)
    manifest=json.loads((folder/'complete.json').read_text(encoding='utf-8'))
    assert not manifest['source_truncated'] and not manifest['rollout_truncated']
    rows=read(folder/'state_results.csv')
    train=[r for r in rows if r['split']=='train'];test=[r for r in rows if r['split']=='test']
    tb={r['battle_id'] for r in train};eb={r['battle_id'] for r in test}
    assert len(tb)==280 and len(eb)==120 and not tb&eb
    q=np.array([float(r['win_rate']) for r in test])
    report={**manifest,'hp_per_enemy':HP[n],'total_hp':HP[n]*n,'reused':reused,
            'source_folder':str(folder),'actual_source_seed_offset':0 if reused else SOURCE_OFFSET,
            'test_states':len(test),'train_battles':280,'test_battles':120,
            'win_rate_range':[float(q.min()),float(q.max())],
            'saturated':bool(np.ptp(q)==0),'models':{},'brier':{}}
    for key,features in FEATURES.items():
        model=fit(train,features);p=predict(model,test)
        report['models'][key]=model;report['brier'][key]=float(np.mean((p-q)**2+q*(1-q)))
        for i,r in enumerate(test):r['predicted_win_'+key]=float(p[i])
    out=ROOT/f'intermediate_p3_e{n}_rule';out.mkdir(parents=True,exist_ok=True)
    legacy.write_csv(out/'heldout_predictions.csv',test)
    (out/'analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

def run(n):
    if n==1:return analyze(n,'out/2026-11-24/RPG_20261124/intermediate_p3_e1_rule',True)
    legacy.configuration=lambda kind,party,enemies:config(enemies,HP[enemies]*enemies)
    legacy.ExperimentBattle=MainBattle;legacy.scores=indicators
    legacy.run_condition(400+n,'intermediate',3,n,'rule',root=ROOT)
    return analyze(n,ROOT/f'intermediate_p3_e{n}_rule',False)

if __name__=='__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    verify()
    protocol={'hp_per_enemy':HP,'total_hp':[3600,4800,5400],
              'total_base_attack':80,'individual_attack':[[80],[40,40],[27,27,26]],
              'source_battles':400,'train':280,'test':120,'continuations_per_state':64,
              'max_turns':100,'source_seed_offset_new_conditions':SOURCE_OFFSET,
              'continuation_indices_new_conditions':[402,403],
              'baseline_reuse':'out/2026-11-24/RPG_20261124/intermediate_p3_e1_rule',
              'other_conditions':'3 heroes, rule AI, MP/magic/healing, fixed action order, enemies attack only',
              'selection':'User fixed HP values; no outcome-based re-tuning'}
    (ROOT/'protocol.json').write_text(json.dumps(protocol,indent=2),encoding='utf-8')
    results=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for f in as_completed([pool.submit(run,n) for n in (1,2,3)]):results.append(f.result())
    (ROOT/'results.json').write_text(json.dumps(sorted(results,key=lambda r:r['enemies']),ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETE',[(r['enemies'],r['hp_per_enemy'],r['source_wins'],r['test_states']) for r in results],flush=True)
