"""戦闘ルールと再現性の回帰テスト。python -m unittest test_RPG_1013"""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import copy
import unittest

from RPG_1013 import Action, Battle, DEFAULT_CONFIG


class FixedAI:
    def choose(self, battle, actor):
        if actor.id == "support":
            return Action("speed_buff", "mage")
        return Action("attack", "warrior") if actor.id == "boss" else Action("defend")


class BattleTests(unittest.TestCase):
    def make_battle(self):
        return Battle(copy.deepcopy(DEFAULT_CONFIG), 123)

    def test_reproduction_and_clone(self):
        battle = self.make_battle()
        battle.step()
        cloned = battle.clone()
        self.assertEqual(battle.run(), cloned.run())
        self.assertEqual(self.make_battle().run(), self.make_battle().run())

    def test_speed_reorders_unacted_characters(self):
        battle = Battle(DEFAULT_CONFIG, 123, FixedAI(), FixedAI())
        battle.step()
        self.assertEqual([e["actor"] for e in battle.events],
                         ["support", "mage", "priest", "warrior", "boss"])

    def test_buff_expires_at_end_of_third_turn(self):
        battle = self.make_battle()
        battle.turn = 2
        battle.execute(battle.actors["support"], Action("ward", "warrior"))
        self.assertEqual(battle.actors["warrior"].buffs["ward"], 4)
        battle.step()
        self.assertIn("ward", battle.actors["warrior"].buffs)
        battle.actors["support"].mp = 0
        battle.step()
        self.assertNotIn("ward", battle.actors["warrior"].buffs)

    def test_defense_only_after_execution_and_revive(self):
        battle = self.make_battle()
        battle.config["boss_hit"] = 1
        target = battle.actors["warrior"]
        boss = battle.actors["boss"]
        first = battle.execute(boss, Action("attack", "warrior"))["results"][0]["damage"]
        battle.execute(target, Action("defend"))
        second = battle.execute(boss, Action("attack", "warrior"))["results"][0]["damage"]
        self.assertLess(second, first)
        target.hp = 0
        priest = battle.actors["priest"]
        before = priest.mp
        battle.execute(priest, Action("revive", "warrior"))
        self.assertEqual(target.hp, 75)
        self.assertEqual(priest.mp, before - battle.config["revive_cost"])

    def test_charge_forces_next_action_and_hits(self):
        battle = self.make_battle()
        boss = battle.actors["boss"]
        battle.execute(boss, Action("charge"))
        self.assertEqual(battle.legal_actions(boss), [Action("big")])
        result = battle.execute(boss, Action("big"))
        self.assertEqual(len(result["results"]), 4)
        self.assertTrue(all(r["hit"] for r in result["results"]))
        self.assertFalse(battle.charged)


if __name__ == "__main__":
    unittest.main()
