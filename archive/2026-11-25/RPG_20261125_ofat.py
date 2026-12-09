"""Seven predeclared one-factor-at-a-time prediction experiments. Old data stay intact."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import copy
import csv
import json
import math
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import RPG_20261124 as old
from RPG_20261125_control import ControlBattle, config_for
from RPG_20261124_analysis import fit, predict, read

ROOT = (PROJECT_ROOT / 'out/2026-11-25/RPG_20261125_ofat')
ARMS = [
    ('env_simple', 'simple', 1, 0, 'simple_p3_e1_rule'),
    ('baseline', 'intermediate', 1, 0, 'intermediate_p3_e1_rule'),
    ('env_complex', 'complex', 1, 0, None),
    ('enemy2', 'intermediate', 2, 0, None),
    ('enemy3', 'intermediate', 3, 0, 'intermediate_p3_e3_rule'),
    ('actions2', 'intermediate', 1, 1, None),
    ('actions3', 'intermediate', 1, 2, None),
]
FEATURES = {'hp': ['hp'], 'ltd2': ['ltd2'], 'time': ['time']}
LegacyBattle = old.ExperimentBattle


class OFATBattle(ControlBattle):
    def __init__(self, config, seed, policy='rule'):
        super().__init__(config, seed, mode='random')

    def choose(self, actor):
        if actor.id.startswith('enemy') and self.config['enemy_tier'] == 0:
            # Preserve the original target-selection RNG order in reusable arms.
            return self.rng.choice([old.Action('attack', a.id) for a in self.teams()[0] if a.alive])
        return super().choose(actor)

    def execute(self, actor, action):
        if self.config['enemy_tier'] == 0:
            return LegacyBattle.execute(self, actor, action)
        return super().execute(actor, action)

    def step(self):
        if self.config['enemy_tier'] == 0:
            return LegacyBattle.step(self)
        return super().step()


def indicators(b):
    # The same three definitions, using the attack actions available in each arm.
    if b.config['enemy_tier'] > 0:
        return b.indicators()
    aa, ee = b.teams()
    a, e = [x for x in aa if x.alive], [x for x in ee if x.alive]
    ha, he = sum(x.hp for x in aa), sum(x.hp for x in ee)
    afire = {x.id: max(sum(old.power(b, x, y, m) for y in e)/len(e)
                       for m in ([False, True] if x.id == 'mage' and x.mp >= 10 else [False])) for x in a}
    efire = {x.id: sum(old.power(b, x, y) for y in a)/len(a) for x in e}
    tw, tl = he/sum(afire.values()), ha/sum(efire.values())
    return {'hp': ha/sum(x.max_hp for x in aa)-he/sum(x.max_hp for x in ee),
            'ltd2': sum(math.sqrt(x.hp)*afire[x.id] for x in a)-sum(math.sqrt(x.hp)*efire[x.id] for x in e),
            'time': (tl-tw)/(tl+tw)}


def run(arm):
    tag, kind, enemies, tier, reuse = arm
    if reuse:
        return tag, str((PROJECT_ROOT / 'out/2026-11-24/RPG_20261124')/reuse), 'reused'
    original_config = old.configuration
    old.configuration = lambda k, p, n: config_for(k, n, tier)
    old.ExperimentBattle = OFATBattle
    old.scores = indicators
    # Distinct continuation stream for new conditions, source split stays fixed.
    index = 100 + [x[0] for x in ARMS].index(tag)
    old.run_condition(index, kind, 3, enemies, 'rule', root=ROOT/tag)
    return tag, str(ROOT/tag/f'{kind}_p3_e{enemies}_rule'), 'new'


def analyze(tag, folder, provenance):
    folder = Path(folder)
    rows = read(folder/'state_results.csv')
    train, test = ([r for r in rows if r['split'] == split] for split in ('train', 'test'))
    tb, eb = ({r['battle_id'] for r in rs} for rs in (train, test))
    assert len(tb) == 280 and len(eb) == 120 and not tb & eb
    manifest = json.loads((folder/'complete.json').read_text())
    assert manifest['source_truncated'] == 0 and manifest['rollout_truncated'] == 0
    q = np.array([float(r['win_rate']) for r in test])
    summary = {'tag': tag, 'source': str(folder), 'provenance': provenance,
               'source_wins': manifest['source_wins'], 'test_states': len(test),
               'test_battles': 120, 'saturated': bool(np.ptp(q) == 0),
               'win_rate_range': [float(q.min()), float(q.max())], 'models': {}, 'brier': {}}
    for key, features in FEATURES.items():
        model = fit(train, features)
        p = predict(model, test)
        summary['models'][key] = model
        # Direct binomial expression, equivalent to all individual outcomes.
        summary['brier'][key] = float(np.mean((p-q)**2+q*(1-q)))
        for i, r in enumerate(test):r['predicted_win_'+key] = float(p[i])
    out = ROOT/tag
    out.mkdir(parents=True, exist_ok=True)
    old.write_csv(out/'heldout_predictions.csv', test)
    (out/'analysis.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


def verify():
    for kind, n in [('simple', 1), ('intermediate', 1), ('intermediate', 3)]:
        for seed in range(5):
            a = old.ExperimentBattle(old.configuration(kind, 3, n), seed, 'rule')
            b = OFATBattle(config_for(kind, n, 0), seed)
            while not a.outcome() and a.turn < 100:
                assert a.outcome() == b.outcome()
                if a.turn:
                    for k,v in indicators(b).items():assert abs(v-old.scores(a)[k]) < 1e-8
                a.step(); b.step()
                assert a.save()['actors'] == {k: {**v, 'mp': a.actors[k].mp, 'max_mp': a.actors[k].max_mp} for k,v in b.save()['actors'].items()}
            assert a.outcome() == b.outcome()
    # Restore must reproduce both future RNG and dynamic state.
    for tier in (1, 2):
        b = OFATBattle(config_for('intermediate', 1, tier), 42)
        for _ in range(4):b.step()
        saved = b.save(); before = copy.deepcopy(saved)
        b.load(saved, 777); b.step(); result = b.save()
        b.load(saved, 777); b.step()
        assert b.save() == result and saved == before
    print('VERIFY passed: baseline parity, indicator parity, restore reproducibility', flush=True)


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    verify()
    protocol = {'design': 'one factor at a time, 7 unique conditions', 'arms': ARMS,
                'party': 3, 'hero_policy': 'rule', 'battles': 400, 'train_battles': 280,
                'test_battles': 120, 'continuations_per_state': 64, 'max_turns': 100,
                'baseline': 'intermediate, fixed actor order, magic/healing, single enemy, attack only',
                'baseline_enemy_total_hp': 3600, 'enemy_count_hp': [3600, 1800, 1200],
                'enemy_count_total_base_attack': 80,
                'environment_factor': 'existing three environment bundles; enemy action policy fixed to single attack',
                'action_tiers': ['attack', 'attack, defend, strong', 'previous + heal, self_buff'],
                'action_policy': 'uniform skills then uniform targets; tier0 uniform attack targets',
                'enemy_mp': '60 total, relevant only to action tiers 2/3',
                'complex_hero_random_action_rate': .12,
                'limitations': ['environment is a bundle, not an isolated mechanic',
                    'same total enemy attack does not preserve effective difficulty',
                    'saturated outcomes cannot discriminate metrics'],
                'metrics': list(FEATURES)}
    (ROOT/'protocol.json').write_text(json.dumps(protocol, ensure_ascii=False, indent=2), encoding='utf-8')
    outputs=[]
    with ProcessPoolExecutor(max_workers=4) as pool:
        for f in as_completed([pool.submit(run, a) for a in ARMS]):outputs.append(f.result())
    summary=[analyze(*x) for x in outputs]
    (ROOT/'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('ALL COMPLETE', [(r['tag'], r['test_states'], r['saturated']) for r in summary], flush=True)


if __name__ == '__main__':main()
