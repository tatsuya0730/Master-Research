"""Train a winning player first, then a close-battle boss against frozen players."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import random

from auto_battle import evaluate, run_battle, ExperimentCancelled
from battle import Battle
from battle_config import load_settings, resolve_settings
from closeness import boss_reward, reward_settings
from dragon_ai import FixedCycleAI
from player_ai import EXPERIMENT_POLICIES, QLearningPlayer, make_player
from q_learning import QTable
from rl_dragon import QLearningDragon

DEFAULT_TRAINING = dict(player_episodes=10000, boss_episodes=20000,
                        eval_battles=100, validation_battles=20, checkpoint_every=1000,
                        seed=42, alpha=.15, gamma=.98,
                        player_epsilon_start=.8, boss_epsilon_start=.6, epsilon_end=.05,
                        reward=reward_settings(),
                        opponent_policies=list(EXPERIMENT_POLICIES),
                        opponent_weights=dict(random=1., rule=1., q_learning=1.))


def training_settings(overrides=None):
    config = deepcopy(DEFAULT_TRAINING)
    if overrides is not None:
        if not isinstance(overrides, dict) or set(overrides) - set(config):
            raise ValueError('Unknown training setting')
        config.update(overrides)
    config['reward'] = reward_settings(config['reward'])
    for key in ('player_episodes', 'boss_episodes', 'eval_battles', 'validation_battles', 'checkpoint_every'):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f'{key} must be a positive integer')
    if type(config['seed']) is not int:
        raise ValueError('seed must be an integer')
    for key in ('player_epsilon_start', 'boss_epsilon_start', 'epsilon_end', 'gamma'):
        if type(config[key]) not in (int, float) or not 0 <= config[key] <= 1:
            raise ValueError(f'{key} must be in [0, 1]')
    if type(config['alpha']) not in (int, float) or not 0 < config['alpha'] <= 1:
        raise ValueError('alpha must be in (0, 1]')
    policies, weights = config['opponent_policies'], config['opponent_weights']
    if (not isinstance(policies, list) or not policies or
            any(p not in EXPERIMENT_POLICIES for p in policies) or len(set(policies)) != len(policies)):
        raise ValueError('学習相手を1種類以上選択してください。')
    if not isinstance(weights, dict) or set(weights) != set(EXPERIMENT_POLICIES):
        raise ValueError('3種類のプレイヤーの選択割合を指定してください。')
    import math
    if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in weights.values()):
        raise ValueError('プレイヤーの選択割合は0以上の有限な数値で指定してください。')
    if any(weights[p] <= 0 for p in policies):
        raise ValueError('選択したプレイヤーの割合は0より大きい値にしてください。')
    return config


def epsilon(episode, total, start, end):
    return start + (end - start) * min(1., episode / max(1, total * .8))


def seed_start(config, domain):
    # Non-overlapping contiguous domains, even when episode counts are increased.
    width = max(1000000, config['player_episodes'], config['boss_episodes'],
                config['validation_battles'], config['eval_battles']) + 1
    index = ('player_train', 'boss_train', 'player_validation', 'boss_validation', 'test').index(domain)
    return config['seed'] + index * width


def episode_return(battle, weights):
    return sum(boss_reward(row['after'], battle.settings, weights)['total'] for row in battle.history)


def validate_player(model, settings, count, seed, cancel_event=None):
    rows = [run_battle(settings, seed + i, 'q_learning', player_model=model,
                       cancel_event=cancel_event) for i in range(count)]
    return (sum(b.outcome == 'victory' for b in rows) / count,
            -sum(b.boss_hp / b.boss_max_hp for b in rows) / count)


def validate_boss(model, player_model, settings, count, seed, weights, policies=EXPERIMENT_POLICIES,
                  cancel_event=None, policy_weights=None):
    returns = []
    total_weight = 0.
    for policy in policies:
        weight = policy_weights[policy] if policy_weights else 1.
        for i in range(count):
            b = run_battle(settings, seed + i, policy,
                           lambda: QLearningDragon(model), player_model, cancel_event)
            returns.append(weight * episode_return(b, weights))
            total_weight += weight
    return sum(returns) / total_weight


def train_player(settings, config, output, progress=print, on_progress=None, cancel_event=None):
    model = QTable('player', settings, config['alpha'], config['gamma'])
    best, curve = (-float('inf'), -float('inf')), []
    for episode in range(config['player_episodes']):
        if cancel_event is not None and cancel_event.is_set():
            raise ExperimentCancelled()
        seed = seed_start(config, 'player_train') + episode
        battle = Battle(seed=seed, settings=settings)
        player = QLearningPlayer(model, seed, epsilon(episode, config['player_episodes'],
                                 config['player_epsilon_start'], config['epsilon_end']))
        while not battle.outcome:
            if cancel_event is not None and cancel_event.is_set():
                raise ExperimentCancelled()
            before = battle.snapshot()
            player.plan_round(battle)
            battle.resolve()
            player.learn(battle, before)
        if (episode + 1) % config['checkpoint_every'] == 0 or episode + 1 == config['player_episodes']:
            score = validate_player(model, settings, config['validation_battles'], seed_start(config, 'player_validation'), cancel_event)
            curve.append(dict(episode=episode + 1, validation_win_rate=score[0],
                              validation_remaining_boss_hp=-score[1], states=len(model.values)))
            if score > best:
                best = score
                model.training = dict(episodes=episode + 1, seed=config['seed'],
                                      opponent='fixed_cycle_v5_charge', objective='player_victory',
                                      config=deepcopy(config), selection='validation_win_rate_then_boss_hp')
                model.save(output)
            progress(f'player {episode + 1}/{config["player_episodes"]}: validation wins={score[0]:.1%}', flush=True)
        if on_progress is not None:
            on_progress(episode + 1, config['player_episodes'], 'プレイヤー学習')
    return QTable.load(output, 'player', settings), curve


def train_boss(settings, config, player_model, output, progress=print, on_progress=None, cancel_event=None):
    config = training_settings(config)
    if 'q_learning' in config['opponent_policies'] and player_model is None:
        raise ValueError('Q-learning opponent requires a frozen player model')
    if player_model is not None:
        from q_learning import settings_id
        if player_model.role != 'player' or settings_id(player_model.settings) != settings_id(settings):
            raise ValueError('Player model is incompatible with this environment')
    model = QTable('boss', settings, config['alpha'], config['gamma'])
    best, curve = -float('inf'), []
    opponent_counts = {policy: 0 for policy in config['opponent_policies']}
    rng = random.Random(config['seed'] + 200000)
    for episode in range(config['boss_episodes']):
        if cancel_event is not None and cancel_event.is_set():
            raise ExperimentCancelled()
        seed = seed_start(config, 'boss_train') + episode
        policy = rng.choices(config['opponent_policies'],
                             weights=[config['opponent_weights'][p] for p in config['opponent_policies']])[0]
        dragon = QLearningDragon(model, epsilon(episode, config['boss_episodes'],
                                  config['boss_epsilon_start'], config['epsilon_end']))
        battle = Battle(seed=seed, settings=settings, dragon_ai=dragon)
        player = make_player(policy, seed, player_model)
        total_reward = 0.
        while not battle.outcome:
            if cancel_event is not None and cancel_event.is_set():
                raise ExperimentCancelled()
            key, action, _ = dragon.decision
            player.plan_round(battle)
            battle.resolve()
            reward = boss_reward(battle.snapshot(), settings, config['reward'])['total']
            total_reward += reward
            next_key, _, next_actions = dragon.decision
            model.update(key, action, reward, next_key, () if battle.outcome else next_actions)
        opponent_counts[policy] += 1
        if (episode + 1) % config['checkpoint_every'] == 0 or episode + 1 == config['boss_episodes']:
            score = validate_boss(model, player_model, settings, config['validation_battles'],
                                  seed_start(config, 'boss_validation'), config['reward'],
                                  config['opponent_policies'], cancel_event, config['opponent_weights'])
            curve.append(dict(episode=episode + 1, validation_mean_return=score,
                              last_training_return=total_reward, states=len(model.values),
                              opponent_counts=dict(opponent_counts)))
            if score > best:
                best = score
                model.training = dict(episodes=episode + 1, seed=seed_start(config, 'boss_train'),
                                      opponents=list(config['opponent_policies']),
                                      opponent_weights=config['opponent_weights'],
                                      opponent_episode_counts=dict(opponent_counts),
                                      player_model_id=player_model.model_id if player_model else None,
                                      objective='hp_ratio_closeness', config=deepcopy(config),
                                      selection='validation_mean_return')
                model.save(output)
            progress(f'boss {episode + 1}/{config["boss_episodes"]}: validation return={score:.4f}', flush=True)
        if on_progress is not None:
            on_progress(episode + 1, config['boss_episodes'], 'ボス学習')
    return QTable.load(output, 'boss', settings), curve


def pipeline(settings, config, output_dir, progress=print):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    player, player_curve = train_player(settings, config, output / 'player_q.json', progress)
    boss, boss_curve = train_boss(settings, config, player, output / 'boss_q.json', progress)
    # The final test seeds are not used for fitting or checkpoint selection.
    reports = {}
    untrained = QTable('boss', settings, config['alpha'], config['gamma'])
    for name, factory in (('fixed_cycle', FixedCycleAI),
                          ('untrained_boss', lambda: QLearningDragon(untrained)),
                          ('learned_boss', lambda: QLearningDragon(boss))):
        reports[name] = evaluate(count=config['eval_battles'], seed=seed_start(config, 'test'),
                                 policies=EXPERIMENT_POLICIES, settings=settings,
                                 dragon_ai_factory=factory, player_model=player)
    report = dict(schema_version=1, settings=settings, training_config=config,
                  player_model_id=player.model_id, boss_model_id=boss.model_id,
                  selected_player_episode=player.training['episodes'],
                  selected_boss_episode=boss.training['episodes'],
                  player_curve=player_curve, boss_curve=boss_curve,
                  seed_domains={name: seed_start(config, name) for name in
                                ('player_train', 'boss_train', 'player_validation', 'boss_validation', 'test')},
                  evaluation=reports,
                  note='Frozen opponents, disjoint train/validation/test seeds. HP closeness is a proxy, not validated human enjoyment.')
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', help='Common battle configuration JSON')
    parser.add_argument('--training-config', help='Training settings JSON')
    parser.add_argument('--player-episodes', type=int)
    parser.add_argument('--boss-episodes', type=int)
    parser.add_argument('--eval-battles', type=int)
    parser.add_argument('--output-dir', default='out/rpg_gui/rl')
    args = parser.parse_args()
    try:
        settings = load_settings(args.config) if args.config else resolve_settings()
        overrides = json.loads(Path(args.training_config).read_text(encoding='utf-8-sig')) if args.training_config else {}
        for key in ('player_episodes', 'boss_episodes', 'eval_battles'):
            value = getattr(args, key)
            if value is not None:
                overrides[key] = value
        report = pipeline(settings, training_settings(overrides), args.output_dir)
        for name, evaluation in report['evaluation'].items():
            for policy, row in evaluation['results'].items():
                print(f'{name}/{policy}: HP gap={row["mean_hp_gap"]:.3f}, '
                      f'close finishes={row["close_finish_rate"]:.1%}, player wins={row["win_rate"]:.1%}, '
                      f'timeouts={row["timeouts"]}')
        print(f'Saved models and report: {args.output_dir}')
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
