"""Timing regressions: movement, messages and visible HP share one impact."""
import tkinter as tk
import unittest
from unittest.mock import patch

from main import App, RED
from battle import BOSS_HP, BOSS_DAMAGE, BOSS_NAME


class AnimationTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = App(self.root)
        for i in range(3):
            self.app.battle.plan(i, 'attack')

    def cancel_timer(self):
        if self.app.timer:
            self.root.after_cancel(self.app.timer)
            self.app.timer = None

    def tearDown(self):
        self.cancel_timer()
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
        self.assertEqual(self.app.action_buttons[1].cget('state'), 'disabled')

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


if __name__ == '__main__':
    unittest.main()
