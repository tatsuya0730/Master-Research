"""Timing regressions: movement, messages and visible HP share one impact."""
import tkinter as tk
import unittest
from unittest.mock import patch

from main import App, RED
from battle import BOSS_HP, BOSS_DAMAGE, BOSS_NAME, Intent


class AnimationTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = App(self.root)
        for i in range(3):
            self.app.battle.plan(i, 'attack')

    def test_log_records_actual_policy_settings_and_initial_state(self):
        import json
        import tempfile
        from pathlib import Path
        from dragon_ai import FixedCycleAI

        class RestAI(FixedCycleAI):
            def choose(self, state, rng):
                return 'rest', 0

            def metadata(self):
                return dict(name='test_rest', version=1, parameters={})

        self.app.dragon_ai_factory = RestAI
        with patch.object(self.app, 'autosave'), patch('main.messagebox.askyesno', return_value=True):
            self.app.new_battle()
        first_ai = self.app.battle.dragon_ai
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'battle.json'
            self.app.write_log(path)
            data = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['schema_version'], 7)
        self.assertEqual(data['controller'], 'test_rest')
        self.assertEqual(data['ai']['name'], 'test_rest')
        self.assertEqual(data['settings']['boss_hp'], BOSS_HP)
        self.assertEqual(data['initial']['intent']['kind'], 'rest')
        self.assertEqual(data['seed'], 42)
        with patch.object(self.app, 'autosave'), patch('main.messagebox.askyesno', return_value=True):
            self.app.new_battle()
        self.assertIsNot(first_ai, self.app.battle.dragon_ai)

    def test_gui_uses_shared_custom_settings_on_restart(self):
        from auto_battle import run_battle
        settings = dict(boss_name='実験竜', boss_hp=650, magic_damage=31,
                        mp_costs=dict(magic=8), max_rounds=3)
        root = tk.Tk()
        root.withdraw()
        app = App(root, settings=settings, seed=9)
        try:
            automatic = run_battle(settings, seed=9)
            self.assertEqual(app.battle.initial_snapshot, automatic.initial_snapshot)
            self.assertEqual(app.battle.experiment, automatic.experiment)
            self.assertEqual(app.boss_name, '実験竜')
            self.assertIn('31', app.details['magic'])
            self.assertIn('8', app.details['magic'])
            with patch.object(app, 'autosave'), patch('main.messagebox.askyesno', return_value=True):
                app.new_battle()
            self.assertEqual(app.battle.initial_snapshot, automatic.initial_snapshot)
        finally:
            app.stop_charge_animation()
            root.destroy()

    def cancel_timer(self):
        if self.app.timer:
            self.root.after_cancel(self.app.timer)
            self.app.timer = None

    def test_learned_boss_checkpoint_matches_headless_start_and_stays_frozen(self):
        import tempfile
        from pathlib import Path
        from copy import deepcopy
        from auto_battle import run_battle
        from battle_config import resolve_settings
        from q_learning import QTable
        from rl_dragon import checkpoint_factory

        settings = resolve_settings()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'boss.json'
            model = QTable('boss', settings)
            model.save(path)
            factory = checkpoint_factory(path, settings)
            self.app.dragon_ai_factory = factory
            with patch.object(self.app, 'autosave'), patch('main.messagebox.askyesno', return_value=True):
                self.app.new_battle()
            automatic = run_battle(settings, 42, 'rule', factory)
            self.assertEqual(self.app.battle.initial_snapshot, automatic.initial_snapshot)
            self.assertEqual(self.app.battle.experiment, automatic.experiment)
            before = deepcopy(self.app.battle.dragon_ai.model.values)
            for i in range(3):
                self.app.battle.plan(i, 'attack')
            self.app.battle.resolve()
            self.assertEqual(before, self.app.battle.dragon_ai.model.values)
            self.assertEqual(QTable.load(path).values, before)

    def tearDown(self):
        self.cancel_timer()
        self.app.stop_charge_animation()
        self.root.destroy()

    def frame(self, event, elapsed):
        self.cancel_timer()
        with patch('main.time.perf_counter', return_value=elapsed):
            self.app.animate_event(event, 0)

    def test_hero_lunges_left_then_message_and_hp_update_at_impact(self):
        self.app.execute()
        self.frame(0, .04)
        self.assertLess(self.app.animation['offset'], 0)
        self.assertEqual(self.app.display_state['boss_hp'], BOSS_HP)
        self.assertNotIn('12ダメージ', self.app.message.cget('text'))
        self.frame(0, .12)
        self.assertEqual(self.app.display_state['boss_hp'], BOSS_HP-12)
        self.assertIn('12ダメージ', self.app.message.cget('text'))
        self.assertIn('12ダメージ', '\n'.join(self.app.log_messages))
        self.assertEqual(self.app.display_state['heroes'][2]['hp'], 72)
        self.frame(0, .32)
        self.assertIsNone(self.app.animation)

    def test_enemy_lunges_right_and_damage_waits_for_impact(self):
        self.app.execute()
        self.cancel_timer()
        index = next(i for i, e in enumerate(self.app.last_events) if e['actor'] == 'boss')
        self.app.display_state = self.app.last_events[index-1]['state']
        self.app.play_event(index)
        self.frame(index, .04)
        self.assertGreater(self.app.animation['offset'], 0)
        self.assertEqual(self.app.display_state['heroes'][2]['hp'], 72)
        self.frame(index, .12)
        self.assertEqual(self.app.display_state['heroes'][2]['hp'], 72-BOSS_DAMAGE['strike'])
        self.assertIn(BOSS_NAME+'の爪撃', self.app.message.cget('text'))

    def test_restart_cancels_animation_without_old_callbacks(self):
        self.app.execute()
        old_timer = self.app.timer
        with patch('main.messagebox.askyesno', return_value=True), patch.object(self.app, 'autosave'):
            self.app.new_battle()
        self.assertIsNone(self.app.timer)
        self.assertIsNone(self.app.animation)
        self.assertFalse(self.app.busy)
        self.assertEqual(self.app.display_state['boss_hp'], BOSS_HP)
        self.assertNotIn(old_timer, self.root.tk.call('after', 'info'))

    def test_full_width_messages_and_commands_remain_separate_during_battle(self):
        self.app.clear_plans()
        self.assertEqual(self.app.commands.winfo_manager(), 'pack')
        self.assertEqual(self.app.message_panel.winfo_manager(), 'pack')
        self.assertEqual(self.app.message_panel.master, self.root)
        for text in ('古い行', '少し前の行', '直前の行', '現在の行'):
            self.app.append_log(text)
        self.assertEqual([line.cget('text') for line in self.app.message_lines],
                         ['少し前の行', '直前の行', '現在の行'])
        for _ in range(3):
            self.app.set_plan('attack')
        self.assertEqual(self.app.commands.winfo_manager(), 'pack')
        self.assertEqual(self.app.message_panel.winfo_manager(), 'pack')
        self.assertIn('行動開始', self.app.hint.cget('text'))
        self.app.select_hero(1)
        self.assertEqual(self.app.commands.winfo_manager(), 'pack')
        self.app.set_plan('magic')
        self.assertEqual(self.app.message_panel.winfo_manager(), 'pack')
        self.app.execute()
        self.assertEqual(self.app.commands.winfo_manager(), 'pack')
        self.cancel_timer()
        self.app.play_event(len(self.app.last_events))
        self.assertEqual(self.app.commands.winfo_manager(), 'pack')

    def test_insufficient_mp_disables_magic_button(self):
        self.app.battle.heroes[1].mp = 3
        self.app.select_hero(1)
        self.assertEqual(self.app.action_buttons[4].cget('state'), 'disabled')

    def test_png_sprites_keep_transparency_and_move_with_attacker(self):
        for name in ('dragon', 'warrior', 'mage', 'priest'):
            self.assertTrue(self.app.assets.base[name].transparency_get(0, 0))
        self.app.draw_scene()
        origin = self.app.scene.coords('hero_sprite_0')[0]
        self.assertTrue(self.app.scene.find_withtag('background'))
        self.assertTrue(self.app.scene.find_withtag('boss_sprite'))
        self.app.execute()
        self.frame(0, .04)
        self.assertLess(self.app.scene.coords('hero_sprite_0')[0], origin)
        self.frame(0, .32)
        self.assertEqual(self.app.scene.coords('hero_sprite_0')[0], origin)

    def test_knocked_out_hero_has_black_empty_bar_gray_sprite_and_red_name(self):
        from pixel_tint import photo_rgba
        for name in ('warrior', 'mage', 'priest'):
            normal_pixels = photo_rgba(self.app.assets.image(name))[2]
            gray_pixels = photo_rgba(self.app.assets.image(name, grayscale=True))[2]
            self.assertTrue(any(0 < alpha < 255 for alpha in normal_pixels[3::4]))
            self.assertEqual(normal_pixels[3::4], gray_pixels[3::4])
        self.app.battle.heroes[0].hp = 0
        self.app.actor = 1
        self.app.refresh()
        canvas = self.app.scene
        self.assertFalse(canvas.find_withtag('hero_hp_fill_0'))
        self.assertEqual(canvas.itemcget('hero_hp_bg_0', 'fill'), '#000000')
        self.assertEqual(canvas.itemcget('hero_name_0', 'fill'), RED)
        self.assertEqual(self.app.party_rows[0][0].cget('fg'), RED)
        gray = self.app.assets.image('warrior', grayscale=True)
        self.assertEqual(canvas.itemcget('hero_sprite_0', 'image'), str(gray))
        self.assertTrue(gray.transparency_get(0, 0))
        for y in range(0, gray.height(), 3):
            for x in range(0, gray.width(), 3):
                if not gray.transparency_get(x, y):
                    r, g, b = gray.get(x, y)
                    self.assertEqual(r, g)
                    self.assertEqual(g, b)
        self.app.battle.heroes[0].hp = 45
        self.app.refresh()
        self.assertTrue(canvas.find_withtag('hero_hp_fill_0'))
        self.assertNotEqual(canvas.itemcget('hero_name_0', 'fill'), RED)
        self.assertEqual(canvas.itemcget('hero_sprite_0', 'image'), str(self.app.assets.image('warrior')))

    def test_revive_target_selection_accepts_dead_hero(self):
        self.app.battle.plans.clear()
        self.app.battle.heroes[0].hp = 0
        self.app.actor = 1
        self.app.refresh()
        self.app.pick(3)
        self.assertEqual(self.app.target_action, 'revive')
        self.app.select_hero(0)
        self.assertEqual(self.app.battle.plans[1], ('revive', 0))

    def test_history_scroll_stays_put_on_new_messages_and_latest_resumes_follow(self):
        for i in range(10):
            self.app.append_log(f'履歴{i}')
        self.app.scroll_messages('scroll', '-4', 'units')
        previous = [label.cget('text') for label in self.app.message_lines]
        self.app.append_log('新着メッセージ')
        self.assertEqual([label.cget('text') for label in self.app.message_lines], previous)
        self.assertEqual(self.app.latest_button.cget('state'), 'normal')
        self.app.latest_messages()
        self.assertEqual(self.app.message.cget('text'), '新着メッセージ')
        self.assertIsNone(self.app.message_end)
        self.app.append_log('次のメッセージ')
        self.assertEqual(self.app.message.cget('text'), '次のメッセージ')

    def test_party_assets_are_drawn_at_native_png_resolution(self):
        from pixel_assets import ASSET_DIR
        self.app.draw_scene()
        for i, name in enumerate(('warrior', 'mage', 'priest')):
            png = tk.PhotoImage(master=self.root, file=str(ASSET_DIR/'display'/(name+'.png')))
            actual = self.app.assets.image(name)
            self.assertEqual((actual.width(), actual.height()), (png.width(), png.height()))
            self.assertEqual(self.app.scene.itemcget(f'hero_sprite_{i}', 'image'), str(actual))
            for x, y in ((20, 20), (30, 40), (35, 65)):
                self.assertEqual(actual.get(x, y), png.get(x, y))

    def test_enemy_hit_has_exactly_two_hidden_visible_pulses(self):
        self.app.execute()
        states = []
        for elapsed in (.04, .10, .16, .21, .28):
            self.frame(0, elapsed)
            states.append(self.app.scene.itemcget('boss_sprite', 'state'))
        self.assertEqual(states, ['normal', 'hidden', 'normal', 'hidden', 'normal'])
        self.assertEqual(self.app.scene.itemcget('hero_sprite_0', 'state'), 'normal')

    def test_fatal_hit_blinks_twice_without_ko_text(self):
        self.app.battle.intent = Intent('strike', 2, 200)
        self.app.execute()
        self.cancel_timer()
        index = next(i for i, e in enumerate(self.app.last_events) if e['kind'] == 'enemy_attack')
        self.app.play_event(index)
        states = []
        for elapsed in (.10, .16, .21, .28):
            self.frame(index, elapsed)
            states.append(self.app.scene.itemcget('hero_sprite_2', 'state'))
        self.assertEqual(states, ['hidden', 'normal', 'hidden', 'normal'])
        self.assertEqual(self.app.display_state['heroes'][2]['hp'], 0)
        self.assertEqual(self.app.scene.itemcget('hero_name_2', 'fill'), RED)
        texts = [self.app.scene.itemcget(item, 'text') for item in self.app.scene.find_all()
                 if self.app.scene.type(item) == 'text']
        self.assertNotIn('KO', texts)

    def test_attack_guard_and_heal_use_distinct_effects(self):
        self.app.battle.plans.clear()
        self.app.battle.heroes[0].hp = 20
        self.app.battle.plan(0, 'guard')
        self.app.battle.plan(1, 'attack')
        self.app.battle.plan(2, 'heal', 0)
        self.app.execute()
        self.assertTrue(self.app.scene.find_withtag('effect_guard'))
        for kind, tag in [('heal', 'effect_heal'), ('attack', 'effect_magic')]:
            self.cancel_timer()
            index = next(i for i, e in enumerate(self.app.last_events) if e['kind'] == kind)
            self.app.play_event(index)
            self.frame(index, .12)
            self.assertTrue(self.app.scene.find_withtag(tag))
            self.assertTrue(self.app.scene.find_withtag('effect_guard'))

    def test_warrior_and_priest_attacks_have_different_effects_and_number_sizes(self):
        self.app.execute()
        sizes = []
        for actor, tag in ((0, 'effect_attack'), (2, 'effect_staff_hit')):
            self.cancel_timer()
            index = next(i for i, e in enumerate(self.app.last_events)
                         if e['actor'] == actor and e['kind'] == 'attack')
            self.app.play_event(index)
            self.frame(index, .12)
            self.assertTrue(self.app.scene.find_withtag(tag))
            font = self.app.scene.itemcget('damage_number', 'font')
            sizes.append(int(self.root.tk.call('font', 'actual', font, '-size')))
        self.assertGreater(sizes[0], sizes[1])

    def test_dragon_sweep_and_heavy_have_wind_and_breath_effects(self):
        for action, tag, elapsed in (('sweep', 'effect_wind', .12), ('heavy', 'effect_breath', .78)):
            self.app.battle.intent = Intent(action, 0, BOSS_DAMAGE[action])
            self.app.execute()
            self.cancel_timer()
            index = next(i for i, e in enumerate(self.app.last_events) if e['kind'] == 'enemy_attack')
            self.app.play_event(index)
            self.frame(index, elapsed)
            self.assertTrue(self.app.scene.find_withtag(tag))
            self.assertIn(str(BOSS_DAMAGE[action]), [self.app.scene.itemcget(item, 'text')
                          for item in self.app.scene.find_withtag('damage_number')])
            self.cancel_timer()
            self.app.play_event(len(self.app.last_events))
            for i in range(3):
                if self.app.battle.heroes[i].hp > 0:
                    self.app.battle.plan(i, 'attack')

    def test_charge_remains_visible_and_shakes_while_selecting_commands(self):
        from pixel_tint import photo_rgba
        self.app.battle.boss_charging = True
        self.app.refresh()
        self.assertFalse(self.app.busy)
        self.assertIsNotNone(self.app.charge_timer)
        self.assertTrue(self.app.scene.find_withtag('effect_charge'))
        self.assertEqual(self.app.scene.itemcget('boss_sprite', 'image'),
                         str(self.app.assets.image('dragon', charging=True)))
        normal = photo_rgba(self.app.assets.image('dragon'))[2]
        tinted = photo_rgba(self.app.assets.image('dragon', charging=True))[2]
        self.assertEqual(normal[3::4], tinted[3::4])
        before = self.app.scene.coords('boss_sprite')
        self.app.stop_charge_animation()
        self.app.pulse_charge()
        self.assertNotEqual(self.app.scene.coords('boss_sprite'), before)
        self.app.battle.boss_charging = False
        self.app.refresh()
        self.assertIsNone(self.app.charge_timer)
        self.assertEqual(self.app.scene.itemcget('boss_sprite', 'image'), str(self.app.assets.image('dragon')))

    def test_breath_damage_waits_until_explosion_reaches_target(self):
        self.app.battle.intent = Intent('heavy', 0, BOSS_DAMAGE['heavy'])
        self.app.execute()
        self.cancel_timer()
        index = next(i for i, event in enumerate(self.app.last_events) if event.get('action') == 'heavy')
        self.app.play_event(index)
        self.frame(index, .32)
        self.assertTrue(self.app.scene.find_withtag('effect_breath'))
        self.assertFalse(self.app.scene.find_withtag('damage_number'))
        self.assertEqual(self.app.display_state['heroes'][0]['hp'], 90)
        self.frame(index, .70)
        self.assertEqual(self.app.display_state['heroes'][0]['hp'], 90-BOSS_DAMAGE['heavy'])
        self.assertEqual(self.app.scene.itemcget('damage_number', 'text'), str(BOSS_DAMAGE['heavy']))


if __name__ == '__main__':
    unittest.main()
