"""Headless battles using exactly the same Battle model as the participant GUI."""
import argparse
from collections import Counter
from importlib import import_module
import json
from pathlib import Path

from battle import Battle
from battle_config import load_settings, resolve_settings
from dragon_ai import FixedCycleAI
from player_ai import POLICIES, LEGACY_POLICIES, EXPERIMENT_POLICIES, make_player
from closeness import battle_metrics, boss_reward


class ExperimentCancelled(Exception):
    """Requested stop at a safe battle/round boundary."""


def load_ai_factory(spec):
    module_name, separator, class_name = spec.partition(':')
    if not separator or not module_name or not class_name:
        raise ValueError('AI must be specified as module:ClassName')
    return getattr(import_module(module_name), class_name)


def run_battle(settings=None, seed=None, policy='careful', dragon_ai_factory=FixedCycleAI,
               player_model=None, cancel_event=None):
    battle = Battle(seed=seed, settings=settings, dragon_ai=dragon_ai_factory())
    player = make_player(policy, battle.seed, player_model)
    battle.player_metadata = dict(name=policy, version=1,
                                 model_id=player_model.model_id if policy == 'q_learning' else None)
    while not battle.outcome:
        if cancel_event is not None and cancel_event.is_set():
            raise ExperimentCancelled()
        player.plan_round(battle)
        battle.resolve()
    return battle


def battle_log(battle, policy):
    reward_weights = battle.experiment['ai'].get('parameters', {}).get('training_reward')
    return dict(schema_version=7, controller=battle.experiment['ai']['name'],
                ai=battle.experiment['ai'], settings=battle.experiment['settings'],
                seed=battle.seed, player=getattr(battle, 'player_metadata', dict(name=policy, version=1)),
                initial=battle.initial_snapshot, rounds=battle.history, current=battle.snapshot(),
                metrics=battle_metrics(battle),
                boss_rewards=[boss_reward(row['after'], battle.settings, reward_weights)
                              for row in battle.history])


def evaluate(count=100, seed=None, policies=LEGACY_POLICIES, settings=None,
             dragon_ai_factory=FixedCycleAI, log_dir=None, player_model=None,
             on_progress=None, cancel_event=None):
    if type(count) is not int or count <= 0:
        raise ValueError('count must be a positive integer')
    settings = resolve_settings(settings)
    seed = settings['default_seed'] if seed is None else seed
    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    ai_metadata = None
    policies = tuple(policies)
    if not policies:
        raise ValueError('Select at least one player policy')
    completed, total = 0, count * len(policies)
    for policy in policies:
        rows = []
        for index in range(count):
            if cancel_event is not None and cancel_event.is_set():
                raise ExperimentCancelled()
            battle = run_battle(settings, seed + index, policy, dragon_ai_factory, player_model, cancel_event)
            ai_metadata = battle.experiment['ai']
            rows.append(dict(seed=battle.seed, outcome=battle.outcome, rounds=battle.round,
                             boss_hp=battle.boss_hp, hero_hp=[h.hp for h in battle.heroes],
                             hero_mp=[h.mp for h in battle.heroes],
                             terminal_knockouts=sum(h.hp == 0 for h in battle.heroes),
                             **battle_metrics(battle)))
            if log_dir is not None:
                path = log_dir / f'{policy}_{battle.seed}.json'
                path.write_text(json.dumps(battle_log(battle, policy), ensure_ascii=False, indent=2),
                                encoding='utf-8')
            completed += 1
            if on_progress is not None:
                on_progress(completed, total, policy)
        outcomes = Counter(row['outcome'] for row in rows)
        results[policy] = dict(battles=count, victories=outcomes['victory'], defeats=outcomes['defeat'],
                               timeouts=outcomes['timeout'], win_rate=outcomes['victory'] / count,
                               mean_rounds=sum(r['rounds'] for r in rows) / count,
                               mean_terminal_knockouts=sum(r['terminal_knockouts'] for r in rows) / count,
                               mean_hp_gap=sum(r['mean_hp_gap'] for r in rows) / count,
                               mean_terminal_survivor_hp_ratio=sum(r['terminal_survivor_hp_ratio'] for r in rows) / count,
                               close_finish_rate=sum(r['close_finish'] for r in rows) / count,
                               runs=rows)
    return dict(schema_version=1, ai=ai_metadata, settings=settings, seed_start=seed,
                battles_per_policy=count, player_policy_version=1,
                player_model_id=player_model.model_id if player_model else None,
                note='Scripted players do not read enemy intent; these are not human difficulty ratings.',
                results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', help='Partial or complete battle settings JSON')
    parser.add_argument('--battles', type=int, default=100, help='Battles per policy (default: 100)')
    parser.add_argument('--seed', type=int, help='First seed; subsequent battles use consecutive seeds')
    parser.add_argument('--policy', choices=('all', 'experiment') + POLICIES, default='all')
    parser.add_argument('--player-model', help='Frozen player Q checkpoint (required for q_learning)')
    parser.add_argument('--boss-model', help='Frozen boss Q checkpoint; overrides --dragon-ai')
    parser.add_argument('--dragon-ai', default='dragon_ai:FixedCycleAI', help='Importable module:ClassName')
    parser.add_argument('--output', help='Summary JSON path; defaults to stdout')
    parser.add_argument('--log-dir', help='Optional directory for detailed per-battle JSON logs')
    args = parser.parse_args()
    try:
        settings = load_settings(args.config) if args.config else resolve_settings()
        from q_learning import QTable
        from rl_dragon import checkpoint_factory
        player_model = QTable.load(args.player_model, 'player', settings) if args.player_model else None
        if args.policy == 'all':
            policies = POLICIES if player_model else tuple(p for p in POLICIES if p != 'q_learning')
        elif args.policy == 'experiment':
            policies = EXPERIMENT_POLICIES
        else:
            policies = (args.policy,)
        if 'q_learning' in policies and player_model is None:
            raise ValueError('This policy requires --player-model')
        factory = checkpoint_factory(args.boss_model, settings) if args.boss_model else load_ai_factory(args.dragon_ai)
        report = evaluate(args.battles, args.seed, policies, settings,
                          factory, args.log_dir, player_model)
        text = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            path = Path(args.output)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
            for policy, result in report['results'].items():
                print(f"{policy}: {result['victories']}/{result['battles']} wins, "
                      f"mean rounds {result['mean_rounds']:.2f}, timeouts {result['timeouts']}")
            print(f'Saved: {path}')
        else:
            print(text)
    except (ValueError, OSError, ImportError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
