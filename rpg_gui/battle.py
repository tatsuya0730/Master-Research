"""Deterministic combat model, independent of the GUI (Python 3.9+)."""
from dataclasses import dataclass, asdict
import random


@dataclass
class Hero:
    name: str
    role: str
    max_hp: int
    hp: int
    max_mp: int
    mp: int
    attack: int


@dataclass(frozen=True)
class Intent:
    kind: str
    target: int
    damage: int


class Battle:
    """Boss intent is committed before the party chooses actions.

    The initial director is a fixed cycle, not a validated drama controller.
    """
    def __init__(self, seed=42):
        self.seed = seed
        self.rng = random.Random(seed)
        self.heroes = [Hero('アルト', '戦士', 90, 90, 12, 12, 12),
                       Hero('リナ', '守護騎士', 110, 110, 12, 12, 9),
                       Hero('ノア', '白魔道士', 72, 72, 30, 30, 6)]
        self.boss_max_hp = self.boss_hp = 400
        self.round = 1
        self.potions = 3
        self.revivals = 1
        self.plans = {}
        self.history = []
        self.outcome = None
        self.intent = self.choose_intent()

    def snapshot(self):
        return dict(round=self.round, heroes=[asdict(h) for h in self.heroes],
                    boss_hp=self.boss_hp, potions=self.potions, revivals=self.revivals,
                    intent=asdict(self.intent), outcome=self.outcome)

    def choose_intent(self):
        kind = ['strike', 'sweep', 'heavy', 'rest', 'strike', 'sweep'][
            (self.round - 1) % 6]
        alive = [i for i, h in enumerate(self.heroes) if h.hp > 0]
        return Intent(kind, self.rng.choice(alive) if alive else 0,
                      {'strike': 22, 'sweep': 14, 'heavy': 48, 'rest': 0}[kind])

    def intent_text(self):
        i = self.intent
        if i.kind == 'rest':
            return '体勢を整える：このラウンドは攻撃しない'
        if i.kind == 'sweep':
            return f'烈風：味方全員に {i.damage} ダメージ'
        label = 'たたきつけ' if i.kind == 'heavy' else '爪撃'
        return f'{label}：{self.heroes[i.target].name}に {i.damage} ダメージ'

    def actions(self, actor):
        special = ['power', 'cover', 'heal'][actor]
        return ['attack', special, 'guard', 'potion', 'revive']

    def validate(self, actor, action, target=None):
        if self.outcome or self.heroes[actor].hp <= 0:
            return 'このキャラクターは行動できません'
        if action not in self.actions(actor):
            return '使えない行動です'
        cost = {'power': 3, 'cover': 2, 'heal': 4}.get(action, 0)
        if self.heroes[actor].mp < cost:
            return 'MPが足りません'
        if action in ('cover', 'heal', 'potion', 'revive'):
            if target not in range(3):
                return '対象を選んでください'
            if action == 'revive':
                if self.heroes[target].hp > 0:
                    return '戦闘不能の仲間を選んでください'
            elif self.heroes[target].hp <= 0:
                return '生存している仲間を選んでください'
            if action == 'cover' and target == actor:
                return '自分以外の仲間を選んでください'
        for item, amount in [('potion', self.potions), ('revive', self.revivals)]:
            reserved = sum(a == item for idx, (a, _) in self.plans.items() if idx != actor)
            if action == item and reserved >= amount:
                return 'アイテムが足りません（予約済みを含む）'
        return None

    def plan(self, actor, action, target=None):
        error = self.validate(actor, action, target)
        if error:
            return error
        self.plans[actor] = (action, target)
        return None

    def resolve(self):
        alive = [i for i, h in enumerate(self.heroes) if h.hp > 0]
        if self.outcome or any(i not in self.plans for i in alive):
            raise ValueError('生存している全員の行動を指定してください')
        before = self.snapshot()
        plans = dict(self.plans)
        messages = []
        guards = {i for i, (a, _) in plans.items() if a in ('guard', 'cover')}
        covers = {t: i for i, (a, t) in plans.items() if a == 'cover'}
        # Support before attacks; heroes revived this round act next round.
        for i in alive:
            action, target = plans[i]
            hero = self.heroes[i]
            hero.mp -= {'power': 3, 'cover': 2, 'heal': 4}.get(action, 0)
            if action in ('heal', 'potion', 'revive'):
                other = self.heroes[target]
                previous = other.hp
                if action == 'revive':
                    self.revivals -= 1
                    other.hp = max(1, other.max_hp // 2)
                    messages.append(f'{hero.name}はフェニックスの羽を使った！ {other.name}が復活！')
                else:
                    if action == 'potion':
                        self.potions -= 1
                    other.hp = min(other.max_hp, other.hp + (32 if action == 'heal' else 40))
                    messages.append(f'{hero.name}の' + ('ケアル' if action == 'heal' else 'ポーション')
                                    + f'！ {other.name}のHPが{other.hp - previous}回復。')
            elif action == 'guard':
                messages.append(f'{hero.name}は身を守っている。')
            elif action == 'cover':
                messages.append(f'{hero.name}は{self.heroes[target].name}をかばう！')
        for i in alive:
            action, _ = plans[i]
            if action in ('attack', 'power'):
                damage = 26 if action == 'power' else self.heroes[i].attack
                self.boss_hp = max(0, self.boss_hp - damage)
                messages.append(f'{self.heroes[i].name}の' + ('強撃' if action == 'power' else '攻撃')
                                + f'！ ボスに{damage}ダメージ。')
                if not self.boss_hp:
                    self.outcome = 'victory'
                    messages.append('蒼鱗のガルムを倒した！')
                    break
        if not self.outcome:
            intent = self.intent
            if intent.kind == 'rest':
                messages.append('ガルムは体勢を整えている。反撃のチャンス！')
            else:
                targets = range(3) if intent.kind == 'sweep' else [intent.target]
                for target in targets:
                    if self.heroes[target].hp <= 0:
                        continue
                    receiver = covers.get(target, target) if intent.kind != 'sweep' else target
                    if self.heroes[receiver].hp <= 0:
                        receiver = target
                    damage = intent.damage // 2 if receiver in guards else intent.damage
                    hero = self.heroes[receiver]
                    hero.hp = max(0, hero.hp - damage)
                    messages.append(f'{hero.name}に{damage}ダメージ！'
                                    + (' 戦闘不能……' if hero.hp == 0 else ''))
            if all(h.hp <= 0 for h in self.heroes):
                self.outcome = 'defeat'
                messages.append('パーティーは倒れてしまった……')
        if not self.outcome and self.round >= 40:
            self.outcome = 'timeout'
            messages.append('40ラウンドに到達。戦闘を終了します。')
        self.history.append(dict(before=before,
                                 plans={str(i): dict(action=a, target=t) for i, (a, t) in plans.items()},
                                 messages=messages, after=self.snapshot()))
        self.plans.clear()
        if not self.outcome:
            self.round += 1
            self.intent = self.choose_intent()
        return messages
