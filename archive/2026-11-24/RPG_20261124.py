"""Predeclared extension of the November 13 RPG experiment; no old files modified."""
from __future__ import annotations

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import argparse
import copy
import csv
import hashlib
import itertools
import json
import math
import random
import time
from pathlib import Path

from RPG_1013 import Battle, Action, Actor, DEFAULT_CONFIG, RuleHeroAI, RandomBossAI
from RPG_20261110 import Discard, expected_damage, write_csv

ROOT = (PROJECT_ROOT / 'out/2026-11-24/RPG_20261124')
KINDS = ['simple', 'intermediate', 'complex']
POLICIES = ['rule', 'random', 'griefer']
MODELS = {'hp': ['hp'], 'ltd2': ['ltd2'], 'time': ['time'],
          'hp_joint': ['hp', 'hp_level'], 'resource_time': ['resource_time']}


def configuration(kind, party, enemies):
    c = copy.deepcopy(DEFAULT_CONFIG)
    if party == 3:
        del c['actors']['support']
    if kind == 'simple':
        for key, hp, attack in [('warrior', 300, 20), ('mage', 140, 70), ('priest', 220, 40)]:
            c['actors'][key].update(hp=hp, mp=0, attack=attack, armor=0)
        if party == 4:
            c['actors']['support'].update(mp=0, armor=0)
        c['actors']['boss'].update(hp=800, attack=80, armor=0)
    elif kind == 'intermediate':
        for a in c['actors'].values():
            a['armor'] = 0
        c['actors']['boss'].update(hp=3600, attack=80)
    boss = c['actors'].pop('boss')
    for i in range(enemies):
        a = copy.deepcopy(boss)
        # Exact integer partition of the original total HP and base attack.
        for key in ['hp', 'attack']:
            a[key] = boss[key] // enemies + int(i < boss[key] % enemies)
        c['actors']['enemy' + str(i)] = a
    c.update(kind=kind, party=party, enemies=enemies)
    return c


