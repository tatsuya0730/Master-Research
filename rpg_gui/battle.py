"""Deterministic combat model, independent of the GUI (Python 3.9+)."""
from dataclasses import dataclass, asdict
import random

MP_COSTS = {'magic': 4, 'heal': 4}
BOSS_NAME = '紅翼竜'
BOSS_HP = 460
BOSS_DAMAGE = {'strike': 28, 'sweep': 18, 'charge': 0, 'heavy': 56, 'rest': 0}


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
        self.heroes = [Hero('戦士', '戦士', 90, 90, 0, 0, 12),
                       Hero('魔法使い', '魔法使い', 110, 110, 30, 30, 9),
                       Hero('僧侶', '僧侶', 72, 72, 30, 30, 6)]
        self.boss_max_hp = self.boss_hp = BOSS_HP
        self.round = 1
        self.plans = {}
        self.history = []
        self.events = []
        self.items = {'revive': 1, 'ether': 1}
        self.outcome = None
        self.boss_charging = False
        self.intent = self.choose_intent()

    def snapshot(self):
        return dict(round=self.round, heroes=[asdict(h) for h in self.heroes],
                    boss_hp=self.boss_hp, items=dict(self.items), boss_charging=self.boss_charging,
                    intent=asdict(self.intent), outcome=self.outcome)

    def choose_intent(self):
        kind = ['strike', 'sweep', 'charge', 'heavy', 'rest', 'strike', 'sweep'][
            (self.round - 1) % 7]
        alive = [i for i, h in enumerate(self.heroes) if h.hp > 0]
        return Intent(kind, self.rng.choice(alive) if alive else 0,
                      BOSS_DAMAGE[kind])

    def intent_text(self):
        i = self.intent
        if i.kind == 'rest':
            return '体勢を整える：このラウンドは攻撃しない'
        if i.kind == 'charge':
            return '力をためる：このラウンドは攻撃しない'
        if i.kind == 'sweep':
            return f'烈風：味方全員に {i.damage} ダメージ'
        label = '灼熱ブレス' if i.kind == 'heavy' else '爪撃'
        return f'{label}：{self.heroes[i.target].name}に {i.damage} ダメージ'

    def actions(self, actor):
        special = ['taunt', 'magic', 'heal'][actor]
        return ['attack', 'ether', 'guard', 'revive', special]

    def available_items(self, action, actor):
        return self.items[action] - sum(a == action for i, (a, _) in self.plans.items()
                                        if i != actor)

    def validate(self, actor, action, target=None):
        if self.outcome or self.heroes[actor].hp <= 0:
            return 'このキャラクターは行動できません'
        if action not in self.actions(actor):
            return '使えない行動です'
        cost = MP_COSTS.get(action, 0)
        if self.heroes[actor].mp < cost:
            return 'MPが足りません'
        if action in ('heal', 'revive', 'ether'):
            if target not in range(3):
                return '対象を選んでください'
            if action == 'revive' and self.heroes[target].hp > 0:
                return '戦闘不能の仲間を選んでください'
            if action != 'revive' and self.heroes[target].hp <= 0:
                return '生存している仲間を選んでください'
            if action == 'ether' and self.heroes[target].max_mp == 0:
                return 'MPを持つ仲間を選んでください'
            if action == 'ether' and self.heroes[target].mp >= self.heroes[target].max_mp:
                return 'MPはすでに最大です'
        if action in self.items and self.available_items(action, actor) <= 0:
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
        self.events = []

        def emit(kind, actor, text, impacts=None, action=None):
            messages.append(text)
            self.events.append(dict(kind=kind, actor=actor, text=text,
                                    impacts=impacts or [], action=action, state=self.snapshot()))

        guards = {i for i, (a, _) in plans.items() if a == 'guard'}
        taunter = next((i for i, (a, _) in plans.items() if a == 'taunt'), None)
        # Support before attacks. Every event captures its own visible state.
        for i in alive:
            action, target = plans[i]
            hero = self.heroes[i]
            if action in ('attack', 'magic'):
                continue
            hero.mp -= MP_COSTS.get(action, 0)
            if action == 'heal':
                other = self.heroes[target]
                previous = other.hp
                other.hp = min(other.max_hp, other.hp + 32)
                emit('heal', i, f'{hero.name}の回復魔法！ {other.name}のHPが{other.hp - previous}回復。',
                     [dict(target=target, amount=other.hp - previous, healing=True)])
            elif action == 'guard':
                emit('guard', i, f'{hero.name}は身を守っている。')
            elif action == 'taunt':
                emit('taunt', i, f'{hero.name}の挑発！ 敵の単体攻撃を自分へ引き付ける。')
            elif action == 'revive':
                other = self.heroes[target]
                if other.hp > 0:
                    emit('revive', i, f'{other.name}はすでに復活している。復活薬は消費しなかった。')
                    continue
                self.items['revive'] -= 1
                other.hp = max(1, other.max_hp // 2)
                emit('revive', i, f'{hero.name}は復活薬を使った！ {other.name}がHP{other.hp}で復活！',
                     [dict(target=target, amount=other.hp, healing=True)])
            elif action == 'ether':
                other = self.heroes[target]
                previous = other.mp
                other.mp = min(other.max_mp, other.mp + 15)
                if other.mp == previous:
                    emit('ether', i, f'{other.name}のMPはすでに最大。MP回復薬は消費しなかった。')
                    continue
                self.items['ether'] -= 1
                emit('ether', i, f'{hero.name}はMP回復薬を使った！ {other.name}のMPが{other.mp-previous}回復。',
                     [dict(target=target, amount=other.mp-previous, healing=True, resource='mp')])
        for i in alive:
            action, _ = plans[i]
            if action in ('attack', 'magic'):
                self.heroes[i].mp -= MP_COSTS.get(action, 0)
                damage = 24 if action == 'magic' else self.heroes[i].attack
                self.boss_hp = max(0, self.boss_hp - damage)
                emit(action, i, f'{self.heroes[i].name}の' + ('魔法攻撃' if action == 'magic' else '攻撃')
                     + f'！ ボスに{damage}ダメージ。', [dict(target='boss', amount=damage, healing=False)])
                if not self.boss_hp:
                    self.outcome = 'victory'
                    self.boss_charging = False
                    emit('result', None, f'{BOSS_NAME}を倒した！')
                    break
        if not self.outcome:
            intent = self.intent
            if intent.kind == 'rest':
                self.boss_charging = False
                emit('rest', 'boss', f'{BOSS_NAME}は体勢を整えている。反撃のチャンス！')
            elif intent.kind == 'charge':
                self.boss_charging = True
                emit('charge', 'boss', f'{BOSS_NAME}が力をためている……！', action='charge')
            else:
                self.boss_charging = False
                impacts, damage_messages = [], []
                targets = range(3) if intent.kind == 'sweep' else [taunter if taunter is not None else intent.target]
                for target in targets:
                    if self.heroes[target].hp <= 0:
                        continue
                    receiver = target
                    damage = intent.damage // 2 if receiver in guards else intent.damage
                    hero = self.heroes[receiver]
                    hero.hp = max(0, hero.hp - damage)
                    impacts.append(dict(target=receiver, amount=damage, healing=False))
                    damage_messages.append(f'{hero.name}に{damage}ダメージ！'
                                           + (' 戦闘不能……' if hero.hp == 0 else ''))
                name = {'strike': '爪撃', 'sweep': '烈風', 'heavy': '灼熱ブレス'}[intent.kind]
                emit('enemy_attack', 'boss', f'{BOSS_NAME}の{name}！ ' + ' '.join(damage_messages), impacts,
                     action=intent.kind)
            if all(h.hp <= 0 for h in self.heroes):
                self.outcome = 'defeat'
                emit('result', None, 'パーティーは倒れてしまった……')
        if not self.outcome and self.round >= 40:
            self.outcome = 'timeout'
            emit('result', None, '40ラウンドに到達。戦闘を終了します。')
        self.history.append(dict(before=before,
                                 plans={str(i): dict(action=a, target=t) for i, (a, t) in plans.items()},
                                 messages=messages, events=self.events, after=self.snapshot()))
        self.plans.clear()
        if not self.outcome:
            self.round += 1
            self.intent = self.choose_intent()
        return messages
