"""Small reproducible balance probe; scripted players never read enemy intent."""
import json
import random
from battle import Battle, Intent


PROFILES = {
    'previous': dict(hp=400, items={'revive': 2, 'ether': 3}, strike=22, sweep=14, heavy=48, rest=0),
    'limited_items': dict(hp=400, items={'revive': 1, 'ether': 1}, strike=22, sweep=14, heavy=48, rest=0),
    'current': dict(hp=460, items={'revive': 1, 'ether': 1}, strike=28, sweep=18, heavy=56, rest=0),
}


def trial(profile, seed, policy):
    b = Battle(seed)
    b.boss_hp = b.boss_max_hp = profile['hp']
    b.items = dict(profile['items'])
    rng = random.Random(seed + 90000)
    while not b.outcome:
        old = b.intent
        b.intent = Intent(old.kind, old.target, profile.get(old.kind, 0))
        for i, hero in enumerate(b.heroes):
            if hero.hp <= 0:
                continue
            choices = []
            attentive = policy == 'careful' or (policy == 'imperfect' and rng.random() >= .25)
            if attentive:
                reserved_targets = {t for a, t in b.plans.values() if a == 'revive'}
                choices += [('revive', j) for j, h in enumerate(b.heroes)
                            if h.hp == 0 and j not in reserved_targets]
                if i != 2:
                    choices += [('ether', j) for j in (2, 1)
                                if b.heroes[j].hp > 0 and b.heroes[j].mp < 4]
                if i == 2:
                    low = min((j for j, h in enumerate(b.heroes) if h.hp > 0),
                              key=lambda j: b.heroes[j].hp / b.heroes[j].max_hp)
                    if b.heroes[low].max_hp - b.heroes[low].hp >= 24:
                        choices.append(('heal', low))
            if i == 1:
                choices.append(('magic', None))
            choices.append(('attack', None))
            for action, target in choices:
                if b.plan(i, action, target) is None:
                    break
        b.resolve()
    return dict(won=b.outcome == 'victory', rounds=b.round,
                knockouts=sum(h.hp == 0 for h in b.heroes))


def evaluate(n=200):
    report = {}
    for name, profile in PROFILES.items():
        report[name] = {}
        for policy in ('offense', 'imperfect', 'careful'):
            rows = [trial(profile, seed, policy) for seed in range(n)]
            report[name][policy] = dict(win_rate=sum(r['won'] for r in rows)/n,
                                       mean_rounds=sum(r['rounds'] for r in rows)/n,
                                       mean_terminal_knockouts=sum(r['knockouts'] for r in rows)/n)
    return dict(seeds=n, note='Scripted policies, no human difficulty validation or enemy-intent access.',
                profiles=PROFILES, results=report)


if __name__ == '__main__':
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
