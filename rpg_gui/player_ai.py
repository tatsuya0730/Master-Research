"""Scripted participant substitutes; never inspect the hidden enemy intent."""
import random

LEGACY_POLICIES = ('careful', 'imperfect', 'offense')
EXPERIMENT_POLICIES = ('random', 'rule', 'q_learning')
POLICIES = LEGACY_POLICIES + EXPERIMENT_POLICIES


class ScriptedPlayer:
    def __init__(self, policy='careful', seed=42):
        if policy not in LEGACY_POLICIES:
            raise ValueError(f'Unknown player policy: {policy}')
        self.policy = policy
        self.rng = random.Random(seed + 90000)

    def plan_round(self, battle):
        for i, hero in enumerate(battle.heroes):
            if hero.hp <= 0:
                continue
            choices = []
            attentive = (self.policy == 'careful' or
                         (self.policy == 'imperfect' and self.rng.random() >= .25))
            if attentive:
                reserved = {t for a, t in battle.plans.values() if a == 'revive'}
                choices += [('revive', j) for j, h in enumerate(battle.heroes)
                            if h.hp == 0 and j not in reserved]
                if i != 2:
                    for j, action in ((2, 'heal'), (1, 'magic')):
                        h = battle.heroes[j]
                        if h.hp > 0 and h.mp < battle.settings['mp_costs'][action]:
                            choices.append(('ether', j))
                if i == 2:
                    low = min((j for j, h in enumerate(battle.heroes) if h.hp > 0),
                              key=lambda j: battle.heroes[j].hp / battle.heroes[j].max_hp)
                    h = battle.heroes[low]
                    if h.max_hp - h.hp >= battle.settings['heal_amount'] * .75:
                        choices.append(('heal', low))
            if i == 1:
                choices.append(('magic', None))
            choices.append(('attack', None))
            for action, target in choices:
                if battle.plan(i, action, target) is None:
                    break
            else:
                raise RuntimeError(f'No legal action for hero {i}')


def legal_choices(battle, actor):
    """Uniform random is over legal (command, target) pairs, including no-op heals."""
    choices = []
    for action in battle.actions(actor):
        targets = range(len(battle.heroes)) if action in ('heal', 'revive', 'ether') else (None,)
        for target in targets:
            if battle.validate(actor, action, target) is None:
                choices.append((action, target))
    return choices


def encode_choice(choice):
    action, target = choice
    return action if target is None else f'{action}:{target}'


def decode_choice(choice):
    action, separator, target = choice.partition(':')
    return action, int(target) if separator else None


class RandomPlayer:
    def __init__(self, seed=42):
        self.rng = random.Random(seed + 90000)

    def plan_round(self, battle):
        for actor, hero in enumerate(battle.heroes):
            if hero.hp > 0:
                action, target = self.rng.choice(legal_choices(battle, actor))
                battle.plan(actor, action, target)


class RulePlayer:
    """Revive, heal at <=50% HP, restore needed MP, otherwise maximum immediate damage."""
    def plan_round(self, battle):
        for actor, hero in enumerate(battle.heroes):
            if hero.hp <= 0:
                continue
            choices = legal_choices(battle, actor)
            revives = [c for c in choices if c[0] == 'revive']
            heals = [c for c in choices if c[0] == 'heal' and
                     battle.heroes[c[1]].hp / battle.heroes[c[1]].max_hp <= .5]
            ethers = [c for c in choices if c[0] == 'ether' and
                      battle.heroes[c[1]].mp < battle.settings['mp_costs'][
                          'heal' if c[1] == 2 else 'magic']]
            if revives:
                choice = revives[0]
            elif heals:
                choice = min(heals, key=lambda c: battle.heroes[c[1]].hp / battle.heroes[c[1]].max_hp)
            elif ethers:
                choice = min(ethers, key=lambda c: 0 if c[1] == 2 else 1)
            else:
                attacks = [c for c in choices if c[0] in ('attack', 'magic')]
                choice = max(attacks, key=lambda c: battle.settings['magic_damage']
                             if c[0] == 'magic' else hero.attack)
            battle.plan(actor, *choice)


class QLearningPlayer:
    """Shared table for three heroes, observing only public state, frozen by default."""
    def __init__(self, model, seed=42, epsilon=0):
        if model.role != 'player':
            raise ValueError('QLearningPlayer requires a player checkpoint')
        self.model, self.epsilon = model, epsilon
        self.rng = random.Random(seed + 90000)
        self.pending = []

    def plan_round(self, battle):
        from q_learning import state_key, settings_id
        if settings_id(battle.settings) != settings_id(self.model.settings):
            raise ValueError('Player model battle settings differ; retrain for the new settings')
        self.pending = []
        observation = battle.snapshot()
        observation.pop('intent')
        for actor, hero in enumerate(battle.heroes):
            if hero.hp <= 0:
                continue
            key = state_key(observation, battle.settings, actor)
            actions = [encode_choice(c) for c in legal_choices(battle, actor)]
            choice = self.model.choose(key, actions, self.rng, self.epsilon)
            battle.plan(actor, *decode_choice(choice))
            self.pending.append((actor, key, choice))

    def learn(self, battle, before):
        from q_learning import state_key
        # Player goal is winning; boss goal is closeness. These rewards are distinct.
        boss_damage = (before['boss_hp'] - battle.boss_hp) / battle.settings['boss_hp']
        party_max = sum(h.max_hp for h in battle.heroes)
        hp_change = (sum(h.hp for h in battle.heroes) - sum(h['hp'] for h in before['heroes'])) / party_max
        reward = boss_damage + .2 * hp_change - .005
        reward += {'victory': 2., 'defeat': -2., 'timeout': -2.}.get(battle.outcome, 0.)
        state = battle.snapshot()
        for actor, key, choice in self.pending:
            actions = [] if battle.outcome or battle.heroes[actor].hp <= 0 else [
                encode_choice(c) for c in legal_choices(battle, actor)]
            self.model.update(key, choice, reward, state_key(state, battle.settings, actor), actions)


def make_player(policy, seed, model=None):
    if policy in LEGACY_POLICIES:
        return ScriptedPlayer(policy, seed)
    if policy == 'random':
        return RandomPlayer(seed)
    if policy == 'rule':
        return RulePlayer()
    if policy == 'q_learning':
        if model is None:
            raise ValueError('q_learning requires a trained --player-model checkpoint')
        return QLearningPlayer(model, seed)
    raise ValueError(f'Unknown player policy: {policy}')
