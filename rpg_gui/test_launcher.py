"""Launcher persistence, read-only participant mode and real worker progress."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from auto_battle import evaluate, ExperimentCancelled
from launcher_settings import (default_preferences, save_preferences, load_preferences,
                               effective_battle_settings, validate_preferences)
from experiment_launcher import ExperimentLauncher, Toggle


class PreferencesTests(unittest.TestCase):
    def test_roundtrip_preserves_counts_mode_and_disabled_item_count(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preferences.json'
            prefs = default_preferences()
            prefs.update(mode='balance', ether_enabled=False, battles=7)
            prefs['battle']['initial_items']['ether'] = 5
            save_preferences(prefs, path)
            restored = load_preferences(path)
            self.assertEqual(restored, prefs)
            self.assertEqual(effective_battle_settings(restored)['initial_items']['ether'], 0)
            restored['ether_enabled'] = True
            self.assertEqual(effective_battle_settings(restored)['initial_items']['ether'], 5)
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

    def test_unsupported_features_cannot_be_enabled_in_saved_config(self):
        for key in ('speed_enabled', 'bard_enabled'):
            prefs = default_preferences()
            prefs[key] = True
            with self.assertRaises(ValueError):
                validate_preferences(prefs)

    def test_invalid_save_does_not_replace_valid_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preferences.json'
            prefs = default_preferences()
            save_preferences(prefs, path)
            prefs['policies'] = []
            with self.assertRaises(ValueError):
                save_preferences(prefs, path)
            self.assertEqual(load_preferences(path), default_preferences())

    def test_progress_reports_completed_battles_and_cancellation(self):
        events = []
        cancel = threading.Event()
        def progress(done, total, policy):
            events.append((done, total, policy))
            cancel.set()
        with self.assertRaises(ExperimentCancelled):
            evaluate(count=4, policies=('rule',), on_progress=progress, cancel_event=cancel)
        self.assertEqual(events, [(1, 4, 'rule')])
        events.clear()
        evaluate(count=2, policies=('random', 'rule'), on_progress=lambda *e: events.append(e))
        self.assertEqual([e[0] for e in events], [1, 2, 3, 4])
        self.assertTrue(all(e[1] == 4 for e in events))


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.confirm_patch = patch('workflow_screens.messagebox.askyesno', return_value=True)
        self.confirm_patch.start()
        self.addCleanup(self.confirm_patch.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.path = Path(self.temp.name) / 'prefs.json'
        self.app = ExperimentLauncher(self.root, self.path,
            overrides=dict(output_dir=str(Path(self.temp.name) / 'results')))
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

    def test_participant_cannot_open_settings_even_programmatically(self):
        self.app.switch_mode('participant')
        self.app.show_settings()
        self.assertEqual(self.app.page, 'title')

    def test_switches_numbers_and_paths_are_persisted(self):
        self.app.switch_mode('balance')
        self.app.show_settings()
        self.app.vars['ether_count'].set('4')
        self.app.vars['revive_count'].set('2')
        self.app.vars['ether_enabled'].set(False)
        self.app.vars['battles'].set('12')
        self.assertTrue(self.app.autosave_form())
        restored = load_preferences(self.path)
        self.assertEqual(restored['battle']['initial_items'], dict(ether=4, revive=2))
        self.assertFalse(restored['ether_enabled'])
        self.assertEqual(restored['battles'], 12)
        self.app.finish_settings()
        self.app.switch_mode('participant')
        self.assertEqual(effective_battle_settings(self.app.preferences)['initial_items']['ether'], 0)

    def test_disabled_switch_and_keyboard_activation(self):
        enabled = tk.BooleanVar(self.root, False)
        disabled = tk.BooleanVar(self.root, False)
        on = Toggle(self.app.frame, enabled)
        off = Toggle(self.app.frame, disabled, enabled=False)
        on.flip()
        off.flip()
        self.assertTrue(enabled.get())
        self.assertFalse(disabled.get())
        on.destroy()
        off.destroy()

    def test_invalid_form_cannot_start_or_overwrite_previous_values(self):
        self.app.switch_mode('balance')
        self.app.show_settings()
        self.app.vars['ether_count'].set('-1')
        with patch('experiment_launcher.messagebox.showerror') as error:
            self.assertFalse(self.app.autosave_form())
            error.assert_called_once()
        self.assertEqual(load_preferences(self.path)['battle']['initial_items']['ether'], 1)

    def test_real_worker_finishes_without_battle_window_and_saves_snapshot(self):
        self.app.switch_mode('balance')
        self.app.preferences['battles'] = 2
        self.app.preferences['policies'] = ['rule']
        self.app.preferences['battle']['initial_items']['ether'] = 3
        self.app.start()
        self.assertEqual(self.app.page, 'progress')
        self.assertIsNone(self.app.participant_window)
        deadline = time.monotonic() + 8
        while self.app.worker is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertIsNone(self.app.worker)
        self.assertEqual(self.app.page, 'result')
        self.assertEqual(self.app.completed, 2)
        self.assertEqual(self.app.last_report['settings']['initial_items']['ether'], 3)
        folder = Path(self.app.last_result_path).parent
        manifest = json.loads((folder / 'experiment.json').read_text(encoding='utf-8'))
        report = json.loads((folder / 'results.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['settings'], report['settings'])
        self.assertFalse((folder / 'battles').exists())

    def test_participant_uses_same_settings_and_returns_to_title(self):
        self.app.preferences['battle']['initial_items']['ether'] = 3
        expected = effective_battle_settings(self.app.preferences)
        self.app.confirm_environment()
        self.app.switch_mode('participant')
        self.app.start()
        self.assertIsNotNone(self.app.participant_window)
        self.assertEqual(self.app.participant_app.battle.settings, expected)
        self.assertEqual(self.app.participant_app.experiment_metadata['mode'], 'participant')
        self.app.participant_app.close()
        self.assertIsNone(self.app.participant_window)
        self.assertEqual(self.app.page, 'title')
        self.root.withdraw()

    def test_missing_q_model_blocks_start_before_worker(self):
        self.app.switch_mode('balance')
        self.app.preferences['policies'] = ['q_learning']
        with patch('experiment_launcher.messagebox.showerror') as error:
            self.app.start()
            error.assert_called_once()
        self.assertIsNone(self.app.worker)

    def test_burst_of_progress_updates_does_not_starve_tk_loop(self):
        self.app.switch_mode('balance')
        self.app.preferences['battles'] = 10000
        settings, factory, player = self.app.prepare()
        with patch('experiment_launcher.threading.Thread'):
            self.app.start_auto(settings, factory, player)
        self.root.after_cancel(self.app.poll_id)
        for done in range(1, 5001):
            self.app.events.put(('progress', done, 20000, 'random'))
        self.app.poll_worker()
        self.assertEqual(self.app.completed, 512)
        self.assertEqual(self.app.events.qsize(), 4488)
        self.assertEqual(self.app.progress_value.get(), 512)
        self.assertIsNotNone(self.app.poll_id)


if __name__ == '__main__':
    unittest.main()
