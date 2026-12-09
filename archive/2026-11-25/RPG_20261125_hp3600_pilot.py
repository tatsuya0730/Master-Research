"""Pilot: 3600 HP per enemy, fixed total initial base attack 80."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
import RPG_20261124 as legacy
from RPG_20261125_ofat import OFATBattle, indicators
from RPG_20261125_control import config_for
from RPG_20261124_analysis import read, fit, predict

ROOT=(PROJECT_ROOT / 'out/2026-11-25/RPG_20261125_hp3600_pilot')
FEATURES={'hp':['hp'],'ltd2':['ltd2'],'time':['time']}

def configuration(kind,party,enemies):
    c=config_for('intermediate',enemies,0)
    for key,a in c['actors'].items():
        if key.startswith('enemy'):a['hp']=3600
    assert sum(a['attack'] for key,a in c['actors'].items() if key.startswith('enemy'))==80
    return c

def run(enemies):
    legacy.configuration=configuration
    legacy.ExperimentBattle=OFATBattle
    legacy.scores=indicators
    legacy.run_condition(200+enemies,'intermediate',3,enemies,'rule',battles=100,repeats=64,root=ROOT)
    folder=ROOT/f'intermediate_p3_e{enemies}_rule'
    manifest=json.loads((folder/'complete.json').read_text())
    rows=read(folder/'state_results.csv')
    train=[r for r in rows if r['split']=='train']
    test=[r for r in rows if r['split']=='test']
    assert len({r['battle_id'] for r in train})==70
    assert len({r['battle_id'] for r in test})==30
    assert not {r['battle_id'] for r in train}&{r['battle_id'] for r in test}
    q=np.array([float(r['win_rate']) for r in test])
    report={**manifest,'test_states':len(test),'train_battles':70,'test_battles':30,
            'saturated':bool(np.ptp(q)==0),'win_rate_range':[float(q.min()),float(q.max())],
            'test_mean_win_rate':float(q.mean()),'models':{},'brier':{}}
    for key,features in FEATURES.items():
        model=fit(train,features)
        p=predict(model,test)
        report['models'][key]=model
        report['brier'][key]=float(np.mean((p-q)**2+q*(1-q))) if not manifest['rollout_truncated'] else None
        for i,r in enumerate(test):r['predicted_win_'+key]=float(p[i])
    legacy.write_csv(folder/'heldout_predictions.csv',test)
    (folder/'analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

if __name__=='__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    protocol={'type':'pilot, not the previous 400-battle main experiment',
        'enemies':[1,2,3],'hp_per_enemy':3600,'total_hp':[3600,7200,10800],
        'total_base_attack':80,'individual_attack':[[80],[40,40],[27,27,26]],
        'party':3,'environment':'intermediate: MP, magic, healing, fixed order',
        'hero_policy':'rule','enemy_policy':'attack only, uniform living target',
        'source_battles_per_condition':100,'train':70,'test':30,'repeats':64,'max_turns':100}
    (ROOT/'protocol.json').write_text(json.dumps(protocol,ensure_ascii=False,indent=2),encoding='utf-8')
    results=[]
    with ProcessPoolExecutor(max_workers=3) as pool:
        for f in as_completed([pool.submit(run,n) for n in [1,2,3]]):results.append(f.result())
    (ROOT/'results.json').write_text(json.dumps(sorted(results,key=lambda r:r['enemies']),ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETE PILOT',[(r['enemies'],r['source_wins'],r['test_states'],r['saturated'],r['rollout_truncated']) for r in results],flush=True)
