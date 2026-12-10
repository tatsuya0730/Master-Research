"""Frozen environments, reusable models and isolated participant conditions."""
from copy import deepcopy
import json
from pathlib import Path
import queue
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from battle_config import resolve_settings
from experiment_registry import (freeze_environment, load_environment, register_condition,
                                 load_condition, condition_factory)
from launcher_settings import load_preferences, default_preferences, validate_preferences
from q_learning import QTable
from train_rl import training_settings, train_boss
from auto_battle import ExperimentCancelled
from experiment_launcher import ExperimentLauncher
from experiment_jobs import learning_worker


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.settings = resolve_settings(dict(max_rounds=3))
        self.path, self.env = freeze_environment(self.base / 'env', 'test', 1, self.settings)

    def tearDown(self):
        self.temp.cleanup()

    def test_freeze_is_idempotent_and_requires_new_version_for_changes(self):
        path, record = freeze_environment(self.base / 'env', 'test', 1, self.settings)
        self.assertEqual(path, self.path)
        changed = deepcopy(self.settings)
        changed['boss_hp'] += 1
        with self.assertRaises(ValueError):
            freeze_environment(self.base / 'env', 'test', 1, changed)
        path, record = freeze_environment(self.base / 'env', 'test', 2, changed)
        self.assertNotEqual(record['environment_id'], self.env['environment_id'])
        self.assertEqual(load_environment(self.path), self.env)

    def test_tampered_environment_is_rejected(self):
        changed = deepcopy(self.env)
        changed['settings']['boss_hp'] += 1
        self.path.write_text(json.dumps(changed), encoding='utf-8')
        with self.assertRaises(ValueError):
            load_environment(self.path)

    def test_condition_copies_model_and_preserves_seed_and_environment(self):
        model_path = self.base / 'boss.json'
        model = QTable('boss', self.settings)
        model.save(model_path)
        path, condition = register_condition(self.base / 'conditions', 'A', self.path, model_path, seed=17)
        model.values['changed'] = {'rest': 123.}
        model.save(model_path)
        restored, settings, factory = condition_factory(path)
        self.assertEqual(restored['model_id'], condition['model_id'])
        self.assertEqual(factory().model.values, {})
        self.assertEqual(settings, self.settings)
        self.assertEqual(restored['seed'], 17)
        self.assertEqual(restored['environment'], self.env)

    def test_condition_rejects_model_for_different_environment(self):
        model_path = self.base / 'boss.json'
        QTable('boss', resolve_settings(dict(boss_hp=999))).save(model_path)
        with self.assertRaises(ValueError):
            register_condition(self.base / 'conditions', 'A', self.path, model_path)

    def test_legacy_preferences_migrate_and_keep_draft(self):
        old = dict(schema_version=1, mode='auto', battle=dict(boss_hp=777))
        migrated = validate_preferences(old)
        self.assertEqual(migrated['schema_version'], 2)
        self.assertEqual(migrated['mode'], 'balance')
        self.assertEqual(migrated['battle']['boss_hp'], 777)
        self.assertEqual(migrated['environment_paths'], [])
        self.assertEqual(migrated['battle']['guard_divisor'], 4)

    def test_old_environment_remains_archived_but_cannot_start_under_new_rules(self):
        from experiment_registry import environment_identity
        legacy = deepcopy(self.env)
        legacy['rules_version'] = 'battle_v1_three_heroes_fixed_order'
        legacy['settings']['guard_divisor'] = 2
        legacy['environment_id'] = environment_identity(legacy['settings'], rules_version=legacy['rules_version'])
        self.path.write_text(json.dumps(legacy), encoding='utf-8')
        with self.assertRaises(ValueError):
            load_environment(self.path)
        new_path, new_env = freeze_environment(self.base / 'env', 'test', 2, self.settings)
        self.assertNotEqual(new_path, self.path)
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')), legacy)

    def test_learning_worker_reuses_frozen_player_and_has_total_episode_budget(self):
        prefs = default_preferences()
        prefs['policies'] = ['rule', 'q_learning']
        prefs['training'] = training_settings(dict(boss_episodes=4, checkpoint_every=2,
                                                  validation_battles=1, eval_battles=1))
        player = QTable('player', self.settings)
        player_path = self.base / 'player.json'
        player.save(player_path)
        identity, before = player.model_id, deepcopy(player.values)
        events = queue.Queue()
        folder = self.base / 'training'
        learning_worker(prefs, self.env, 'boss', player, folder, events, threading.Event())
        items = []
        while not events.empty():
            items.append(events.get())
        self.assertEqual(items[-1][0], 'trained')
        self.assertEqual([e[1] for e in items if e[0] == 'progress'], list(range(1, 9)))
        report = items[-1][1]
        self.assertEqual(report['episodes_attempted'], 4)
        self.assertEqual(sum(report['opponent_episode_counts'].values()), 4)
        self.assertEqual(report['frozen_player_model_id'], identity)
        self.assertEqual(player.values, before)
        self.assertEqual(report['training_config']['opponent_policies'], ['rule', 'q_learning'])
        self.assertEqual(QTable.load(folder / 'boss_q.json').training['environment_id'], self.env['environment_id'])

    def test_training_can_cancel_without_completed_result(self):
        event = threading.Event()
        event.set()
        events = queue.Queue()
        learning_worker(default_preferences(), self.env, 'player', None, self.base / 'cancelled', events, event)
        self.assertEqual(events.get()[0], 'cancelled')
        self.assertFalse((self.base / 'cancelled' / 'training_report.json').exists())


class WorkflowUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.confirm_patch = patch('workflow_screens.messagebox.askyesno', return_value=True)
        self.confirm_patch.start()
        self.addCleanup(self.confirm_patch.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = ExperimentLauncher(self.root, self.base / 'prefs.json',
            overrides=dict(output_dir=str(self.base / 'results')))
        self.root.update_idletasks()

    def tearDown(self):
        if self.app.worker is not None:
            self.app.cancel.set()
            self.app.worker.join(timeout=5)
        if self.app.participant_window is not None:
            self.app.participant_app.on_exit = None
            self.app.participant_app.close()
        if self.app.poll_id is not None:
            self.root.after_cancel(self.app.poll_id)
        self.root.update_idletasks()
        self.root.destroy()
        self.temp.cleanup()

    def test_learning_uses_frozen_settings_not_current_draft(self):
        self.app.confirm_environment()
        self.assertEqual(self.app.preferences['mode'], 'learning')
        self.app.preferences['battle']['boss_hp'] = 999
        settings, factory, player = self.app.prepare()
        self.assertEqual(settings['boss_hp'], 460)
        self.app.show_settings()
        self.assertNotIn('boss_hp', self.app.vars)
        self.assertIn('train_boss_episodes', self.app.vars)
        self.assertNotIn('battles', self.app.vars)

    def test_learning_cannot_start_without_frozen_environment(self):
        self.app.switch_mode('learning')
        with patch('experiment_launcher.messagebox.showerror'), patch('workflow_screens.messagebox.showerror'):
            self.app.start()
            self.app.start_training('boss')
        self.assertIsNone(self.app.worker)

    def test_boss_training_runs_evaluation_without_a_separate_button(self):
        self.app.confirm_environment()
        self.app.preferences['policies'] = ['rule']
        self.app.preferences['battles'] = 37
        self.app.preferences['training'].update(eval_battles=1, boss_episodes=2,
                                                validation_battles=1, checkpoint_every=1)
        self.app.start()
        deadline = time.monotonic() + 8
        while self.app.worker is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertIsNone(self.app.worker)
        self.assertEqual(self.app.total, 4)
        self.assertEqual(self.app.last_report['evaluation']['learned_boss']['results']['rule']['battles'], 1)
        self.assertEqual(self.app.preferences['training']['boss_episodes'], 2)

    def test_participant_requires_registered_condition(self):
        self.app.switch_mode('participant')
        with patch('workflow_screens.messagebox.showerror'):
            self.app.start()
        self.assertIsNone(self.app.participant_window)

    def test_participant_uses_environment_selection_without_registration(self):
        self.app.preferences['seed'] = 19
        self.app.confirm_environment()
        self.app.switch_mode('participant')
        self.assertEqual(self.app.preferences['mode'], 'participant')
        self.app.preferences['battle']['boss_hp'] = 999
        self.app.preferences['learned_boss'] = False
        self.app.start()
        battle = self.app.participant_app.battle
        self.assertEqual(battle.boss_hp, 460)
        self.assertEqual(battle.seed, 19)
        metadata = self.app.participant_app.experiment_metadata
        self.assertEqual(metadata['condition']['seed'], 19)
        self.app.participant_app.close()
        self.root.withdraw()

    def test_declining_confirmation_starts_nothing(self):
        with patch('workflow_screens.messagebox.askyesno', return_value=False):
            self.app.start()
            self.assertIsNone(self.app.worker)
            self.app.confirm_environment()
            self.app.start_training('boss')
            self.assertIsNone(self.app.worker)
            self.app.switch_mode('participant')
            self.app.start()
            self.assertIsNone(self.app.participant_window)

    def test_q_learning_controls_are_hidden_when_not_selected(self):
        self.app.confirm_environment()
        self.app.show_settings()
        self.assertNotIn('train_player_episodes', self.app.vars)
        self.assertNotIn('player_model', self.app.vars)

    def test_recording_off_disables_all_log_writes(self):
        self.app.confirm_environment()
        self.app.switch_mode('participant')
        self.app.preferences['record_battles'] = False
        self.app.start()
        app = self.app.participant_app
        path = self.base / 'must-not-exist.json'
        with patch.object(app, 'write_log', wraps=app.write_log) as write:
            app.autosave()
            app.export()
            write.assert_not_called()
        app.write_log(path)
        self.assertFalse(path.exists())

    def test_training_through_ui_saves_and_adopts_model(self):
        self.app.preferences['battle']['max_rounds'] = 2
        self.app.confirm_environment()
        self.app.preferences['policies'] = ['q_learning']
        self.app.switch_mode('balance')
        self.app.preferences['training'].update(player_episodes=2, checkpoint_every=1, validation_battles=1, eval_battles=1)
        self.app.start_training('player')
        deadline = time.monotonic() + 8
        while self.app.worker is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertIsNone(self.app.worker)
        self.assertEqual(self.app.last_report['job'], 'player')
        model = QTable.load(self.app.preferences['player_model'], 'player', self.app.selected_environment()['settings'])
        self.assertEqual(model.training['environment_id'], self.app.selected_environment()['environment_id'])

    def test_existing_player_is_found_and_reused_without_retraining(self):
        self.app.preferences['policies'] = ['q_learning']
        self.app.confirm_environment()
        self.assertEqual(self.app.preferences['mode'], 'balance')
        environment = self.app.selected_environment()
        model_path = self.base / 'results' / 'prior_run' / 'player_q.json'
        model = QTable('player', environment['settings'])
        model.training['episodes'] = 4000
        model.save(model_path)
        before = model_path.read_bytes()
        environment, found, status = self.app.preparation_status()
        self.assertEqual(found.model_id, model.model_id)
        self.assertIn('4,000', status)
        self.app.start_training('player')
        self.assertIsNone(self.app.worker)
        self.assertEqual(self.app.preferences['player_model'], str(model_path.resolve()))
        self.assertEqual(model_path.read_bytes(), before)

    def test_friendly_environment_label_contains_date_and_settings(self):
        self.app.confirm_environment()
        environment = self.app.selected_environment()
        label = self.app.environment_label(environment)
        self.assertIn('HP460', label)
        self.assertIn('MP薬1', label)
        self.assertIn('/', label)

    def test_participant_only_blocks_other_modes_and_does_not_write_preferences(self):
        self.app.confirm_environment()
        path, _ = register_condition(self.base / 'conditions', 'A', self.app.preferences['selected_environment'], seed=19)
        self.app.preferences['selected_condition'] = str(path)
        self.app.switch_mode('participant')
        path = self.app.preferences['selected_condition']
        root = tk.Toplevel(self.root)
        private_prefs = self.base / 'participant-prefs.json'
        participant = ExperimentLauncher(root, private_prefs, participant_only=True, condition_path=path)
        participant.switch_mode('balance')
        participant.show_settings()
        participant.confirm_environment()
        self.assertEqual(participant.preferences['mode'], 'participant')
        self.assertEqual(participant.page, 'title')
        self.assertFalse(private_prefs.exists())
        root.destroy()


if __name__ == '__main__':
    unittest.main()
