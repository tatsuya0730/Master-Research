"""Dragon decision policies. No GUI or damage resolution belongs here."""
from typing import Protocol
import random


class DragonAI(Protocol):
    """Create one instance per battle; use the supplied RNG for reproducibility.

    state is a detached battle snapshot without current plans or intent.
    Return (action kind, target index). Damage is assigned by battle rules.
    metadata must contain JSON-compatible policy identity and parameters.
    """
    def choose(self, state: dict, rng: random.Random) -> tuple:
        ...

    def metadata(self) -> dict:
        ...


class FixedCycleAI:
    """Original baseline, including RNG draws on non-attacking rounds."""
    def __init__(self):
        self.cycle = ('strike', 'sweep', 'charge', 'heavy', 'rest', 'strike', 'sweep')

    def choose(self, state, rng):
        kind = self.cycle[(state['round'] - 1) % len(self.cycle)]
        if state.get('boss_recovering', False):
            kind = 'rest'
        alive = [i for i, hero in enumerate(state['heroes']) if hero['hp'] > 0]
        return kind, rng.choice(alive) if alive else 0

    def metadata(self):
        return dict(name='fixed_cycle_v5_charge', version=2,
                    parameters=dict(cycle=list(self.cycle), target_selection='uniform_alive', rest_after_heavy=True))
