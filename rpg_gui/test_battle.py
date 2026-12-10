import unittest
from battle import Battle, Intent, BOSS_HP, BOSS_DAMAGE
from battle_config import GUARD_DIVISOR


class BattleTests(unittest.TestCase):
    def complete(self, battle):
        for i, hero in enumerate(battle.heroes):
            if hero.hp and i not in battle.plans:
                self.assertIsNone(battle.plan(i, 'attack'))

    def test_fixed_cycle_preserves_original_rng_and_actions(self):
        import random
        b = Battle(seed=42)
        rng = random.Random(42)
        cycle = ['strike', 'sweep', 'charge', 'heavy', 'rest', 'strike', 'sweep']
        for round_number in range(1, 22):
            b.round = round_number
            kind = cycle[(round_number - 1) % 7]
            b.boss_charging = kind == 'heavy'
            intent = b.intent if round_number == 1 else b.choose_intent()
            self.assertEqual(intent, Intent(kind, rng.choice([0, 1, 2]), BOSS_DAMAGE[kind]))

    def test_policy_injection_is_detached_and_damage_stays_in_rules(self):
        class RestAI:
            def metadata(self):
                return dict(name='test_rest', version=1, parameters={})

            def choose(self, state, rng):
                state['heroes'][0]['hp'] = 0
                state['items']['ether'] = 99
                return 'rest', 0

        b = Battle(dragon_ai=RestAI())
        self.assertEqual(b.intent, Intent('rest', 0, 0))
        self.assertEqual(b.heroes[0].hp, 90)
        self.assertEqual(b.items['ether'], 1)
        self.assertEqual(b.experiment['ai']['name'], 'test_rest')
        self.complete(b)
        b.resolve()
        self.assertEqual(b.initial_snapshot['boss_hp'], BOSS_HP)
        self.assertEqual(b.initial_snapshot['round'], 1)
        self.assertEqual(b.initial_snapshot['intent']['kind'], 'rest')
        self.assertEqual(b.experiment['settings']['boss_damage'], BOSS_DAMAGE)

    def test_intent_is_committed(self):
        b = Battle()
        intent = b.intent
        b.plan(0, 'taunt')
        b.plan(1, 'magic')
        self.assertEqual(b.intent, intent)

    def test_guard_quarters_breath_and_can_prevent_a_knockout(self):
        b = Battle()
        b.heroes[2].hp = 20
        b.intent = Intent('heavy', 2, 56)
        for actor in range(3):
            b.plan(actor, 'guard')
        b.resolve()
        self.assertEqual(b.heroes[2].hp, 6)
        self.assertTrue(b.boss_recovering)
        self.assertEqual(b.intent.kind, 'rest')
        hp = [h.hp for h in b.heroes]
        for actor in range(3):
            b.plan(actor, 'guard')
        b.resolve()
        self.assertEqual([h.hp for h in b.heroes], hp)
        self.assertFalse(b.boss_recovering)

    def test_taunt_redirects_only_this_rounds_single_target_attack(self):
        b = Battle()
        b.intent = Intent('heavy', 2, 48)
        b.plan(0, 'taunt')
        b.plan(1, 'attack')
        b.plan(2, 'attack')
        b.resolve()
        self.assertEqual(b.heroes[0].hp, 42)
        self.assertEqual(b.heroes[2].hp, 72)
        b.intent = Intent('strike', 2, 22)
        self.complete(b)
        b.resolve()
        self.assertEqual(b.heroes[2].hp, 50)

    def test_taunt_does_not_redirect_sweep(self):
        b = Battle()
        b.intent = Intent('sweep', 2, 14)
        b.plan(0, 'taunt')
        b.plan(1, 'guard')
        b.plan(2, 'attack')
        b.resolve()
        self.assertEqual([h.hp for h in b.heroes], [76, 107, 58])

    def test_magic_costs_mp_at_execution_and_is_rejected_without_mp(self):
        b = Battle()
        self.assertEqual([h.name for h in b.heroes], ['戦士', '魔法使い', '僧侶'])
        self.assertIsNone(b.plan(1, 'magic'))
        self.assertEqual(b.heroes[1].mp, 30)
        self.complete(b)
        b.resolve()
        self.assertEqual(b.heroes[1].mp, 26)
        event = next(e for e in b.events if e['kind'] == 'magic')
        self.assertEqual(event['impacts'][0]['amount'], 24)
        b.heroes[1].mp = 3
        self.assertIsNotNone(b.plan(1, 'magic'))
        self.assertIsNotNone(b.plan(0, 'magic'))
        self.assertIsNotNone(b.plan(0, 'power'))

    def test_shared_items_are_reserved_and_released_on_plan_change(self):
        b = Battle()
        b.items['ether'] = 1
        b.heroes[1].mp = 1
        self.assertIsNone(b.plan(0, 'ether', 1))
        self.assertIsNotNone(b.plan(2, 'ether', 1))
        b.plan(0, 'guard')
        self.assertIsNone(b.plan(2, 'ether', 1))
        self.assertIsNotNone(b.plan(0, 'potion', 0))

    def test_revive_consumes_item_and_revived_hero_waits_until_next_round(self):
        b = Battle()
        b.heroes[0].hp = 0
        b.intent = Intent('rest', 1, 0)
        self.assertIsNone(b.plan(1, 'revive', 0))
        b.plan(2, 'attack')
        b.resolve()
        self.assertEqual(b.heroes[0].hp, 45)
        self.assertEqual(b.items['revive'], 0)
        self.assertEqual(b.boss_hp, BOSS_HP-6)
        self.assertEqual(b.events[0]['state']['items']['revive'], 0)
        self.assertEqual(b.history[0]['before']['items']['revive'], 1)

    def test_ether_caps_mp_and_does_not_revive(self):
        b = Battle()
        b.heroes[1].mp = 25
        b.intent = Intent('rest', 1, 0)
        b.plan(0, 'ether', 1)
        self.complete(b)
        b.resolve()
        self.assertEqual(b.heroes[1].mp, 30)
        self.assertEqual(b.items['ether'], 0)
        self.assertEqual(b.events[0]['impacts'][0]['amount'], 5)
        b.heroes[2].hp = 0
        self.assertIsNotNone(b.plan(0, 'ether', 2))
        self.assertIsNotNone(b.plan(0, 'ether', 0))
        self.assertIsNotNone(b.plan(0, 'revive', 1))

    def test_duplicate_revive_does_not_waste_second_item(self):
        b = Battle()
        b.items['revive'] = 2
        b.heroes[1].hp = 0
        b.intent = Intent('rest', 0, 0)
        b.plan(0, 'revive', 1)
        b.plan(2, 'revive', 1)
        b.resolve()
        self.assertEqual(b.items['revive'], 1)
        self.assertEqual(b.heroes[1].hp, 55)

    def test_ether_empty_inventory_is_rejected(self):
        b = Battle()
        b.heroes[1].mp = 0
        b.items['ether'] = 0
        self.assertIsNotNone(b.plan(0, 'ether', 1))

    def test_healing_magic_remains_and_cannot_revive(self):
        b = Battle()
        b.heroes[0].hp = 20
        b.intent = Intent('rest', 1, 0)
        b.plan(2, 'heal', 0)
        self.complete(b)
        b.resolve()
        self.assertEqual(b.heroes[0].hp, 52)
        self.assertEqual(b.heroes[2].mp, 26)
        b.heroes[0].hp = 0
        self.assertIsNotNone(b.plan(2, 'heal', 0))

    def test_events_keep_intermediate_states_and_attack_metadata(self):
        b = Battle()
        self.complete(b)
        messages = b.resolve()
        self.assertEqual(b.events[0]['actor'], 0)
        self.assertEqual(b.events[0]['state']['boss_hp'], BOSS_HP-12)
        self.assertEqual(b.events[1]['state']['boss_hp'], BOSS_HP-21)
        self.assertEqual(b.events[-1]['actor'], 'boss')
        self.assertEqual(b.events[-1]['kind'], 'enemy_attack')
        self.assertEqual(messages, [e['text'] for e in b.events])
        self.assertEqual(b.events[0]['state']['heroes'][2]['hp'], 72)
        self.assertEqual(b.events[-1]['state']['heroes'][2]['hp'], 72-BOSS_DAMAGE['strike'])
        self.assertEqual(b.history[0]['events'], b.events)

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

    def test_charge_is_a_non_damaging_round_before_heavy_attack(self):
        b = Battle()
        b.round = 3
        b.intent = b.choose_intent()
        self.assertEqual(b.intent.kind, 'charge')
        self.assertFalse(b.boss_charging)
        self.complete(b)
        hp = [h.hp for h in b.heroes]
        b.resolve()
        self.assertEqual([h.hp for h in b.heroes], hp)
        self.assertTrue(b.boss_charging)
        self.assertEqual(b.intent.kind, 'heavy')
        self.assertEqual(b.events[-1]['kind'], 'charge')
        self.assertTrue(b.events[-1]['state']['boss_charging'])
        target = b.intent.target
        for i in range(3):
            b.plan(i, 'guard')
        self.assertTrue(b.boss_charging)
        b.resolve()
        self.assertEqual(b.heroes[target].hp, hp[target]-BOSS_DAMAGE['heavy']//GUARD_DIVISOR)
        self.assertFalse(b.boss_charging)
        self.assertEqual(b.events[-1]['action'], 'heavy')
        self.assertFalse(b.events[-1]['state']['boss_charging'])


if __name__ == '__main__':
    unittest.main()
