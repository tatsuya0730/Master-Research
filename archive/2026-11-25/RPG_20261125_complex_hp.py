"""Increase only environment 3 boss HP, using a predeclared 200-HP grid."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import copy
import json
from pathlib import Path
import numpy as np
import RPG_20261124 as legacy
from RPG_1013 import Battle, Actor, Action
from RPG_20261110 import Discard
from RPG_20261125_control import config_for
from RPG_20261125_ofat import OFATBattle, indicators
from RPG_20261124_analysis import read, fit, predict

ROOT=(PROJECT_ROOT / 'out/2026-11-25/RPG_20261125_complex_hp')
FEATURES={'hp':['hp'],'ltd2':['ltd2'],'time':['time']}
SOURCE_OFFSET=1_800_000_000

def configuration(hp):
    c=config_for('complex',1,0)
    c['actors']['enemy0']['hp']=hp
    return c

class SingleAttackAI:
    def choose(self,b,actor):
        return b.rng.choice([Action('attack',a.id) for a in b.teams()[0] if a.alive])

class SingleBattle(Battle):
    """Original single-boss engine, without repeated enemy-to-boss remapping."""
    def __init__(self,c,seed,policy='rule'):
        c=copy.deepcopy(c)
        c['actors']['boss']=c['actors'].pop('enemy0')
        super().__init__(c,seed,boss_ai=SingleAttackAI())
        self.events=self.snapshots=Discard()

    def snapshot(self,phase):return None

    def teams(self):
        return ([a for k,a in self.actors.items() if k!='boss'],[self.actors['boss']])

    def choose(self,actor):
        return (self.boss_ai if actor.id=='boss' else self.hero_ai).choose(self,actor)

    def outcome(self):
        result=Battle.outcome(self)
        return {'heroes_win':'win','boss_win':'loss'}.get(result)

    def save(self):
        actors={}
        for key,a in self.actors.items():
            v={**vars(a),'buffs':a.buffs.copy()}
            if key=='boss':key='enemy0';v['id']='enemy0'
            actors[key]=v
        return {'turn':self.turn,'charges':{'enemy0':self.charged},'actors':actors}

    def load(self,saved,seed):
        self.turn=saved['turn'];self.charged=saved['charges']['enemy0'];self.actors={}
        for key,v in saved['actors'].items():
            v={**v,'buffs':v['buffs'].copy()}
            if key=='enemy0':key='boss';v['id']='boss'
            self.actors[key]=Actor(**v)
        self.rng.seed(seed)

class MainBattle(SingleBattle):
    def __init__(self,c,seed,policy='rule'):
        super().__init__(c,seed+SOURCE_OFFSET,policy)

def verify():
    turns=restores=0
    for hp in (2200,3600,6200):
        c=configuration(hp)
        for seed in range(40):
            a=OFATBattle(c,seed);b=SingleBattle(c,seed)
            while not a.outcome() and a.turn<100:
                assert a.save()==b.save() and a.rng.getstate()==b.rng.getstate()
                for k,v in indicators(a).items():assert abs(v-indicators(b)[k])<1e-8
                if a.turn%9==0:
                    saved=a.save();frozen=copy.deepcopy(saved)
                    aa=OFATBattle(c,0);bb=SingleBattle(c,0)
                    aa.load(saved,9999+seed);bb.load(saved,9999+seed)
                    aa.step();bb.step()
                    assert aa.save()==bb.save() and aa.rng.getstate()==bb.rng.getstate() and saved==frozen
                    restores+=1
                a.step();b.step();turns+=1
            assert a.save()==b.save() and a.outcome()==b.outcome()
    result={'trajectories':120,'turns':turns,'continuation_restores':restores,
            'exact_state_and_rng_parity':True,'indicator_parity':True}
    (ROOT/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('VERIFY',result,flush=True)

def tune():
    observations={}
    def evaluate(index):
        hp=2200+200*index
        if hp not in observations:
            c=configuration(hp);wins=truncated=0
            for i in range(512):
                b=SingleBattle(c,1_600_000_000+i)
                while not b.outcome() and b.turn<100:b.step()
                wins+=b.outcome()=='win';truncated+=b.outcome() is None
            assert not truncated
            observations[hp]={'hp':hp,'wins':wins,'battles':512,'win_rate':wins/512}
            print('TUNE',hp,wins/512,flush=True)
        return observations[hp]['win_rate']
    lo,hi=0,20
    assert evaluate(lo)>.255 and evaluate(hi)<.255
    while hi-lo>1:
        mid=(lo+hi)//2
        if evaluate(mid)>.255:lo=mid
        else:hi=mid
    best=min(observations.values(),key=lambda r:(abs(r['win_rate']-.255),r['hp']))
    result={'selected_hp':best['hp'],'selected_tuning_win_rate':best['win_rate'],
            'target':.255,'observations':list(observations.values()),'seed_base':1_600_000_000}
    (ROOT/'selection.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

def main(hp):
    legacy.configuration=lambda kind,party,enemies:configuration(hp)
    legacy.ExperimentBattle=MainBattle;legacy.scores=indicators
    legacy.run_condition(503,'complex',3,1,'rule',root=ROOT)
    folder=ROOT/'complex_p3_e1_rule'
    manifest=json.loads((folder/'complete.json').read_text(encoding='utf-8'))
    assert not manifest['source_truncated'] and not manifest['rollout_truncated']
    rows=read(folder/'state_results.csv');train=[r for r in rows if r['split']=='train'];test=[r for r in rows if r['split']=='test']
    tb={r['battle_id'] for r in train};eb={r['battle_id'] for r in test}
    assert len(tb)==280 and len(eb)==120 and not tb&eb
    q=np.array([float(r['win_rate']) for r in test])
    result={**manifest,'boss_hp':hp,'actual_source_seed_offset':SOURCE_OFFSET,
            'test_states':len(test),'win_rate_range':[float(q.min()),float(q.max())],
            'saturated':bool(np.ptp(q)==0),'models':{},'brier':{}}
    for key,features in FEATURES.items():
        model=fit(train,features);p=predict(model,test)
        result['models'][key]=model;result['brier'][key]=float(np.mean((p-q)**2+q*(1-q)))
        for i,r in enumerate(test):r['predicted_win_'+key]=float(p[i])
    legacy.write_csv(folder/'heldout_predictions.csv',test)
    src=read(folder/'source_battles.csv')
    for r in src:r['actual_initial_seed']=int(r['seed'])+SOURCE_OFFSET
    legacy.write_csv(folder/'source_battles_actual_seeds.csv',src)
    (ROOT/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETE FINAL',hp,result['source_wins'],result['test_states'],result['win_rate_range'],flush=True)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=['tune','main'],required=True)
    args=parser.parse_args();ROOT.mkdir(parents=True,exist_ok=True)
    if args.stage=='tune':
        protocol={'change':'environment 3 boss HP only','grid_hp':list(range(2200,6201,200)),
            'pilot_battles_per_candidate':512,'target_win_rate':.255,
            'candidate_selection':'binary bracket; nearest evaluated win rate; ties lower HP',
            'main_battles':400,'train':280,'test':120,'continuations_per_state':64,'max_turns':100,
            'main_actual_source_seed_base':20261110+SOURCE_OFFSET,'main_continuation_index':503,
            'other_conditions':'3 heroes; rule AI including 12% alternatives; speed/resurrection/armor unchanged; boss single attack only',
            'interpretation':'difficulty adjustment, not isolation of resurrection effect'}
        (ROOT/'protocol.json').write_text(json.dumps(protocol,ensure_ascii=False,indent=2),encoding='utf-8')
        verify();print('SELECTED',tune(),flush=True)
    else:main(json.loads((ROOT/'selection.json').read_text())['selected_hp'])
