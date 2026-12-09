import unittest
from battle import Battle, Intent


class BattleTests(unittest.TestCase):
    def complete(self, battle):
        for i, hero in enumerate(battle.heroes):
            if hero.hp and i not in battle.plans:
                self.assertIsNone(battle.plan(i, 'attack'))

    def test_intent_is_committed(self):
        b = Battle()
        intent = b.intent
        b.plan(0, 'guard')
        b.plan(1, 'cover', 0)
        self.assertEqual(b.intent, intent)

    def test_cover_and_guard_reduce_damage(self):
        b = Battle()
        b.intent = Intent('heavy', 2, 48)
        b.plan(0, 'attack')
        b.plan(1, 'cover', 2)
        b.plan(2, 'attack')
        b.resolve()
        self.assertEqual(b.heroes[1].hp, 86)
        self.assertEqual(b.heroes[2].hp, 72)

    def test_shared_items_are_reserved_and_released(self):
        b = Battle()
        b.potions = 1
        self.assertIsNone(b.plan(0, 'potion', 0))
        self.assertIsNotNone(b.plan(1, 'potion', 1))
        b.plan(0, 'guard')
        self.assertIsNone(b.plan(1, 'potion', 1))

    def test_revived_hero_acts_next_round(self):
        b = Battle()
        b.heroes[0].hp = 0
        b.intent = Intent('rest', 1, 0)
        b.plan(1, 'revive', 0)
        b.plan(2, 'attack')
        b.resolve()
        self.assertEqual(b.heroes[0].hp, 45)
        self.assertEqual(b.boss_hp, 394)
        self.assertEqual(b.revivals, 0)

    def test_victory_cancels_boss_attack(self):
        b = Battle()
        b.boss_hp = 1
        self.complete(b)
        b.resolve()
        self.assertEqual(b.outcome, 'victory')
        self.assertEqual(b.heroes[0].hp, 90)

    def test_seeded_battles_are_reproducible_and_end(self):
        battles = [Battle(), Battle()]
        for b in battles:
            while not b.outcome:
                self.complete(b)
                b.resolve()
        self.assertEqual(battles[0].history, battles[1].history)
        self.assertLessEqual(len(battles[0].history), 40)
        self.assertIsNotNone(battles[0].outcome)


if __name__ == '__main__':
    unittest.main()
