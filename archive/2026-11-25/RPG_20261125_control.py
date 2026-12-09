"""Enemy-action-only trajectory control; isolated from earlier experiments.

Protocol is written before pilot/main. All random streams are local and stable.
"""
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
import json
import math
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from RPG_1013 import Action, Battle
from RPG_20261124 import ExperimentBattle, configuration, power
from RPG_20261124_analysis import fit, predict

ROOT = (PROJECT_ROOT / 'out/2026-11-25/RPG_20261125_control')
KINDS = ['simple', 'intermediate', 'complex']
ARMS = [('base', 1, 0), ('enemy2', 2, 0), ('enemy3', 3, 0),
        ('actions2', 1, 1), ('actions3', 1, 2)]
METRICS = ['hp', 'ltd2', 'time']
MODES = METRICS + ['rule', 'random']
GOALS = ['level', 'comeback']
MAX_TURNS = 100


def seed(*parts):
    return int.from_bytes(hashlib.sha256('|'.join(map(str, parts)).encode()).digest()[:8], 'big')


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def csvout(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def target(goal, turn, horizon):
    x = min(turn / horizon, 1.)
    if goal == 'level':
        return .5
    return .5 - .5*x if x <= .5 else .25 + (x-.5)


def config_for(kind, enemies, tier):
    c = configuration(kind, 3, enemies)
    c.update(enemy_tier=tier, max_turns=MAX_TURNS, alternate_probability=.12)
    for i in range(enemies):
        # Same finite total pool in every arm; no resupply or direct intervention.
        c['actors'][f'enemy{i}']['mp'] = 60 // enemies + int(i < 60 % enemies)
    return c


class ControlBattle(ExperimentBattle):
    def __init__(self, config, rngseed, mode='random', models=None,
                 goal='level', horizon=10, preview=4):
        super().__init__(config, rngseed, 'rule')
        self.mode, self.models, self.goal = mode, models, goal
        self.horizon, self.preview = horizon, preview
        self.action_counts = {}
        self.decisions = self.candidate_samples = 0

    def legal_actions(self, actor):
        # Original hero executor temporarily maps an enemy to 'boss'.
        if 'boss' in self.actors:
            return Battle.legal_actions(self, actor)
        if not actor.alive:
            return []
        if not actor.id.startswith('enemy'):
            return super().legal_actions(actor)
        allies, enemies = self.teams()
        actions = [Action('attack', a.id) for a in allies if a.alive]
        if self.config['enemy_tier'] >= 1:
            actions.append(Action('defend'))
            if actor.mp >= 6:
                actions += [Action('strong', a.id) for a in allies if a.alive]
        if self.config['enemy_tier'] >= 2:
            if actor.mp >= 8:
                actions += [Action('enemy_heal', e.id) for e in enemies
                            if e.alive and e.hp < e.max_hp]
            if actor.mp >= 6 and 'self_buff' not in actor.buffs:
                actions.append(Action('self_buff'))
        return actions

    def choose(self, actor):
        if not actor.id.startswith('enemy'):
            return super().choose(actor)
        legal = self.legal_actions(actor)
        if self.mode in METRICS:
            return self.control_action(actor, legal)
        if self.mode == 'rule':
            heals = [a for a in legal if a.skill == 'enemy_heal'
                     and self.actors[a.target].hp < .5*self.actors[a.target].max_hp]
            if heals:
                return min(heals, key=lambda a: self.actors[a.target].hp/self.actors[a.target].max_hp)
            if Action('self_buff') in legal:
                return Action('self_buff')
            attacks = [a for a in legal if a.skill == 'strong'] or [a for a in legal if a.skill == 'attack']
            return min(attacks, key=lambda a: (self.actors[a.target].hp, a.target))
        # Uniform skills, then uniform targets: adding targets does not reweight skills.
        skill = self.rng.choice(sorted({a.skill for a in legal}))
        return self.rng.choice([a for a in legal if a.skill == skill])

    def control_action(self, actor, legal):
        best, chosen = float('inf'), legal[0]
        # Does not read actual future RNG state; independent planning samples.
        planning = seed('planning', self.seed, self.turn, actor.id)
        desired = target(self.goal, self.turn, self.horizon)
        for action in legal:
            estimates = []
            for r in range(self.preview):
                b = self.fork(planning+r)
                b.execute(b.actors[actor.id], action)
                estimates.append(b.probability(self.mode, self.models))
            loss = (sum(estimates)/len(estimates)-desired)**2
            # Equal loss preserves legal order (attack before defense).
            if loss < best-1e-14:
                best, chosen = loss, action
        self.decisions += 1
        self.candidate_samples += len(legal)*self.preview
        return chosen

    def fork(self, rngseed):
        # Config/model are read-only. Avoid deepcopying the full config for every candidate.
        b = object.__new__(ControlBattle)
        b.config = self.config
        b.seed, b.rng = rngseed, random.Random(rngseed)
        b.actors = copy.deepcopy(self.actors)
        b.turn, b.charged, b.charges = self.turn, self.charged, self.charges.copy()
        b.policy = 'rule'
        b.mode, b.models, b.goal = 'random', self.models, self.goal
        b.horizon, b.preview = self.horizon, self.preview
        b.action_counts = {}
        b.decisions = b.candidate_samples = 0
        return b

    def execute(self, actor, action):
        if not actor.id.startswith('enemy'):
            if self.config['kind'] != 'complex' and action.skill != 'heal':
                if action.skill == 'magic':
                    actor.mp -= 10
                t = self.actors[action.target]
                if self.rng.random() < .9:
                    amount = 110 if action.skill == 'magic' else actor.attack
                    t.hp = max(0, t.hp-max(1, int(amount*(.5 if t.defending else 1))))
                return {}
            return super().execute(actor, action)
        assert action in self.legal_actions(actor), (actor.id, action)
        s = action.skill
        self.action_counts[s] = self.action_counts.get(s, 0)+1
        if s == 'defend':
            actor.defending = True
        elif s == 'self_buff':
            actor.mp -= 6
            actor.buffs['self_buff'] = self.turn+2
        elif s == 'enemy_heal':
            actor.mp -= 8
            t = self.actors[action.target]
            t.hp = min(t.max_hp, t.hp+max(1, round(.08*t.max_hp)))
        else:
            if s == 'strong':
                actor.mp -= 6
            t = self.actors[action.target]
            raw = actor.attack*(1.5 if s == 'strong' else 1)
            if 'self_buff' in actor.buffs:
                raw *= 1.35
            if self.config['kind'] == 'complex':
                raw = max(1, raw-.5*t.armor)
            if t.defending:
                raw *= .5
            if 'ward' in t.buffs:
                raw *= .7
            if self.rng.random() < .9:
                t.hp = max(0, t.hp-max(1, int(raw)))
        assert actor.mp >= 0
        return {}

    def step(self):
        self.turn += 1
        # Defense lasts until the owner's next turn. This gives defense a real
        # effect even in the intermediate environment, where enemies act last.
        if self.config['kind'] == 'simple':
            for a in self.actors.values():
                a.defending = False
            alive = [a for a in self.actors.values() if a.alive]
            choices = {a.id: self.choose(a) for a in alive}
            # Non-damage actions resolve before the simultaneous attack exchange.
            for a in alive:
                if choices[a.id].skill not in ('attack', 'strong', 'magic'):
                    self.execute(a, choices[a.id])
            losses = {k: 0 for k in self.actors}
            for a in alive:
                action = choices[a.id]
                if action.skill in ('attack', 'strong', 'magic'):
                    t = self.actors[action.target]
                    before = t.hp
                    self.execute(a, action)
                    losses[t.id] += before-t.hp
                    t.hp = before
            for key, loss in losses.items():
                self.actors[key].hp = max(0, self.actors[key].hp-loss)
        elif self.config['kind'] == 'intermediate':
            for a in list(self.actors.values()):
                if self.outcome():
                    break
                if a.alive:
                    a.defending = False
                    self.execute(a, self.choose(a))
        else:
            # Enemy action selection happens at its actual handoff, not at round start.
            eligible = [a.id for a in self.actors.values() if a.alive]
            self.rng.shuffle(eligible)
            ties = {key: i for i, key in enumerate(eligible)}
            acted = set()
            while not self.outcome():
                pending = [self.actors[k] for k in eligible if k not in acted and self.actors[k].alive]
                if not pending:
                    break
                a = min(pending, key=lambda a: (-self.speed(a), ties[a.id]))
                a.defending = False
                self.execute(a, self.choose(a))
                acted.add(a.id)
        for a in self.actors.values():
            a.buffs = {k: end for k, end in a.buffs.items() if end > self.turn}
        self._invariants()

    def _invariants(self):
        assert all(0 <= a.hp <= a.max_hp and 0 <= a.mp <= a.max_mp for a in self.actors.values())

    def indicators(self):
        allies, enemies = self.teams()
        la, le = [a for a in allies if a.alive], [e for e in enemies if e.alive]
        ha, he = sum(a.hp for a in allies), sum(e.hp for e in enemies)
        hp = ha/sum(a.max_hp for a in allies)-he/sum(e.max_hp for e in enemies)
        if not la or not le:
            terminal = 1 if not le and la else -1
            return {'hp': hp, 'ltd2': terminal*1e6, 'time': terminal}
        afire = {a.id: max(sum(power(self, a, e, m)*(.5 if e.defending and self.config['kind'] != 'complex' else 1) for e in le)/len(le)
                           for m in ([False, True] if a.id == 'mage' and a.mp >= 10 else [False])) for a in la}
        # Damage-only indicator definitions. Strong attack/buffs are represented;
        # recovery capacity and future defense are intentionally not folded in.
        efire = {}
        for e in le:
            values = []
            for a in la:
                raw = e.attack*(1.5 if self.config['enemy_tier'] >= 1 and e.mp >= 6 else 1)
                if 'self_buff' in e.buffs:
                    raw *= 1.35
                if self.config['kind'] == 'complex':
                    raw = max(1, raw-.5*a.armor)
                if a.defending:
                    raw *= .5
                if 'ward' in a.buffs:
                    raw *= .7
                values.append(.9*max(1, int(raw)))
            efire[e.id] = sum(values)/len(values)
        af, ef = sum(afire.values()), sum(efire.values())
        tw, tl = he/max(af, 1e-9), ha/max(ef, 1e-9)
        return {'hp': hp,
                'ltd2': sum(math.sqrt(a.hp)*afire[a.id] for a in la)-sum(math.sqrt(e.hp)*efire[e.id] for e in le),
                'time': (tl-tw)/(tl+tw)}

    def probability(self, metric, models):
        outcome = self.outcome()
        if outcome:
            return float(outcome == 'win')
        m = models[metric]
        if 'constant' in m:
            return m['constant']
        x = (self.indicators()[metric]-m['center'][0])/m['scale'][0]
        z = max(-40, min(40, m['beta'][0]+m['beta'][1]*x))
        return 1/(1+math.exp(-z))


def saved(b):
    return b.save()


def restored(c, s, rngseed):
    b = ControlBattle(c, rngseed)
    b.load(s, rngseed)
    return b


def finish(b):
    while not b.outcome() and b.turn < MAX_TURNS:
        b.step()
    return b.outcome() or 'truncated'


def continuation(c, state, key, repeats):
    outcomes = []
    for r in range(repeats):
        b = restored(c, state, seed('reference-evaluation', key, r))
        outcomes.append(finish(b))
    return sum(o == 'win' for o in outcomes)/repeats, outcomes.count('truncated')


def conditions():
    return [(i*5+j, k, name, n, tier) for i, k in enumerate(KINDS)
            for j, (name, n, tier) in enumerate(ARMS)]


def protocol(root):
    root.mkdir(parents=True, exist_ok=True)
    data = {
        'date': '2026-11-25', 'conditions': conditions(),
        'hero_policy': 'previous rule; complex includes 12% random alternate action',
        'enemy_actions': {'basic': ['attack'], 'medium': ['attack', 'defend', 'strong'],
                          'rich': ['attack', 'defend', 'strong', 'enemy_heal', 'self_buff']},
        'costs': {'strong': '6 MP; 1.5x attack', 'enemy_heal': '8 MP; 8% target maximum HP rounded',
                  'self_buff': '6 MP; 1.35x attack for casting round and next 2 rounds',
                  'defend': '0 MP; half incoming damage until next own action'},
        'total_enemy_mp': 60, 'total_enemy_hp_attack': 'exact integer partition of original totals; armor/speed unchanged per enemy',
        'environment_changes': 'new enemy action sets in every environment; old complex area/charge removed; complex choices now at actual handoff; simple support resolves before simultaneous damage',
        'calibration': '400 independent random-skill-policy battles per condition; first 280 train, remaining 120 heldout; all pre-terminal end-round states labeled with actual binary eventual outcome, not 64-rollout labels; per-condition univariate logistic fits, equal source-battle weights; constant labels flagged',
        'reference_policy': 'uniform legal skill then uniform legal target, same across all metrics in a condition; depends on condition',
        'goals': {'level': [[0,.5],[1,.5]], 'comeback': [[0,.5],[.5,.25],[1,.75]]},
        'horizon': 'baseline basic-enemy1 random median duration, from calibration 280 training battles, per environment; minimum 4',
        'controller': 'one-action preview, 4 independent planning draws per legal candidate; minimize squared deviation of expected predicted win probability; no future actual RNG read; legal-order tie break',
        'main': '400 independent evaluation battles per group; source seeds disjoint from calibration; same seed paired across modes/goals/arms within environment; streams diverge after different actions',
        'audit': 'first 40 main battles per group selected in advance; initial and quarter/half/three-quarter/full-horizon states; 64 fixed-reference continuations per nonterminal checkpoint; terminal states absorb to 0/1; terminal draw/truncation = nonwin',
        'main_metric': 'mean checkpoint squared error to external rollout-estimated q, with absorbing early terminal states; initial included and shared; finite-64 variance bias retained and separately corrected in output',
        'success': 'audited comeback: nonterminal at middle with q<=.35 and actual eventual hero win; this tests middle inferiority then victory, not every detail of full curve',
        'limit': 'primary q is conditional on future fixed random enemy, not controller continuation or optimal play; no claim of human naturalness; immediate-preview controller may be myopic; no factorial interaction estimable',
        'evaluation_budget': {'source_battles_per_condition': 400, 'main_per_group': 400,
                              'audit_battles_per_group': 40, 'rollouts': 64, 'preview_draws': 4},
        'configuration': {f'{k}_{name}': config_for(k, n, t) for _, k, name, n, t in conditions()}}
    dump(root/'protocol.json', data)
    return data


def run_calibration(job):
    rootstr, entry, count = job
    root = Path(rootstr)
    idx, kind, arm, enemies, tier = entry
    out = root/f'{kind}_{arm}'
    c = config_for(kind, enemies, tier)
    rows, battles = [], []
    for bid in range(count):
        b = ControlBattle(c, seed('calibration', kind, arm, bid))
        local = []
        while not b.outcome() and b.turn < MAX_TURNS:
            local.append({'battle_id': bid, 'turn': b.turn, **b.indicators()})
            b.step()
        outcome = b.outcome() or 'truncated'
        for row in local:
            row.update(win_rate=int(outcome == 'win'), split='train' if bid < int(.7*count) else 'test')
        rows += local
        battles.append({'battle_id': bid, 'turns': b.turn, 'outcome': outcome})
    train = [r for r in rows if r['split'] == 'train']
    test = [r for r in rows if r['split'] == 'test']
    models = {m: fit(train, [m], equal=True) for m in METRICS}
    heldout = {}
    for m in METRICS:
        pred = predict(models[m], test)
        heldout[m] = float(np.mean((pred-np.array([r['win_rate'] for r in test]))**2))
    info = {'kind': kind, 'arm': arm, 'models': models, 'heldout_binary_brier': heldout,
            'source_battles': count, 'source_win_rate': sum(b['outcome']=='win' for b in battles)/count,
            'source_truncations': sum(b['outcome']=='truncated' for b in battles),
            'training_median_turns': statistics.median(b['turns'] for b in battles[:int(.7*count)]),
            'training_states': len(train), 'heldout_states': len(test)}
    dump(out/'models.json', info)
    csvout(out/'calibration_states.csv', rows)
    csvout(out/'calibration_battles.csv', battles)
    return {'stage': 'calibration', 'condition': f'{kind}_{arm}', **{k: info[k] for k in ['source_win_rate', 'source_truncations', 'heldout_binary_brier']}}


def run_group(job):
    rootstr, entry, mode, goal, count, audits, repeats, preview = job
    root = Path(rootstr)
    idx, kind, arm, enemies, tier = entry
    cond = root/f'{kind}_{arm}'
    info = json.loads((cond/'models.json').read_text(encoding='utf-8'))
    h = json.loads((root/'horizons.json').read_text())['horizons'][kind]
    checkpoints = sorted(set([0, round(h*.25), round(h*.5), round(h*.75), h]))
    c = config_for(kind, enemies, tier)
    records, points, all_states = [], [], []
    counts = {}
    start = time.monotonic()
    for bid in range(count):
        b = ControlBattle(c, seed('main', kind, bid), mode, info['models'], goal, h, preview)
        trajectory, capture = [], {}
        while not b.outcome() and b.turn < MAX_TURNS:
            probs = {m: b.probability(m, info['models']) for m in METRICS}
            trajectory.append({'turn': b.turn, **probs})
            if bid < audits and b.turn in checkpoints:
                capture[b.turn] = saved(b)
            b.step()
        outcome = b.outcome() or 'truncated'
        terminal = float(outcome == 'win')
        byturn = {r['turn']: r for r in trajectory}
        # Same grid for all trajectories, including early terminal outcomes.
        proxy_errors = {m: sum(((byturn[t][m] if t in byturn else terminal)-target(goal,t,h))**2
                               for t in range(h+1))/(h+1) for m in METRICS}
        for r in trajectory:
            all_states.append({'battle_id': bid, **r})
        record = {'battle_id': bid, 'outcome': outcome, 'turns': b.turn,
                  'win': int(outcome == 'win'), 'early_end': int(b.turn < h),
                  'decisions': b.decisions, 'candidate_samples': b.candidate_samples,
                  **{f'proxy_mse_{m}': v for m,v in proxy_errors.items()}}
        if bid < audits:
            errs, corrected, middleq, middleterminal = [], [], None, None
            for t in checkpoints:
                terminal_at_checkpoint = t not in capture
                if not terminal_at_checkpoint:
                    q, truncated = continuation(c, capture[t], (kind, arm, bid, t), repeats)
                else:
                    q, truncated = terminal, 0
                desired = target(goal,t,h)
                err = (q-desired)**2
                bias = 0 if terminal_at_checkpoint or repeats <= 1 else q*(1-q)/(repeats-1)
                errs.append(err)
                corrected.append(err-bias)
                if t == round(h*.5):
                    middleq, middleterminal = q, terminal_at_checkpoint
                points.append({'battle_id': bid, 'turn': t, 'target': desired, 'q': q,
                               'terminal': int(terminal_at_checkpoint), 'truncated_rollouts': truncated,
                               'rollouts': 0 if terminal_at_checkpoint else repeats,
                               **{f'predicted_{m}': byturn[t][m] if t in byturn else terminal for m in METRICS}})
            record.update(external_mse=sum(errs)/len(errs), corrected_mse=sum(corrected)/len(corrected),
                          middle_q=middleq, comeback_success=int(not middleterminal and middleq <= .35 and outcome == 'win'))
        else:
            record.update(external_mse='', corrected_mse='', middle_q='', comeback_success='')
        records.append(record)
        for skill, n in b.action_counts.items():
            counts[skill] = counts.get(skill, 0)+n
    summary = {'kind':kind, 'arm':arm, 'enemies':enemies, 'tier':tier, 'mode':mode, 'goal':goal,
               'n':count, 'audit_n':audits, 'horizon':h, 'checkpoints':checkpoints,
               'win_rate':sum(r['win'] for r in records)/count,
               'mean_turns':statistics.mean(r['turns'] for r in records),
               'early_end_rate':statistics.mean(r['early_end'] for r in records),
               'truncated':sum(r['outcome']=='truncated' for r in records),
               'external_mse':statistics.mean(r['external_mse'] for r in records[:audits]),
               'corrected_mse':statistics.mean(r['corrected_mse'] for r in records[:audits]),
               'comeback_success':statistics.mean(r['comeback_success'] for r in records[:audits]),
               'action_counts':counts, 'elapsed_seconds':time.monotonic()-start,
               'total_rollouts':sum(p['rollouts'] for p in points),
               'truncated_rollouts':sum(p['truncated_rollouts'] for p in points)}
    dest = cond/f'{mode}_{goal}'
    csvout(dest/'battles.csv', records)
    csvout(dest/'checkpoints.csv', points)
    csvout(dest/'predicted_trajectories.csv', all_states)
    dump(dest/'summary.json', summary)
    return {'stage':'main', **summary}


def verify():
    for _, k, _, n, tier in conditions():
        c = config_for(k,n,tier)
        b = ControlBattle(c,123)
        assert sum(a.max_hp for a in b.teams()[1]) == configuration(k,3,1)['actors']['enemy0']['hp']
        assert sum(a.attack for a in b.teams()[1]) == configuration(k,3,1)['actors']['enemy0']['attack']
        assert sum(a.max_mp for a in b.teams()[1]) == 60
        legal = b.legal_actions(b.actors['enemy0'])
        before = b.save()
        state = b.rng.getstate()
        for action in legal:
            x = b.fork(77)
            x.execute(x.actors['enemy0'],action)
            x._invariants()
        assert before == b.save() and state == b.rng.getstate(), 'Planning mutated real state/RNG'
        assert finish(b) in ('win','loss','draw','truncated')
        clone = ControlBattle(c,123)
        assert finish(clone) == b.outcome() or b.turn == MAX_TURNS
        assert clone.save() == b.save(), 'Seed repeatability'
        # Continuation serialization retains defense, MP, buffs, charges and round.
        x = restored(c, before, 999)
        y = restored(c, before, 999)
        assert finish(x) == finish(y) and x.save() == y.save()
    c = config_for('intermediate',1,2)
    b = ControlBattle(c,1)
    e = b.actors['enemy0']
    e.hp -= 1000
    b.execute(e,Action('enemy_heal',e.id))
    assert e.hp == e.max_hp-1000+round(.08*e.max_hp) and e.mp == 52
    b.execute(e,Action('defend'))
    assert e.defending
    fake = {m:{'keys':[m], 'center':[0.], 'scale':[1.], 'beta':[0.,1e-3]} for m in METRICS}
    for k in KINDS:
        b = ControlBattle(config_for(k,1,2),12,'hp',fake,horizon=8)
        before, rs = b.save(), b.rng.getstate()
        a = b.choose(b.actors['enemy0'])
        assert a in b.legal_actions(b.actors['enemy0']) and before == b.save() and rs == b.rng.getstate()
    print('VERIFY: passed 15-condition action legality, budgets, planning isolation, deterministic replay, serialization, recovery/defense checks',flush=True)


def parallel(function, jobs, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(function, j) for j in jobs]
        for future in as_completed(futures):
            result = future.result()
            print(json.dumps(result, ensure_ascii=False), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--stage', choices=['protocol','verify','calibrate','pilot','main'], required=True)
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--battles', type=int, default=400)
    p.add_argument('--audit', type=int, default=40)
    p.add_argument('--repeats', type=int, default=64)
    args = p.parse_args()
    if args.stage == 'verify':
        verify()
    elif args.stage == 'protocol':
        protocol(args.root)
        print(args.root/'protocol.json')
    elif args.stage == 'calibrate':
        parallel(run_calibration,[(str(args.root),e,args.battles) for e in conditions()],args.workers)
        h = {k:max(4,round(json.loads((args.root/f'{k}_base/models.json').read_text())['training_median_turns'])) for k in KINDS}
        dump(args.root/'horizons.json',{'horizons':h})
        print('HORIZONS '+json.dumps(h),flush=True)
    else:
        if args.stage == 'pilot':
            entries = [e for e in conditions() if e[2] in ('base','actions3')]
            jobs = [(str(args.root),e,m,g,2,2,8,4) for e in entries for m in ['hp','rule'] for g in GOALS]
            # Pilot uses separate directory, preventing main result overwrite.
            pilot = args.root/'pilot'
            for e in entries:
                name=f'{e[1]}_{e[2]}'
                dump(pilot/name/'models.json',json.loads((args.root/name/'models.json').read_text()))
            dump(pilot/'horizons.json',json.loads((args.root/'horizons.json').read_text()))
            jobs = [(str(pilot),*j[1:]) for j in jobs]
        else:
            jobs = [(str(args.root),e,m,g,args.battles,args.audit,args.repeats,4)
                    for e in conditions() for m in MODES for g in GOALS]
        parallel(run_group,jobs,args.workers)


if __name__ == '__main__':
    main()
