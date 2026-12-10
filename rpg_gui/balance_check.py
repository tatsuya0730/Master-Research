"""Small reproducible balance probe; scripted players never read enemy intent."""
import json
from auto_battle import run_battle


PROFILES = {
    'previous': dict(hp=400, items={'revive': 2, 'ether': 3}, strike=22, sweep=14, heavy=48, rest=0),
    'limited_items': dict(hp=400, items={'revive': 1, 'ether': 1}, strike=22, sweep=14, heavy=48, rest=0),
    'current': dict(hp=460, items={'revive': 1, 'ether': 1}, strike=28, sweep=18, heavy=56, rest=0),
}


def trial(profile, seed, policy):
    settings = dict(boss_hp=profile['hp'], initial_items=profile['items'],
                    boss_damage={kind: profile.get(kind, 0)
                                 for kind in ('strike', 'sweep', 'charge', 'heavy', 'rest')})
    b = run_battle(settings=settings, seed=seed, policy=policy)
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
