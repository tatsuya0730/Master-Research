"""All nonterminal turn boundaries; original combat engines and source seeds unchanged."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import argparse
import csv
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

ROOT=(PROJECT_ROOT / 'out/2026-11-13/RPG_20261113_allturns')
OLD={'simple':'RPG_20261111','intermediate':'RPG_20261111_intermediate_balanced','complex':'RPG_20261110'}

def simulate(kind):
    out=ROOT/kind
    out.mkdir(parents=True,exist_ok=False)
    # Original engine max_turns=100, so requesting 100 includes every eligible turn.
    args=SimpleNamespace(battles=400,states=100,repeats=64,out=out,seed=20261110,plot_only=False)
    if kind=='simple':
        import RPG_20261111 as engine
        engine.CURRENT_BOSS_HP=800
        engine.simulate(args,out)
    elif kind=='intermediate':
        import RPG_20261111_intermediate as engine
        engine.simulate(args,out,3600)
    else:
        import RPG_20261110 as engine
        engine.simulate(args,out)
    def rows(path):
        with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
    original=rows(output_path(OLD[kind])/'source_battles.csv')
    actual=rows(out/'source_battles.csv')
    assert original==actual,'Source trajectories/splits changed'
    records=rows(out/'state_results.csv')
    for src in actual:
        turns=[int(r['elapsed_turns']) for r in records if r['battle_id']==src['battle_id']]
        assert turns==list(range(1,int(src['turns']))),(src,turns)
        assert len(turns)==int(src['available_states'])
    manifest=json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    manifest.update({'date_jst':'2026-11-13','sampling':'ALL completed-turn nonterminal boundaries, elapsed turns 1 through terminal_turn-1; initial and terminal excluded',
        'pilot':'Prior selected boss balance held fixed; no new selection',
        'source_parity':True,'coverage_verified':True,
        'continuation_seed_note':'Same seed construction as original scripts; state ids change with full coverage, so shared old states may receive different continuation seeds.',
        'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'setting':kind,'states':len(records),'continuations':len(records)*64,'parity':True,'all_turns':True}),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('setting',choices=list(OLD));simulate(parser.parse_args().setting)
