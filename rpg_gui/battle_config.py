"""Fixed battle settings shared by all dragon AI experiments."""
from copy import deepcopy

RULES_VERSION = 'battle_v2_breath_recovery_guard4'

DEFAULT_SEED = 42
BOSS_NAME = '紅翼竜'
BOSS_HP = 460
BOSS_DAMAGE = {'strike': 28, 'sweep': 18, 'charge': 0, 'heavy': 56, 'rest': 0}
HEROES = (
    ('戦士', '戦士', 90, 0, 12),
    ('魔法使い', '魔法使い', 110, 30, 9),
    ('僧侶', '僧侶', 72, 30, 6),
)
MP_COSTS = {'magic': 4, 'heal': 4}
MAGIC_DAMAGE = 24
HEAL_AMOUNT = 32
ETHER_AMOUNT = 15
REVIVE_DIVISOR = 2
GUARD_DIVISOR = 4
INITIAL_ITEMS = {'revive': 1, 'ether': 1}
MAX_ROUNDS = 40


def settings_snapshot():
    """Return a JSON-compatible copy for experiment logs."""
    return deepcopy(dict(default_seed=DEFAULT_SEED, boss_name=BOSS_NAME,
                         boss_hp=BOSS_HP, boss_damage=BOSS_DAMAGE,
                         heroes=[dict(name=n, role=r, max_hp=h, max_mp=m, attack=a)
                                 for n, r, h, m, a in HEROES],
                         mp_costs=MP_COSTS, magic_damage=MAGIC_DAMAGE,
                         heal_amount=HEAL_AMOUNT, ether_amount=ETHER_AMOUNT,
                         revive_divisor=REVIVE_DIVISOR, guard_divisor=GUARD_DIVISOR,
                         initial_items=INITIAL_ITEMS, max_rounds=MAX_ROUNDS))


def resolve_settings(overrides=None):
    """Merge partial JSON settings into defaults and reject invalid experiments."""
    settings = settings_snapshot()
    if overrides is not None:
        if not isinstance(overrides, dict):
            raise ValueError('Battle settings must be a JSON object')
        unknown = set(overrides) - set(settings)
        if unknown:
            raise ValueError(f'Unknown settings: {sorted(unknown)}')
        for key, value in overrides.items():
            if isinstance(settings[key], dict):
                if not isinstance(value, dict) or set(value) - set(settings[key]):
                    raise ValueError(f'Invalid keys for {key}')
                settings[key].update(deepcopy(value))
            else:
                settings[key] = deepcopy(value)

    def integer(value, label, minimum=0):
        if type(value) is not int or value < minimum:
            raise ValueError(f'{label} must be an integer >= {minimum}')

    if type(settings['default_seed']) is not int:
        raise ValueError('default_seed must be an integer')
    if not isinstance(settings['boss_name'], str) or not settings['boss_name'].strip():
        raise ValueError('boss_name must be a nonempty string')
    for key in ('boss_hp', 'revive_divisor', 'guard_divisor', 'max_rounds'):
        integer(settings[key], key, 1)
    for key in ('magic_damage', 'heal_amount', 'ether_amount'):
        integer(settings[key], key)
    for key in ('boss_damage', 'mp_costs', 'initial_items'):
        for name, value in settings[key].items():
            integer(value, f'{key}.{name}')
    for kind in ('charge', 'rest'):
        if settings['boss_damage'][kind] != 0:
            raise ValueError(f'{kind} is a non-damaging action; damage must be 0')
    heroes = settings['heroes']
    if not isinstance(heroes, list) or len(heroes) != 3:
        raise ValueError('heroes must contain exactly three heroes (warrior, mage, priest)')
    required = {'name', 'role', 'max_hp', 'max_mp', 'attack'}
    for index, hero in enumerate(heroes):
        if not isinstance(hero, dict) or set(hero) != required:
            raise ValueError(f'heroes[{index}] must have {sorted(required)}')
        for key in ('name', 'role'):
            if not isinstance(hero[key], str) or not hero[key].strip():
                raise ValueError(f'heroes[{index}].{key} must be a nonempty string')
        for key in ('max_hp', 'max_mp', 'attack'):
            integer(hero[key], f'heroes[{index}].{key}', 1 if key == 'max_hp' else 0)
    return settings


def load_settings(path):
    """Read a complete or partial UTF-8 JSON settings file."""
    import json
    from pathlib import Path
    return resolve_settings(json.loads(Path(path).read_text(encoding='utf-8-sig')))
