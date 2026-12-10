"""Small, dependency-free tabular Q-learning and versioned JSON checkpoints."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
from battle_config import RULES_VERSION


def settings_id(settings):
    data = deepcopy(settings)
    data.pop('default_seed', None)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


class QTable:
    def __init__(self, role, settings, alpha=.15, gamma=.98):
        if role not in ('player', 'boss'):
            raise ValueError('Q-table role must be player or boss')
        if not 0 < alpha <= 1 or not 0 <= gamma <= 1:
            raise ValueError('Invalid Q-learning alpha/gamma')
        self.role, self.settings = role, deepcopy(settings)
        self.alpha, self.gamma = alpha, gamma
        self.values = {}
        self.training = {}
        self.model_id = 'in_training'

    def choose(self, state, actions, rng, epsilon=0):
        if not actions:
            raise ValueError('No legal actions')
        if epsilon and rng.random() < epsilon:
            return rng.choice(actions)
        row = self.values.get(state, {})
        best = max(row.get(a, 0.) for a in actions)
        return rng.choice([a for a in actions if row.get(a, 0.) == best])

    def update(self, state, action, reward, next_state=None, next_actions=()):
        row = self.values.setdefault(state, {})
        future = max((self.values.get(next_state, {}).get(a, 0.) for a in next_actions), default=0.)
        old = row.get(action, 0.)
        row[action] = old + self.alpha * (reward + self.gamma * future - old)

    def save(self, path):
        payload = dict(schema_version=1, algorithm='tabular_q_learning', feature_version=3,
                       rules_version=RULES_VERSION,
                       role=self.role, settings=self.settings, settings_id=settings_id(self.settings),
                       alpha=self.alpha, gamma=self.gamma, training=self.training, q=self.values)
        self.model_id = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        payload['model_id'] = self.model_id
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    @classmethod
    def load(cls, path, role=None, settings=None):
        payload = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        required = {'model_id', 'schema_version', 'feature_version', 'algorithm', 'role',
                    'settings', 'settings_id', 'alpha', 'gamma', 'training', 'q'}
        if not isinstance(payload, dict) or not required.issubset(payload):
            raise ValueError('Incomplete Q checkpoint')
        identity = payload.pop('model_id')
        actual = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        if identity != actual:
            raise ValueError('Q checkpoint checksum mismatch')
        if (payload['schema_version'] != 1 or payload['feature_version'] != 3 or
                payload['algorithm'] != 'tabular_q_learning'):
            raise ValueError('旧ルールの学習モデルです。新しい環境でプレイヤーとボスを再学習してください。')
        if payload.get('rules_version', 'battle_v1_three_heroes_fixed_order') != RULES_VERSION:
            raise ValueError('Checkpoint battle rules differ; retrain for the current rules')
        if role is not None and payload['role'] != role:
            raise ValueError(f'Expected {role} checkpoint')
        if settings is not None and settings_id(settings) != payload['settings_id']:
            raise ValueError('Checkpoint battle settings differ; retrain for the new settings')
        model = cls(payload['role'], payload['settings'], payload['alpha'], payload['gamma'])
        model.values = payload['q']
        if any(not math.isfinite(v) for row in model.values.values() for v in row.values()):
            raise ValueError('Nonfinite Q value')
        model.training = payload['training']
        model.model_id = identity
        return model


def bucket(value, maximum, bins=4):
    if value <= 0:
        return 0
    return min(bins, 1 + int((value / max(1, maximum)) * (bins - 1)))


def state_key(state, settings, actor=None):
    """Coarse observations; never include hidden intent or pending commands.

    The boss is given the same public HP/MP/items/charge information as the
    player. Identity of the opponent policy is deliberately absent.
    """
    parts = [bucket(state['boss_hp'], settings['boss_hp'], 3),
             min(2, (state['round'] - 1) // 15), int(state['boss_charging']),
             int(state.get('boss_recovering', False))]
    for index, hero in enumerate(state['heroes']):
        # Three HP categories and MP availability keep the baseline table small.
        parts.append(0 if hero['hp'] == 0 else 1 if hero['hp'] <= hero['max_hp'] * .5 else 2)
        if index in (1, 2):
            parts.append(int(hero['mp'] >= settings['mp_costs']['magic' if index == 1 else 'heal']))
    parts += [int(state['items']['revive'] > 0), int(state['items']['ether'] > 0)]
    if actor is not None:
        parts.insert(0, actor)
    return ','.join(map(str, parts))
