"""Separate diagnostic probes; never used to fit or select the reported indicators."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import csv
import json
import math
from RPG_20261124 import ROOT, ExperimentBattle, configuration, scores
from RPG_20261110 import write_csv


def main():
    manifest = json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    rows, trials = [], []
    for index, (kind, party, enemies, policy) in enumerate(manifest['conditions']):
        c = configuration(kind, party, enemies)
        for pi, name in enumerate(['full_hp_full_mp', 'low_hp_full_mp', 'low_hp_zero_mp']):
            b = ExperimentBattle(c, 0, policy)
            if pi:
                for team in b.teams():
                    # Integer allocation keeps EACH TEAM's aggregate HP exactly at 10%.
                    desired = round(sum(a.max_hp for a in team)*.1)
                    for a in team:
                        a.hp = math.floor(a.max_hp*.1)
                    for a in sorted(team, key=lambda a: -(a.max_hp*.1-a.hp))[:desired-sum(a.hp for a in team)]:
                        a.hp += 1
                if pi == 2:
                    for a in b.teams()[0]:
                        a.mp = 0
            state = b.save()
            row = {'condition': index, 'kind': kind, 'party': party, 'enemies': enemies,
                   'policy': policy, 'probe': name, **scores(b)}
            counts = dict.fromkeys(['win', 'loss', 'draw', 'truncated'], 0)
            lengths = []
            for rep in range(64):
                seed = 10**15+index*1000000+pi*64+rep
                b.load(state, seed)
                while not b.outcome() and b.turn < 100:
                    b.step()
                outcome = b.outcome() or 'truncated'
                counts[outcome] += 1
                lengths.append(b.turn)
                trials.append({'condition': index, 'probe': name, 'replicate': rep,
                               'seed': seed, 'outcome': outcome, 'turns': b.turn})
            row.update({k+'_count': v for k, v in counts.items()})
            row.update(win_rate=counts['win']/64, mean_turns=sum(lengths)/64)
            rows.append(row)
        a, z = rows[-3], rows[-2]
        assert abs(a['hp']) < 1e-10 and abs(z['hp']) < 1e-10
        assert math.isclose(a['hp_level'], 1) and math.isclose(z['hp_level'], .1)
    write_csv(ROOT/'diagnostic_probes.csv', rows)
    write_csv(ROOT/'diagnostic_rollouts.csv', trials)
    (ROOT/'diagnostic_protocol.json').write_text(json.dumps({
        'role': 'separate synthetic diagnostic states; no model fitting or selection',
        'hp': 'integer apportionment to exactly 10% aggregate HP for each team',
        'mp': 'full or zero; full HP full MP control', 'repeats': 64,
        'caution': 'synthetic states need not be reachable under a policy; sampling uncertainty; not representative prevalence',
        'states': len(rows), 'continuations': len(trials)}, indent=2), encoding='utf-8')
    print('DIAGNOSTIC COMPLETE', len(rows), len(trials), flush=True)


if __name__ == '__main__':
    main()
