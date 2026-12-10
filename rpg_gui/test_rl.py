"""Learning transitions, observation boundaries, model freezing and reward tests."""
from copy import deepcopy
import json
from pathlib import Path
import random
import tempfile
import unittest

from auto_battle import evaluate, run_battle
from battle import Battle
from battle_config import resolve_settings
from closeness import boss_reward, hp_point
from player_ai import QLearningPlayer, RandomPlayer, RulePlayer
from q_learning import QTable, state_key
from rl_dragon import QLearningDragon, boss_actions, checkpoint_factory
from train_rl import pipeline, training_settings


class RLTests(unittest.TestCase):
    def test_q_update_uses_legal_bootstrap_and_terminal_zero(self):
        model = QTable('player', resolve_settings(), alpha=.5, gamma=.9)
        model.values['next'] = {'legal': 2., 'illegal': 999.}
        model.update('state', 'action', 1., 'next', ['legal'])
        self.assertAlmostEqual(model.values['state']['action'], 1.4)
        model.update('terminal', 'action', 1., 'next', [])
        self.assertAlmostEqual(model.values['terminal']['action'], .5)

    def test_rewards_match_agreed_normalized_hp_gap(self):
        b = Battle()
        state = b.snapshot()
        state['boss_hp'] = 230
        state['heroes'][0]['hp'] = 45
        state['heroes'][1]['hp'] = 55
        state['heroes'][2]['hp'] = 36
        self.assertEqual(hp_point(state, b.settings)['gap'], 0)
        self.assertAlmostEqual(boss_reward(state, b.settings)['total'], -.002)
        state['boss_hp'] = 0
        state['outcome'] = 'victory'
        reward = boss_reward(state, b.settings)
        self.assertAlmostEqual(reward['trajectory'], -.5 / 40)
        self.assertAlmostEqual(reward['terminal'], -1.)
        state['outcome'] = 'timeout'
        self.assertEqual(boss_reward(state, b.settings)['timeout'], -2.)

    def test_random_player_is_seeded_and_legal_with_dead_heroes(self):
        a, b = Battle(), Battle()
        for battle in (a, b):
            battle.heroes[0].hp = 0
            battle.heroes[1].mp = 0
            RandomPlayer(12).plan_round(battle)
            self.assertNotIn(0, battle.plans)
            for actor, (action, target) in battle.plans.items():
                self.assertIsNone(battle.validate(actor, action, target))
        self.assertEqual(a.plans, b.plans)

    def test_rule_selects_max_damage_and_heals_low_hp(self):
        b = Battle(settings=dict(magic_damage=1))
        RulePlayer().plan_round(b)
        self.assertEqual(b.plans[1], ('attack', None))
        b = Battle()
        b.heroes[0].hp = 20
        RulePlayer().plan_round(b)
        self.assertEqual(b.plans[1], ('magic', None))
        self.assertEqual(b.plans[2], ('heal', 0))

    def test_player_does_not_observe_hidden_intent(self):
        a, b = Battle(), Battle()
        from battle import Intent
        b.intent = Intent('heavy', 0, 56)
        for cls in (RandomPlayer, RulePlayer):
            a.plans.clear()
            b.plans.clear()
            cls().plan_round(a)
            cls().plan_round(b)
            self.assertEqual(a.plans, b.plans)
        model = QTable('player', a.settings)
        a.plans.clear()
        b.plans.clear()
        QLearningPlayer(model, 10).plan_round(a)
        QLearningPlayer(model, 10).plan_round(b)
        self.assertEqual(a.plans, b.plans)
        self.assertEqual(state_key(a.snapshot(), a.settings), state_key(b.snapshot(), b.settings))

    def test_heavy_requires_charge_and_only_targets_alive(self):
        b = Battle()
        state = b.snapshot()
        state['heroes'][0]['hp'] = 0
        self.assertNotIn('strike:0', boss_actions(state))
        self.assertFalse(any(a.startswith('heavy') for a in boss_actions(state)))
        state['boss_charging'] = True
        self.assertEqual(boss_actions(state), ['heavy:1', 'heavy:2'])
        state['boss_charging'] = False
        state['boss_recovering'] = True
        self.assertEqual(boss_actions(state), ['rest'])

    def test_breath_seeking_policy_cannot_repeat_charge_breath_without_rest(self):
        class BreathSeekingDragon(QLearningDragon):
            def choose(self, state, rng):
                key = state_key(state, self.model.settings)
                self.model.values[key] = {action: 10. if action == 'charge' or action.startswith('heavy:') else 0.
                                          for action in boss_actions(state)}
                return super().choose(state, rng)
        b = Battle(dragon_ai=BreathSeekingDragon(QTable('boss', resolve_settings())))
        actions = []
        for _ in range(9):
            actions.append(b.intent.kind)
            for actor, hero in enumerate(b.heroes):
                if hero.hp:
                    b.plan(actor, 'guard')
            b.resolve()
        self.assertEqual(actions, ['charge', 'heavy', 'rest'] * 3)

    def test_recovery_is_an_observed_state_distinct_from_ready(self):
        b = Battle()
        state = b.snapshot()
        ready_key = state_key(state, b.settings)
        state['boss_recovering'] = True
        self.assertNotEqual(state_key(state, b.settings), ready_key)

    def test_player_learns_and_frozen_evaluation_does_not_mutate_models(self):
        settings = resolve_settings(dict(max_rounds=3))
        player = QTable('player', settings)
        boss = QTable('boss', settings)
        battle = Battle(settings=settings)
        agent = QLearningPlayer(player, epsilon=1)
        before = battle.snapshot()
        agent.plan_round(battle)
        battle.resolve()
        agent.learn(battle, before)
        self.assertTrue(player.values)
        player_before, boss_before = deepcopy(player.values), deepcopy(boss.values)
        run_battle(settings, 42, 'q_learning', lambda: QLearningDragon(boss), player)
        self.assertEqual(player.values, player_before)
        self.assertEqual(boss.values, boss_before)

    def test_checkpoint_reload_validates_role_settings_and_checksum(self):
        settings = resolve_settings()
        model = QTable('boss', settings)
        model.update('state', 'rest', 1.)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'boss.json'
            model.save(path)
            loaded = QTable.load(path, 'boss', settings)
            self.assertEqual(model.values, loaded.values)
            self.assertEqual(model.model_id, loaded.model_id)
            with self.assertRaises(ValueError):
                QTable.load(path, 'player', settings)
            with self.assertRaises(ValueError):
                checkpoint_factory(path, resolve_settings(dict(boss_hp=999)))
            payload = json.loads(path.read_text(encoding='utf-8'))
            payload['q']['state']['rest'] = 999
            path.write_text(json.dumps(payload), encoding='utf-8')
            with self.assertRaises(ValueError):
                QTable.load(path)

    def test_small_pipeline_trains_saves_and_tests_disjoint_seeds(self):
        config = training_settings(dict(player_episodes=3, boss_episodes=3,
                                       checkpoint_every=2, validation_battles=1, eval_battles=2))
        with tempfile.TemporaryDirectory() as folder:
            report = pipeline(resolve_settings(dict(max_rounds=3)), config, folder,
                              progress=lambda *args, **kwargs: None)
            for name in ('player_q.json', 'boss_q.json', 'report.json'):
                self.assertTrue((Path(folder) / name).exists())
            self.assertEqual(len(report['boss_curve']), 2)
            results = report['evaluation']['learned_boss']['results']
            self.assertEqual(set(results), {'random', 'rule', 'q_learning'})
            self.assertEqual(results['random']['runs'][0]['seed'], 4000046)
            self.assertIn('mean_hp_gap', results['random'])


if __name__ == '__main__':
    unittest.main()
