"""HP-only difficulty matching, with independent tuning and main seeds."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import copy
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
import RPG_20261124 as legacy
from RPG_20261125_ofat import OFATBattle, indicators
from RPG_20261125_control import config_for
from RPG_20261124_analysis import read, fit, predict

ROOT=(PROJECT_ROOT / 'out/2026-11-25/RPG_20261125_hp_matched')
FEATURES={'hp':['hp'],'ltd2':['ltd2'],'time':['time']}
SOURCE_OFFSET=900_000_000

def config(enemies,total_hp):
    assert total_hp%6==0
    c=config_for('intermediate',enemies,0)
    for key,a in c['actors'].items():
        if key.startswith('enemy'):a['hp']=total_hp//enemies
    assert sum(a['attack'] for k,a in c['actors'].items() if k.startswith('enemy'))==80
    return c

def tune(enemies):
    out=ROOT/f'enemy{enemies}'
    out.mkdir(parents=True,exist_ok=True)
    if (out/'tuning.json').exists():return json.loads((out/'tuning.json').read_text())
    lo,hi={1:(600,3600),2:(3600,7200),3:(3600,10800)}[enemies]
    observations={}
    def evaluate(hp):
        if hp not in observations:
            c=config(enemies,hp);wins=truncated=0
            for i in range(512):
                b=OFATBattle(c,1_200_000_000+enemies*100_000+i)
                while not b.outcome() and b.turn<100:b.step()
                wins+=b.outcome()=='win';truncated+=b.outcome() is None
            assert truncated==0
            observations[hp]={'total_hp':hp,'wins':wins,'battles':512,'win_rate':wins/512}
            print('TUNE',enemies,hp,wins/512,flush=True)
        return observations[hp]['win_rate']
    assert evaluate(lo)>=.5 and evaluate(hi)<=.5
    for _ in range(8):
        mid=6*round((lo+hi)/12)
        if mid in (lo,hi):break
        if evaluate(mid)>.5:lo=mid
        else:hi=mid
    best=min(observations.values(),key=lambda r:(abs(r['win_rate']-.5),r['total_hp']))
    result={'enemies':enemies,'selected_total_hp':best['total_hp'],
            'selected_hp_per_enemy':best['total_hp']//enemies,
            'selected_tuning_win_rate':best['win_rate'],'observations':list(observations.values()),
            'tuning_seed_base':1_200_000_000+enemies*100_000,'selection':'closest to 50%, ties lower HP'}
    (out/'tuning.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

class MainBattle(OFATBattle):
    def __init__(self,c,seed,policy='rule'):
        super().__init__(c,seed+SOURCE_OFFSET,policy)

def main_condition(enemies,total_hp):
    legacy.configuration=lambda kind,party,n:config(n,total_hp)
    legacy.ExperimentBattle=MainBattle
    legacy.scores=indicators
    legacy.run_condition(300+enemies,'intermediate',3,enemies,'rule',battles=400,repeats=64,root=ROOT)
    folder=ROOT/f'intermediate_p3_e{enemies}_rule'
    manifest=json.loads((folder/'complete.json').read_text())
    assert manifest['source_truncated']==0 and manifest['rollout_truncated']==0
    sources=read(folder/'source_battles.csv')
    for r in sources:r['actual_initial_seed']=int(r['seed'])+SOURCE_OFFSET
    legacy.write_csv(folder/'source_battles_actual_seeds.csv',sources)
    rows=read(folder/'state_results.csv')
    train=[r for r in rows if r['split']=='train'];test=[r for r in rows if r['split']=='test']
    tb={r['battle_id'] for r in train};eb={r['battle_id'] for r in test}
    assert len(tb)==280 and len(eb)==120 and not tb&eb
    q=np.array([float(r['win_rate']) for r in test])
    report={**manifest,'total_hp':total_hp,'hp_per_enemy':total_hp//enemies,
            'actual_source_seed_offset':SOURCE_OFFSET,'test_states':len(test),
            'train_battles':280,'test_battles':120,'win_rate_range':[float(q.min()),float(q.max())],
            'saturated':bool(np.ptp(q)==0),'models':{},'brier':{}}
    for key,features in FEATURES.items():
        model=fit(train,features);p=predict(model,test)
        report['models'][key]=model;report['brier'][key]=float(np.mean((p-q)**2+q*(1-q)))
        for i,r in enumerate(test):r['predicted_win_'+key]=float(p[i])
    legacy.write_csv(folder/'heldout_predictions.csv',test)
    (folder/'analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=['tune','main'],required=True)
    args=parser.parse_args();ROOT.mkdir(parents=True,exist_ok=True)
    if args.stage=='tune':
        protocol={'design':'HP-only difficulty matching across 1,2,3 enemies',
            'target_win_rate':.5,'tuning_battles_per_candidate':512,'binary_search_steps':8,
            'selection':'closest tuning win rate to 50%; ties lower HP',
            'main_battles_per_condition':400,'train':280,'test':120,'state_continuations':64,
            'main_actual_source_seed_base':80261111+SOURCE_OFFSET,
            'tuning_seed_bases':[1_200_100_000,1_200_200_000,1_200_300_000],
            'continuation_seed_condition_indices':[301,302,303],
            'total_base_attack':80,'individual_attacks':[[80],[40,40],[27,27,26]],
            'other_conditions':'3 heroes, rule policy, MP/magic/healing, fixed order, enemies attack only',
            'max_turns':100,'HP_grid':'total HP divisible by 6',
            'limitations':'matched initial win rate does not match battle length or state distributions'}
        (ROOT/'protocol.json').write_text(json.dumps(protocol,ensure_ascii=False,indent=2),encoding='utf-8')
        with ProcessPoolExecutor(max_workers=3) as pool:results=list(pool.map(tune,[1,2,3]))
        (ROOT/'selected_hp.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
        print('SELECTED',[(r['enemies'],r['selected_total_hp'],r['selected_tuning_win_rate']) for r in results],flush=True)
    else:
        settings=json.loads((ROOT/'selected_hp.json').read_text())
        results=[]
        with ProcessPoolExecutor(max_workers=3) as pool:
            fs=[pool.submit(main_condition,r['enemies'],r['selected_total_hp']) for r in settings]
            for f in as_completed(fs):results.append(f.result())
        (ROOT/'results.json').write_text(json.dumps(sorted(results,key=lambda r:r['enemies']),ensure_ascii=False,indent=2),encoding='utf-8')
        print('COMPLETE',[(r['enemies'],r['total_hp'],r['source_wins'],r['test_states'],r['saturated']) for r in results],flush=True)