class ExperimentBattle(Battle):
    """Original complex combat through an enemy-local view; original step is inherited."""
    def __init__(self, config, seed, policy='rule'):
        super().__init__(config, seed)
        self.policy = policy
        self.charges = {k: False for k in self.actors if k.startswith('enemy')}
        self.events = self.snapshots = Discard()

    def snapshot(self, phase):
        return None

    def teams(self):
        return ([a for k, a in self.actors.items() if not k.startswith('enemy')],
                [a for k, a in self.actors.items() if k.startswith('enemy')])

    def outcome(self):
        allies, enemies = self.teams()
        a, e = any(x.alive for x in allies), any(x.alive for x in enemies)
        if not a and not e:
            return 'draw'
        return 'win' if not e else 'loss' if not a else None

    def local(self, actor, target, operation, action=None):
        """Reuse original legality/execution/AI without exposing other enemies as allies."""
        original, charged, old_id = self.actors, self.charged, actor.id
        enemy_key = old_id if old_id.startswith('enemy') else target
        enemy = original[enemy_key]
        enemy_id = enemy.id
        self.actors = {k: a for k, a in original.items() if not k.startswith('enemy')}
        self.actors['boss'] = enemy
        enemy.id = 'boss'
        self.charged = self.charges[enemy_key]
        try:
            if operation == 'legal':
                result = Battle.legal_actions(self, actor)
            elif operation == 'choose':
                result = (RandomBossAI() if old_id.startswith('enemy') else RuleHeroAI()).choose(self, actor)
            else:
                mapped = Action(action.skill, 'boss' if action.target == enemy_key else action.target)
                result = Battle.execute(self, actor, mapped)
            self.charges[enemy_key] = self.charged
        finally:
            self.actors, self.charged, enemy.id = original, charged, enemy_id
        if operation == 'legal':
            return [Action(a.skill, enemy_key if a.target == 'boss' else a.target) for a in result]
        if operation == 'choose':
            return Action(result.skill, enemy_key if result.target == 'boss' else result.target)
        return result

    def legal_actions(self, actor):
        # Battle.execute invokes this inside the local view.
        if 'boss' in self.actors:
            return Battle.legal_actions(self, actor)
        if not actor.alive:
            return []
        allies, enemies = self.teams()
        if self.config['kind'] == 'complex':
            if actor.id.startswith('enemy'):
                return self.local(actor, actor.id, 'legal')
            live = [e for e in enemies if e.alive]
            if not live:
                return []
            actions = self.local(actor, live[0].id, 'legal')
            actions += [Action(skill, e.id) for e in live[1:]
                        for skill in ['attack', 'magic']
                        if skill == 'attack' or actor.id == 'mage' and actor.mp >= 10]
            return actions
        if actor.id.startswith('enemy'):
            return [Action('attack', a.id) for a in allies if a.alive]
        actions = [Action('attack', e.id) for e in enemies if e.alive]
        if self.config['kind'] == 'intermediate':
            if actor.id == 'mage' and actor.mp >= 10:
                actions += [Action('magic', e.id) for e in enemies if e.alive]
            if actor.id == 'priest' and actor.mp >= 8:
                actions += [Action('heal', a.id) for a in allies if a.alive and a.hp < a.max_hp]
        return actions

    def choose(self, actor):
        allies, enemies = self.teams()
        legal = self.legal_actions(actor)
        if actor.id.startswith('enemy'):
            return (self.local(actor, actor.id, 'choose') if self.config['kind'] == 'complex'
                    else self.rng.choice(legal))
        if self.policy == 'random':
            return self.rng.choice(legal)
        if self.policy == 'griefer':
            # Avoid recovery; weakest damage against the healthiest enemy.
            if Action('defend') in legal:
                return Action('defend')
            target = max((e for e in enemies if e.alive), key=lambda e: (e.hp, e.id))
            return Action('attack', target.id)
        target = min((e for e in enemies if e.alive), key=lambda e: (e.hp, e.id))
        if self.config['kind'] == 'complex':
            return self.local(actor, target.id, 'choose')
        heals = [a for a in legal if a.skill == 'heal']
        if heals:
            heal = min(heals, key=lambda a: self.actors[a.target].hp/self.actors[a.target].max_hp)
            if self.actors[heal.target].hp/self.actors[heal.target].max_hp < .55:
                return heal
        return Action('magic' if Action('magic', target.id) in legal else 'attack', target.id)

    def execute(self, actor, action):
        if self.config['kind'] == 'complex':
            target = (actor.id if actor.id.startswith('enemy') else
                      action.target if action.target and action.target.startswith('enemy') else
                      next(e.id for e in self.teams()[1] if e.alive))
            return self.local(actor, target, 'execute', action)
        target = self.actors[action.target]
        if action.skill == 'heal':
            actor.mp -= 8
            target.hp = min(target.max_hp, target.hp + 95)
        else:
            damage = actor.attack
            if action.skill == 'magic':
                actor.mp -= 10
                damage = 110
            if self.rng.random() < .9:
                target.hp = max(0, target.hp - damage)
        return {}

    def step(self):
        kind = self.config['kind']
        if kind == 'complex':
            return Battle.step(self)
        self.turn += 1
        allies, enemies = self.teams()
        if kind == 'simple':
            losses = {a.id: 0 for a in self.actors.values()}
            # Original RNG order: hero hit checks, then enemy target and hit.
            for a in allies:
                if a.alive:
                    action = self.choose(a)
                    if self.rng.random() < .9:
                        losses[action.target] += a.attack
            for e in enemies:
                if e.alive:
                    action = self.choose(e)
                    if self.rng.random() < .9:
                        losses[action.target] += e.attack
            for key, value in losses.items():
                self.actors[key].hp = max(0, self.actors[key].hp-value)
        else:
            for a in allies + enemies:
                if self.outcome():
                    break
                if a.alive:
                    self.execute(a, self.choose(a))

    def save(self):
        return {'turn': self.turn, 'charges': self.charges.copy(),
                'actors': {k: copy.deepcopy(vars(a)) for k, a in self.actors.items()}}

    def load(self, saved, seed):
        self.turn = saved['turn']
        self.charges = saved['charges'].copy()
        self.actors = {k: Actor(**copy.deepcopy(v)) for k, v in saved['actors'].items()}
        self.rng.seed(seed)


def power(b, actor, target, magic=False):
    if b.config['kind'] != 'complex':
        return .9 * (110 if magic else actor.attack)
    original = actor.id
    if original.startswith('enemy'):
        actor.id = 'boss'
    try:
        return expected_damage(b, actor, target, 'magic' if magic else 'attack')
    finally:
        actor.id = original


