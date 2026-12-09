"""Independent file-level coverage, seed and count checks for the saved experiment."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from RPG_20261124 import ROOT


def csvrows(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--partial', action='store_true')
    args = parser.parse_args()
    protocol = json.loads((ROOT/'manifest.json').read_text())
    for name, digest in protocol['files_sha256'].items():
        assert hashlib.sha256(source_path(name).read_bytes()).hexdigest() == digest
    summary = {'conditions': [], 'original_source_parity': {}, 'frozen_code_hashes': True}
    seed_ranges = []
    for index, (kind, party, enemies, policy) in enumerate(protocol['conditions']):
        out = ROOT/f'{kind}_p{party}_e{enemies}_{policy}'
        if args.partial and not (out/'complete.json').exists():
            continue
        names = ['complete.json', 'source_battles.csv', 'state_results.csv',
                 'sampled_states.jsonl', 'rollouts.csv']
        fingerprint = {name: [(out/name).stat().st_size, (out/name).stat().st_mtime_ns] for name in names}
        cache_path = out/'audit_condition.json'
        if cache_path.exists():
            cached = json.loads(cache_path.read_text())
            if cached.get('fingerprint') == fingerprint:
                summary['conditions'].append(cached)
                seed_ranges.append(cached['seed_range'])
                continue
        sources, rows = csvrows(out/'source_battles.csv'), csvrows(out/'state_results.csv')
        complete = json.loads((out/'complete.json').read_text())
        assert len(sources) == 400
        assert sum(s['split'] == 'train' for s in sources) == 280
        assert sum(s['split'] == 'test' for s in sources) == 120
        assert len(rows) == complete['states']+1
        coverage = {}
        for row in rows:
            assert sum(int(row[k+'_count']) for k in ['win', 'loss', 'draw', 'truncated']) == 64
            assert float(row['win_rate']) == int(row['win_count'])/64
            if row['split'] != 'initial':
                coverage.setdefault(row['battle_id'], []).append(int(row['elapsed_turns']))
        for source in sources:
            assert coverage.get(source['battle_id'], []) == list(range(1, int(source['turns'])))
            assert int(source['available_states']) == len(coverage.get(source['battle_id'], []))
        with (out/'sampled_states.jsonl').open(encoding='utf-8') as f:
            state_count = 0
            for line in f:
                saved = json.loads(line)
                row = rows[state_count]
                assert int(row['state_id']) == saved['state_id']
                assert int(row['elapsed_turns']) == saved['state']['turn']
                for a in saved['state']['actors'].values():
                    assert isinstance(a['hp'], int) and 0 <= a['hp'] <= a['max_hp']
                    assert isinstance(a['mp'], int) and 0 <= a['mp'] <= a['max_mp']
                state_count += 1
        assert state_count == len(rows)
        counts = Counter()
        with (out/'rollouts.csv').open(encoding='utf-8') as f:
            trials = 0
            for row in csv.DictReader(f):
                sid, rep, seed = int(row['state_id']), int(row['replicate']), int(row['seed'])
                assert sid == trials//64 and rep == trials % 64
                assert seed == 10**12+index*10**10+sid*64+rep
                assert int(row['remaining_turns']) > 0
                counts[(sid, row['outcome'])] += 1
                trials += 1
        for row in rows:
            for key in ['win', 'loss', 'draw', 'truncated']:
                assert counts[(int(row['state_id']), key)] == int(row[key+'_count'])
        assert trials == len(rows)*64 == complete['continuations']
        seed_ranges.append([10**12+index*10**10, 10**12+index*10**10+trials-1])
        condition_summary = {'tag': out.name, 'states': state_count,
                                      'trials': trials, 'coverage': True, 'binary_counts': True,
                                      'actor_bounds': True, 'seed_sequence_unique': True,
                                      'seed_range': seed_ranges[-1], 'fingerprint': fingerprint}
        cache_path.write_text(json.dumps(condition_summary, indent=2), encoding='utf-8')
        summary['conditions'].append(condition_summary)
        print('AUDITED', out.name, flush=True)
    assert all(a[1] < b[0] for a, b in zip(seed_ranges[:-1], seed_ranges[1:]))
    for kind, party in [('simple', 3), ('intermediate', 3), ('complex', 4)]:
        old = csvrows((PROJECT_ROOT / 'out/2026-11-13/RPG_20261113_allturns')/kind/'source_battles.csv')
        new = csvrows(ROOT/f'{kind}_p{party}_e1_rule'/'source_battles.csv')
        fields = ['battle_id', 'seed', 'split', 'turns', 'available_states']
        mapping = {'heroes_win': 'win', 'boss_win': 'loss'}
        assert len(old) == len(new) == 400
        for a, b in zip(old, new):
            assert all(a[k] == b[k] for k in fields), (kind, a, b)
            assert mapping.get(a['outcome'], a['outcome']) == b['outcome']
        summary['original_source_parity'][kind] = 400
    summary['all_continuation_seeds_unique'] = True
    summary['total_main_continuations'] = sum(r['trials'] for r in summary['conditions'])
    probes = csvrows(ROOT/'diagnostic_probes.csv')
    diagnostic_trials = csvrows(ROOT/'diagnostic_rollouts.csv')
    assert len(probes) == 108 and len(diagnostic_trials) == 6912
    diagnostic_counts = Counter((r['condition'], r['probe'], r['outcome']) for r in diagnostic_trials)
    seeds = [int(r['seed']) for r in diagnostic_trials]
    assert len(set(seeds)) == len(seeds) and min(seeds) > max(r[1] for r in seed_ranges)
    for r in probes:
        assert abs(float(r['hp'])) < 1e-10
        assert abs(float(r['hp_level'])-(1. if r['probe'] == 'full_hp_full_mp' else .1)) < 1e-10
        assert sum(int(r[k+'_count']) for k in ['win', 'loss', 'draw', 'truncated']) == 64
        for key in ['win', 'loss', 'draw', 'truncated']:
            assert diagnostic_counts[(r['condition'], r['probe'], key)] == int(r[key+'_count'])
        assert float(r['win_rate']) == int(r['win_count'])/64
    summary['diagnostics'] = {'states': 108, 'continuations': 6912, 'counts_verified': True,
                              'seeds_unique_and_separate': True, 'equal_hp_difference': True}
    (ROOT/('audit_partial.json' if args.partial else 'audit.json')).write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print('AUDIT PASSED', summary['total_main_continuations'], flush=True)


if __name__ == '__main__':
    main()
