"""Shared-settings, headless execution and reproducible experiment regressions."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from auto_battle import evaluate, run_battle
from battle import Battle
from battle_config import load_settings, resolve_settings
from dragon_ai import FixedCycleAI
from player_ai import ScriptedPlayer


class AutoBattleTests(unittest.TestCase):
    def test_headless_cli_has_no_tkinter_dependency_and_writes_logs(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'summary.json'
            logs = Path(folder) / 'logs'
            script = ("import sys; sys.modules['tkinter'] = None; "
                      "from auto_battle import main; main()")
            result = subprocess.run([sys.executable, '-c', script, '--battles', '2',
                                     '--policy', 'careful', '--output', str(output),
                                     '--log-dir', str(logs)],
                                    cwd=Path(__file__).parent, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(report['results']['careful']['battles'], 2)
            self.assertEqual(len(list(logs.glob('*.json'))), 2)
            log = json.loads(next(logs.glob('*.json')).read_text(encoding='utf-8'))
            self.assertEqual(log['initial']['round'], 1)
            self.assertIn(log['current']['outcome'], ('victory', 'defeat', 'timeout'))
            self.assertEqual(log['settings'], report['settings'])

    def test_reproducible_results_and_summary_accounting(self):
        a = evaluate(count=3)
        self.assertEqual(a, evaluate(count=3))
        for result in a['results'].values():
            self.assertEqual(result['victories'] + result['defeats'] + result['timeouts'], 3)
            self.assertEqual([r['seed'] for r in result['runs']], [42, 43, 44])

    def test_same_model_with_same_inputs_has_identical_history(self):
        settings = dict(boss_hp=900, heal_amount=50, max_rounds=12,
                        mp_costs=dict(magic=2), boss_damage=dict(strike=35))
        automatic = run_battle(settings, seed=7)
        shared = Battle(seed=7, settings=settings)
        player = ScriptedPlayer(seed=7)
        while not shared.outcome:
            player.plan_round(shared)
            shared.resolve()
        self.assertEqual(automatic.history, shared.history)
        self.assertEqual(automatic.experiment, shared.experiment)
        self.assertEqual(automatic.initial_snapshot['boss_hp'], 900)
        self.assertEqual(automatic.initial_snapshot['intent']['damage'], 35)

    def test_settings_are_isolated_and_change_actual_rules(self):
        source = dict(boss_hp=9999, max_rounds=1, magic_damage=70,
                      mp_costs=dict(magic=7), boss_damage=dict(strike=40))
        b = Battle(settings=source)
        source['boss_damage']['strike'] = 999
        b.plan(0, 'guard')
        b.plan(1, 'magic')
        b.plan(2, 'guard')
        b.resolve()
        self.assertEqual(b.boss_hp, 9999 - 70)
        self.assertEqual(b.heroes[1].mp, 23)
        self.assertEqual(b.heroes[2].hp, 62)
        self.assertEqual(b.outcome, 'timeout')
        self.assertEqual(Battle().boss_hp, 460)

    def test_json_partial_config_and_invalid_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'settings.json'
            path.write_text('{"boss_hp": 700, "boss_damage": {"heavy": 80}}', encoding='utf-8')
            settings = load_settings(path)
        self.assertEqual(settings['boss_damage']['strike'], 28)
        self.assertEqual(settings['boss_damage']['heavy'], 80)
        self.assertEqual(settings['boss_hp'], 700)
        for invalid in (dict(boss_hp=0), dict(guard_divisor=0), dict(max_rounds=-1),
                        dict(unknown=1), dict(boss_damage=dict(unknown=10)),
                        dict(boss_damage=dict(charge=5)), dict(heroes=[]), dict(heal_amount=True)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                resolve_settings(invalid)

    def test_custom_dragon_ai_is_used(self):
        class RestAI(FixedCycleAI):
            def choose(self, state, rng):
                return 'rest', 0

            def metadata(self):
                return dict(name='test_rest', version=1, parameters={})
        b = run_battle(dict(max_rounds=2), dragon_ai_factory=RestAI)
        self.assertEqual(b.experiment['ai']['name'], 'test_rest')
        self.assertEqual([h.hp for h in b.heroes], [90, 110, 72])
        self.assertEqual(b.outcome, 'timeout')


if __name__ == '__main__':
    unittest.main()