def scores(b):
    allies, enemies = b.teams()
    live_a, live_e = [a for a in allies if a.alive], [e for e in enemies if e.alive]
    ha, he = sum(a.hp for a in allies), sum(e.hp for e in enemies)
    ra, re = ha/sum(a.max_hp for a in allies), he/sum(e.max_hp for e in enemies)
    fire = {a.id: max(sum(power(b, a, e, magic) for e in live_e)/len(live_e)
                      for magic in ([False, True] if a.id == 'mage' and a.mp >= 10 else [False]))
            for a in live_a}
    efire = {}
    for e in live_e:
        single = sum(power(b, e, a) for a in live_a)/len(live_a)
        if b.config['kind'] == 'complex':
            original = e.id
            e.id = 'boss'
            try:
                skills = ['big'] if b.charges[original] else ['area']
                area = max(sum(expected_damage(b, e, a, skill) for a in live_a) for skill in skills)
            finally:
                e.id = original
            efire[e.id] = area if b.charges[e.id] else max(single, area)
        else:
            efire[e.id] = single
    af, ef = sum(fire.values()), sum(efire.values())
    tw, tl = he/af, ha/ef
    # Explicit resource approximation, NOT a second stochastic win estimator.
    # Budget the mage's finite casts and healer's remaining safe action window.
    priest = next((a for a in live_a if a.id == 'priest'), None)
    mage = next((a for a in live_a if a.id == 'mage'), None)
    horizon = tw
    heal_count = 0.
    for _ in range(30):
        capacity = af * horizon
        if mage and b.config['kind'] != 'simple':
            normal = sum(power(b, mage, e) for e in live_e)/len(live_e)
            magical = sum(power(b, mage, e, True) for e in live_e)/len(live_e)
            uses = min(mage.mp//10, horizon)
            capacity += (normal*horizon + max(0., magical-normal)*uses) - fire[mage.id]*horizon
        heal_count = 0.
        if priest and b.config['kind'] != 'simple':
            safe_window = priest.hp / max(ef/len(live_a), 1e-9)
            heal_count = min(priest.mp//8, horizon, safe_window,
                             (sum(a.max_hp-a.hp for a in live_a)+ef*horizon)/95)
            capacity -= fire[priest.id]*heal_count
        revised = he/max(capacity/max(horizon, 1e-9), 1e-9)
        if abs(revised-horizon) < 1e-7:
            horizon = revised
            break
        horizon = .5*horizon + .5*min(revised, 10000.)
    resource_loss = (ha+95*heal_count)/ef
    return {'hp': ra-re, 'hp_level': (ra+re)/2, 'party_hp_ratio': ra, 'enemy_hp_ratio': re,
            'ltd2': sum(math.sqrt(a.hp)*fire[a.id] for a in live_a)
                    -sum(math.sqrt(e.hp)*efire[e.id] for e in live_e),
            'time': (tl-tw)/(tl+tw),
            'resource_time': (resource_loss-horizon)/(resource_loss+horizon),
            't_win': tw, 't_loss': tl, 'resource_t_win': horizon,
            'resource_t_loss': resource_loss, 'estimated_heals': heal_count,
            'priest_alive': int(priest is not None),
            'priest_mp': priest.mp if priest else 0,
            'mage_mp': mage.mp if mage else 0,
            'enemy_alive': len(live_e), 'ally_alive': len(live_a)}


def verify():
    import RPG_20261111 as simple
    import RPG_20261111_intermediate as intermediate
    from RPG_20261110 import QuietBattle
    checks = {}
    for kind in KINDS:
        party = 4 if kind == 'complex' else 3
        for seed in range(12):
            new = ExperimentBattle(configuration(kind, party, 1), seed)
            if kind == 'simple':
                hp, boss, rng = [300, 140, 220], 800, random.Random(seed)
                while not new.outcome() and new.turn < 100:
                    hp, boss, _, _ = simple.step(hp, boss, rng)
                    new.step()
                    assert hp == [a.hp for a in new.teams()[0]] and boss == new.teams()[1][0].hp
                    assert rng.getstate() == new.rng.getstate()
            elif kind == 'intermediate':
                s, rng = intermediate.initial(3600), random.Random(seed)
                while not new.outcome() and new.turn < 100:
                    s, _ = intermediate.step(s, rng)
                    new.step()
                    assert s['hp'] == [a.hp for a in new.teams()[0]]
                    assert s['mp'] == [a.mp for a in new.teams()[0]]
                    assert s['boss_hp'] == new.teams()[1][0].hp
                    assert rng.getstate() == new.rng.getstate()
            else:
                old = QuietBattle(DEFAULT_CONFIG, seed)
                while not new.outcome() and new.turn < 100:
                    old.step()
                    new.step()
                    for key, a in old.actors.items():
                        other = new.actors['enemy0' if key == 'boss' else key]
                        assert (a.hp, a.mp, a.buffs) == (other.hp, other.mp, other.buffs), (seed, old.turn, key)
                    assert old.charged == new.charges['enemy0']
                    assert old.rng.getstate() == new.rng.getstate()
        checks[kind+'_original_parity'] = 12
    for kind, party, enemies, policy in itertools.product(KINDS, [3, 4], [1, 3], POLICIES):
        c = configuration(kind, party, enemies)
        b = ExperimentBattle(c, 123, policy)
        s = b.save()
        assert math.isclose(scores(b)['hp_level'], 1.)
        b.step()
        after = b.save()
        b.load(s, 123)
        b.step()
        assert b.save() == after
        for a in b.actors.values():
            assert 0 <= a.hp <= a.max_hp and 0 <= a.mp <= a.max_mp
    # Equal HP differences, different absolute health, without re-normalizing deaths.
    b = ExperimentBattle(configuration('intermediate', 3, 1), 0)
    full = scores(b)
    for a in b.actors.values():
        a.hp = a.max_hp*.1
    low = scores(b)
    assert abs(full['hp']-low['hp']) < 1e-12
    assert abs(low['hp_level']-.1) < 1e-12
    # Dead priest and exhausted MP must contribute zero recovery budget.
    b.actors['priest'].hp = 0
    assert scores(b)['estimated_heals'] == 0
    b.actors['priest'].hp = 100
    b.actors['priest'].mp = 0
    assert scores(b)['estimated_heals'] == 0
    return checks | {'all_36_restore_checks': True, 'hp_level_checks': True, 'recovery_checks': True}


def run_condition(index, kind, party, enemies, policy, battles=400, repeats=64, root=ROOT):
    tag = f'{kind}_p{party}_e{enemies}_{policy}'
    out = root/tag
    if (out/'complete.json').exists():
        return
    out.mkdir(parents=True, exist_ok=True)
    c = configuration(kind, party, enemies)
    main_seed = {'simple': 20261111, 'intermediate': 80261111, 'complex': 20261110}[kind]
    ids = list(range(battles))
    random.Random(main_seed+111).shuffle(ids)
    train = set(ids[:int(.7*battles)])
    sources, rows, sid = [], [], 0
    started = time.monotonic()
    write_initial = True
    with (out/'sampled_states.jsonl').open('w', encoding='utf-8') as sf, \
         (out/'rollouts.csv').open('w', newline='', encoding='utf-8') as rf:
        writer = csv.writer(rf)
        writer.writerow(['state_id', 'replicate', 'seed', 'outcome', 'remaining_turns'])
        for bid in range(battles):
            b = ExperimentBattle(c, main_seed+bid, policy)
            initial = b.save()
            candidates = []
            while not b.outcome() and b.turn < 100:
                if b.turn > 0:
                    candidates.append(b.save())
                b.step()
            split = 'train' if bid in train else 'test'
            sources.append({'battle_id': bid, 'seed': main_seed+bid, 'split': split,
                            'outcome': b.outcome() or 'truncated', 'turns': b.turn,
                            'available_states': len(candidates)})
            assert [s['turn'] for s in candidates] == list(range(1, b.turn))
            # One shared initial probe per condition; never included in training/testing.
            selected = ([initial] if write_initial else []) + candidates
            write_initial = False
            runner = ExperimentBattle(c, 0, policy)
            for saved in selected:
                runner.load(saved, 0)
                row = {'state_id': sid, 'battle_id': bid,
                       'split': 'initial' if saved['turn'] == 0 else split,
                       'elapsed_turns': saved['turn'], **scores(runner)}
                sf.write(json.dumps({'state_id': sid, 'battle_id': bid, 'state': saved})+'\n')
                counts = dict.fromkeys(['win', 'loss', 'draw', 'truncated'], 0)
                lengths = []
                short = {f'{o}_{n}': 0 for o in ['win', 'loss', 'draw'] for n in [1, 3, 5]}
                for rep in range(repeats):
                    seed = 10**12 + index*10**10 + sid*repeats + rep
                    runner.load(saved, seed)
                    while not runner.outcome() and runner.turn < 100:
                        runner.step()
                    outcome = runner.outcome() or 'truncated'
                    remaining = runner.turn-saved['turn']
                    counts[outcome] += 1
                    lengths.append(remaining)
                    for n in [1, 3, 5]:
                        if outcome != 'truncated':
                            short[f'{outcome}_{n}'] += int(remaining <= n)
                    writer.writerow([sid, rep, seed, outcome, remaining])
                row.update({f'{k}_count': v for k, v in counts.items()})
                row.update({k: v/repeats for k, v in short.items()})
                row.update(win_rate=counts['win']/repeats,
                           remaining_turns=sum(lengths)/repeats, repeats=repeats)
                rows.append(row)
                sid += 1
            if (bid+1) % 50 == 0:
                print(f'{tag}: {bid+1}/{battles}, states={sid}, seconds={time.monotonic()-started:.0f}', flush=True)
        rf.flush()
    write_csv(out/'source_battles.csv', sources)
    write_csv(out/'state_results.csv', rows)
    result = {'tag': tag, 'kind': kind, 'party': party, 'enemies': enemies, 'policy': policy,
              'states': sid-1, 'initial_probes': 1, 'continuations': sid*repeats,
              'source_truncated': sum(r['outcome'] == 'truncated' for r in sources),
              'rollout_truncated': sum(r['truncated_count'] for r in rows),
              'source_wins': sum(r['outcome'] == 'win' for r in sources),
              'seconds': time.monotonic()-started, 'configuration': c}
    (out/'complete.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('COMPLETE '+json.dumps({k: v for k, v in result.items() if k != 'configuration'}), flush=True)


def protocol():
    return {'date_jst': '2026-11-24', 'conditions': list(itertools.product(KINDS, [3, 4], [1, 3], POLICIES)),
            'battles_per_condition': 400, 'repeats': 64, 'train_test': [280, 120],
            'sampling': 'all nonterminal completed turns; one separate initial probe per condition',
            'max_turns': 100, 'pilot': 'none; original balance retained', 'models': MODELS,
            'hp_level': '(party_HP/initial_party_max_HP + enemy_HP/initial_enemy_max_HP)/2',
            'hp_joint': 'two standardized inputs, hp difference and hp level; no scalar advantage order claimed',
            'resource_time': 'finite mage casts; safe-window and MP-limited priest heals; subtract priest attack opportunities; solve attrition horizons by 30 damped fixed point iterations',
            'resource_limits': 'approximation; no future resurrection/buff/speed effects; no predicted future deaths except priest safe window; no target-by-target future enemy elimination; not a complete combat planner',
            'policies': {'rule': 'original rules, including complex 12% alternate action; target lowest current enemy HP',
                         'random': 'uniform over legal action-target pairs',
                         'griefer': 'defend if legal; otherwise normal attack on healthiest enemy; no healing'},
            'simple_policy_limit': 'only attack actions exist; rule and griefer coincide against one enemy; not distinct skill levels',
            'enemy_partition': 'original total max HP and base attack integer-partitioned across 3 enemies; original armor/speed retained',
            'fourth_hero': 'original support HP240 attack30; no skills in simple/intermediate; intermediate MP90 unused',
            'truncation': 'save all; do not issue final probability-performance rankings if any continuation truncated',
            'evaluation': 'Brier on binary win/nonwin; draw separately; source battle bootstrap1000; frozen model; equal-battle sensitivity; Spearman; ordering and adjacent change at win probability gap .20',
            'files_sha256': {p: hashlib.sha256(source_path(p).read_bytes()).hexdigest()
                             for p in ['RPG_20261124.py', 'RPG_1013.py', 'RPG_20261111.py', 'RPG_20261111_intermediate.py']}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--condition', type=int)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--protocol', action='store_true')
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify(), indent=2))
        return
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.protocol:
        p = protocol()
        (ROOT/'manifest.json').write_text(json.dumps(p, indent=2), encoding='utf-8')
        print(json.dumps(p, indent=2))
        return
    p = json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    assert p['files_sha256']['RPG_20261124.py'] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    conditions = p['conditions']
    if args.workers > 1 and args.condition is None:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(run_condition, i, *condition) for i, condition in enumerate(conditions)]
            for future in futures:
                future.result()
        return
    for i in ([args.condition] if args.condition is not None else range(len(conditions))):
        run_condition(i, *conditions[i])


if __name__ == '__main__':
    main()
