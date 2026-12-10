"""Q-learning dragon using the existing common Battle engine."""
from q_learning import state_key


def boss_actions(state):
    alive = [i for i, h in enumerate(state['heroes']) if h['hp'] > 0]
    if state.get('boss_recovering', False):
        return ['rest']
    # A learned heavy attack requires a visible charge round, then must be discharged.
    if state['boss_charging']:
        return [f'heavy:{i}' for i in alive]
    return [f'strike:{i}' for i in alive] + ['sweep', 'charge', 'rest']


class QLearningDragon:
    def __init__(self, model, epsilon=0):
        if model.role != 'boss':
            raise ValueError('QLearningDragon requires a boss checkpoint')
        self.model, self.epsilon = model, epsilon
        self.decision = None

    def choose(self, state, rng):
        key = state_key(state, self.model.settings)
        actions = boss_actions(state)
        action = self.model.choose(key, actions, rng, self.epsilon)
        self.decision = (key, action, actions)
        kind, separator, target = action.partition(':')
        return kind, int(target) if separator else 0

    def metadata(self):
        return dict(name='q_learning_dragon', version=2,
                    parameters=dict(model_id=self.model.model_id, epsilon=self.epsilon,
                                    heavy_requires_charge=True, rest_after_heavy=True, feature_version=3,
                                    training_reward=self.model.training.get('config', {}).get('reward')))


def checkpoint_factory(path, settings):
    from q_learning import QTable
    model = QTable.load(path, role='boss', settings=settings)
    return lambda: QLearningDragon(model)
