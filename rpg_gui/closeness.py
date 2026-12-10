"""Explicit close-battle reward and trajectory metrics, shared by evaluation."""
import math

DEFAULT_REWARD = dict(trajectory_weight=1., terminal_weight=2.,
                      timeout_penalty=2., step_penalty=.002)


def reward_settings(overrides=None):
    result = dict(DEFAULT_REWARD)
    if overrides is not None:
        if not isinstance(overrides, dict) or set(overrides) - set(result):
            raise ValueError('Unknown close-battle reward setting')
        result.update(overrides)
    if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in result.values()):
        raise ValueError('Reward weights must be finite nonnegative numbers')
    return result


def hp_point(state, settings):
    party = sum(h['hp'] for h in state['heroes']) / sum(h['max_hp'] for h in state['heroes'])
    boss = state['boss_hp'] / settings['boss_hp']
    return dict(round=state['round'], party_hp_ratio=party, boss_hp_ratio=boss,
                gap=abs(party - boss))


def boss_reward(state, settings, weights=None):
    weights = reward_settings(weights)
    point = hp_point(state, settings)
    trajectory = -weights['trajectory_weight'] * point['gap'] / settings['max_rounds']
    terminal = 0.
    if state['outcome'] in ('victory', 'defeat'):
        terminal = -weights['terminal_weight'] * max(point['party_hp_ratio'], point['boss_hp_ratio'])
    timeout = -weights['timeout_penalty'] if state['outcome'] == 'timeout' else 0.
    step = -weights['step_penalty']
    return dict(total=trajectory + terminal + timeout + step, trajectory=trajectory,
                terminal=terminal, timeout=timeout, step=step)


def battle_metrics(battle):
    # Starting full HP is logged, but excluded from mean gap (otherwise it dilutes it).
    trajectory = [hp_point(battle.initial_snapshot, battle.settings)]
    trajectory += [hp_point(row['after'], battle.settings) for row in battle.history]
    points = trajectory[1:]
    last = trajectory[-1]
    survivor = max(last['party_hp_ratio'], last['boss_hp_ratio'])
    return dict(mean_hp_gap=sum(p['gap'] for p in points) / max(1, len(points)),
                terminal_survivor_hp_ratio=survivor,
                close_finish=battle.outcome in ('victory', 'defeat') and survivor <= .15,
                hp_trajectory=trajectory)
