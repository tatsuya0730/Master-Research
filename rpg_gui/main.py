"""Retro command battle GUI. Run: python rpg_gui/main.py"""
import json
import math
import time
from types import SimpleNamespace
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox

from battle import Battle
from battle_config import (MP_COSTS, BOSS_NAME, MAGIC_DAMAGE, HEAL_AMOUNT,
                           ETHER_AMOUNT, resolve_settings, load_settings)
from dragon_ai import FixedCycleAI
from pixel_assets import PixelAssets
from battle_effects import blinking_targets, draw_effects, draw_charge, damage_font_size, impact_phase
from ui_controls import CutEdgeButton


from ui_theme import BG, PANEL, WHITE, MUTED, GOLD, CYAN, RED, BODY_FONT, TITLE_FONT, BUTTON_FONT, NUMBER_FONT, center_window
BATTLE_TITLE = '紅竜の砦'
LABELS = dict(attack='たたかう', taunt='挑発', magic='魔法攻撃', heal='回復魔法',
              guard='ぼうぎょ', revive='復活薬', ether='MP回復薬')
DETAILS = dict(attack='敵単体に通常攻撃', magic=f'MP {MP_COSTS["magic"]} / 敵に{MAGIC_DAMAGE}ダメージの魔法攻撃',
               taunt='このラウンドの単体攻撃を戦士へ引き付ける / 全体攻撃には無効',
               heal=f'MP {MP_COSTS["heal"]} / 仲間1人のHPを{HEAL_AMOUNT}回復', guard='このラウンドの被ダメージを1/4に軽減',
               revive='共有アイテム / 戦闘不能の仲間を最大HPの半分で復活',
               ether=f'共有アイテム / 生存している仲間のMPを{ETHER_AMOUNT}回復')

class App:
    def __init__(self, root, dragon_ai_factory=FixedCycleAI, seed=None, settings=None,
                 on_exit=None, experiment_metadata=None, record_logs=True):
        self.record_logs = record_logs
        self.on_exit = on_exit
        self.experiment_metadata = experiment_metadata
        self.dragon_ai_factory = dragon_ai_factory
        self.settings = resolve_settings(settings)
        self.seed = self.settings['default_seed'] if seed is None else seed
        self.boss_name = self.settings['boss_name']
        self.details = dict(DETAILS)
        self.details.update(
            magic=f"MP {self.settings['mp_costs']['magic']} / 敵に{self.settings['magic_damage']}ダメージの魔法攻撃",
            heal=f"MP {self.settings['mp_costs']['heal']} / 仲間1人のHPを{self.settings['heal_amount']}回復",
            ether=f"共有アイテム / 生存している仲間のMPを{self.settings['ether_amount']}回復",
            guard=f"このラウンドの被ダメージを1/{self.settings['guard_divisor']}に軽減",
            revive=(DETAILS['revive'] if self.settings['revive_divisor'] == 2 else
                    f"共有アイテム / 戦闘不能の仲間を最大HPの1/{self.settings['revive_divisor']}で復活"))
        self.root = root
        root.title(BATTLE_TITLE + ' — RPG Battle Lab')
        root.geometry('1120x820')
        root.minsize(960, 800)
        center_window(root, 1120, 820)
        root.configure(bg=BG)
        self.font = (BODY_FONT, 11)
        self.actor = 0
        self.target_action = None
        self.busy = False
        self.timer = None
        self.last_events = []
        self.animation = None
        self.display_state = None
        self.editing_plan = False
        self.saved_path = None
        self.recent_messages = []
        self.log_messages = []
        self.history_window = None
        self.history_text = None
        self.message_end = None
        self.wrapped_messages = []
        self.guard_visuals = set()
        self.charge_timer = None
        self.charge_phase = 0
        self.assets = PixelAssets(root)
        self.build()
        root.bind('<Return>', lambda e: self.execute())
        root.bind('<Escape>', lambda e: self.cancel_target())
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.new_battle(initial=True)

    def button(self, parent, text, command, **kw):
        return CutEdgeButton(parent, text=text, command=command, font=(BUTTON_FONT, 11),
                             padx=12, pady=7, **kw)

    def build(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill='x', padx=24, pady=(16, 9))
        tk.Label(header, text=BATTLE_TITLE, bg=BG, fg=WHITE,
                 font=(TITLE_FONT, 23)).pack(side='left')
        tk.Label(header, text='COMMAND BATTLE / PROTOTYPE', bg=BG, fg=MUTED,
                 font=(NUMBER_FONT, 9)).pack(side='left', padx=22)
        self.button(header, '新しい戦闘', self.new_battle).pack(side='right')
        log_button = self.button(header, 'ログを保存', self.export)
        log_button.pack(side='right', padx=8)
        if not self.record_logs:
            log_button.configure(state='disabled')
        if self.on_exit is not None:
            self.button(header, 'タイトルへ', self.close).pack(side='right', padx=4)
        self.scene = tk.Canvas(self.root, bg='#111b30', highlightthickness=1,
                               highlightbackground='#405275', height=220)
        self.scene.pack(fill='both', expand=True, padx=24)
        self.scene.bind('<Configure>', lambda e: self.draw_scene())
        self.message_panel = tk.Frame(self.root, bg=PANEL, padx=14, pady=8,
                                      highlightthickness=2, highlightbackground='#9dacce')
        self.message_panel.pack(fill='x', padx=24, pady=(10, 0))
        self.message_font = tkfont.Font(root=self.root, family=BODY_FONT, size=11)
        controls = tk.Frame(self.message_panel, bg=PANEL)
        controls.pack(side='right', fill='y', padx=(10, 0))
        self.message_scrollbar = tk.Scrollbar(controls, orient='vertical', command=self.scroll_messages)
        self.message_scrollbar.pack(side='right', fill='y')
        history_buttons = tk.Frame(controls, bg=PANEL)
        history_buttons.pack(side='left', padx=(0, 8))
        self.full_history_button = self.button(history_buttons, '全体表示', self.show_full_history)
        self.full_history_button.configure(pady=3)
        self.full_history_button.pack(fill='x', pady=(0, 4))
        self.latest_button = self.button(history_buttons, '最新へ', self.latest_messages)
        self.latest_button.configure(pady=3)
        self.latest_button.pack(fill='x')
        self.message_text_area = tk.Frame(self.message_panel, bg=PANEL)
        self.message_text_area.pack(side='left', fill='x', expand=True)
        self.message_lines = []
        for color in ('#687ca4', '#a4b3d2', WHITE):
            line = tk.Label(self.message_text_area, text='', bg=PANEL, fg=color,
                            font=self.message_font, anchor='w', height=1)
            line.pack(fill='x')
            self.message_lines.append(line)
        self.message = self.message_lines[-1]
        for widget in (self.message_panel, self.message_text_area, *self.message_lines):
            widget.bind('<MouseWheel>', self.message_wheel)
            widget.bind('<Button-4>', lambda e: self.scroll_messages('scroll', '-1', 'units'))
            widget.bind('<Button-5>', lambda e: self.scroll_messages('scroll', '1', 'units'))
        self.message_panel.bind('<Configure>', lambda e: self.render_messages())
        lower = tk.Frame(self.root, bg=BG)
        lower.pack(fill='x', padx=24, pady=(10, 0))
        self.action_area = tk.Frame(lower, bg=PANEL, width=440, height=250,
                                    highlightthickness=2, highlightbackground='#9dacce')
        self.action_area.pack(side='left', fill='y', padx=(0, 12))
        self.action_area.pack_propagate(False)
        self.commands = tk.Frame(self.action_area, bg=PANEL, padx=14, pady=10,
                                 highlightthickness=2, highlightbackground='#9dacce')
        self.commands.pack(fill='both', expand=True)
        self.command_title = tk.Label(self.commands, bg=PANEL, fg=GOLD,
                                      font=(TITLE_FONT, 12), anchor='w')
        self.command_title.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 7))
        self.action_buttons = []
        for n in range(5):
            b = self.button(self.commands, '', lambda slot=n: self.pick(slot), width=14)
            b.grid(row=1 + n//2, column=n%2, padx=3, pady=3, sticky='ew')
            self.action_buttons.append(b)
        self.undo_button = self.button(self.commands, '入力をやり直す', self.clear_plans, width=14)
        self.undo_button.grid(row=3, column=1, padx=3, pady=3, sticky='ew')
        party = tk.Frame(lower, bg=PANEL, padx=12, pady=8,
                         highlightthickness=2, highlightbackground='#9dacce')
        party.pack(side='left', fill='both', expand=True)
        self.party_rows = []
        for i in range(3):
            row = tk.Frame(party, bg=PANEL)
            row.pack(fill='x', pady=3)
            b = self.button(row, '', lambda who=i: self.select_hero(who), width=10)
            b.pack(side='left')
            status = tk.Frame(row, bg=PANEL)
            status.pack(side='left', padx=12, fill='x', expand=True)
            label = tk.Label(status, bg=PANEL, fg=WHITE, anchor='w',
                             font=(NUMBER_FONT, 10))
            label.pack(fill='x')
            label.description = tk.Label(status, bg=PANEL, fg=MUTED, anchor='w',
                                         font=(BODY_FONT, 10))
            label.description.pack(fill='x')
            self.party_rows.append((b, label))
        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(fill='x', padx=24, pady=(8, 0))
        self.hint = tk.Label(bottom, bg=BG, fg=CYAN, anchor='w', font=(BODY_FONT, 10))
        self.hint.pack(side='left', fill='x', expand=True)
        self.execute_button = self.button(bottom, '行動開始  ▶', self.execute, primary=True)
        self.execute_button.pack(side='right')
        self.edit_button = self.button(bottom, '入力を修正', self.clear_plans)
        self.edit_button.pack(side='right', padx=8)
        tk.Label(self.root, text='味方の名前で切替 / 回復魔法は対象を選択 / Enter：行動開始 / Esc：対象選択を戻す',
                 bg=BG, fg=MUTED, font=(BODY_FONT, 9)).pack(pady=(0, 12))

    def new_battle(self, initial=False):
        if not initial:
            text = ('進行中の戦闘を終了し、' if self.battle.history and not self.battle.outcome else '') + '同じ条件で新しい戦闘を開始しますか？'
            text += '\n履歴は自動保存します。' if self.record_logs else '\n対戦記録は保存しません。'
            if not messagebox.askyesno('新しい戦闘', text, parent=self.root, default='no'):
                return
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.stop_charge_animation()
        if not initial and self.battle.history:
            self.autosave()
        self.battle = Battle(seed=self.seed, dragon_ai=self.dragon_ai_factory(), settings=self.settings)
        self.actor = 0
        self.target_action = None
        self.busy = False
        self.last_events = []
        self.animation = None
        self.display_state = self.battle.snapshot()
        self.editing_plan = False
        self.saved_path = None
        self.log_messages.clear()
        self.recent_messages.clear()
        self.message_end = None
        self.guard_visuals.clear()
        self.append_log(f'{self.boss_name}が現れた！ 3人の行動を選ぼう。')
        self.update_full_history(reset=True)
        self.refresh()

    def append_log(self, text, show=True):
        if show:
            self.recent_messages.append(text)
            self.render_messages()
        self.log_messages.append(text)
        self.update_full_history()

    def show_full_history(self):
        if self.history_window is None or not self.history_window.winfo_exists():
            self.history_window = tk.Toplevel(self.root)
            self.history_window.title('戦闘履歴 — 全体表示')
            self.history_window.geometry('800x480')
            self.history_window.configure(bg=PANEL)
            self.history_window.protocol('WM_DELETE_WINDOW', self.history_window.withdraw)
            scrollbar = tk.Scrollbar(self.history_window, orient='vertical')
            scrollbar.pack(side='right', fill='y')
            self.history_text = tk.Text(self.history_window, bg=BG, fg=WHITE,
                                        font=self.font, wrap='word', padx=14, pady=12,
                                        relief='flat', state='disabled', yscrollcommand=scrollbar.set)
            self.history_text.pack(fill='both', expand=True)
            scrollbar.configure(command=self.history_text.yview)
        self.update_full_history(reset=True)
        self.history_window.deiconify()
        self.history_window.lift()

    def update_full_history(self, reset=False):
        if self.history_window is None or not self.history_window.winfo_exists():
            return
        follow = self.history_text.yview()[1] >= .999
        top = self.history_text.index('@0,0')
        self.history_text.configure(state='normal')
        self.history_text.delete('1.0', 'end')
        self.history_text.insert('end', '\n'.join(self.log_messages) + '\n')
        self.history_text.configure(state='disabled')
        if reset or follow:
            self.history_text.see('end')
        else:
            self.history_text.yview(top)

    def render_messages(self):
        """Show the last three physical lines, oldest/dimmest at the top."""
        width = self.message_text_area.winfo_width() - 4
        if width <= 0:
            width = max(720, self.root.winfo_width() - 200)
        lines = []
        glyph_widths = {}
        for message in self.recent_messages:
            for paragraph in message.splitlines() or ['']:
                current, used = '', 0
                for char in paragraph:
                    if char not in glyph_widths:
                        glyph_widths[char] = self.message_font.measure(char)
                    size = glyph_widths[char]
                    if current and used + size > width:
                        lines.append(current)
                        current, used = '', 0
                    current += char
                    used += size
                lines.append(current)
        self.wrapped_messages = [''] * max(0, 3-len(lines)) + lines
        total = len(self.wrapped_messages)
        end = total if self.message_end is None else min(total, max(3, self.message_end))
        visible = self.wrapped_messages[end-3:end]
        for label, line in zip(self.message_lines, visible):
            label.configure(text=line)
        self.message_scrollbar.set((end-3)/total, end/total)
        self.latest_button.configure(state='disabled' if self.message_end is None else 'normal')

    def scroll_messages(self, command, amount, units=None):
        total = len(self.wrapped_messages)
        end = total if self.message_end is None else self.message_end
        if command == 'moveto':
            end = round(float(amount)*total) + 3
        else:
            end += int(amount) * (3 if units == 'pages' else 1)
        end = max(3, min(total, end))
        self.message_end = None if end == total else end
        self.render_messages()

    def latest_messages(self):
        self.message_end = None
        self.render_messages()

    def message_wheel(self, event):
        if event.delta:
            self.scroll_messages('scroll', -max(1, abs(event.delta)//120) if event.delta > 0
                                 else max(1, abs(event.delta)//120), 'units')
        return 'break'

    def select_hero(self, index):
        if self.busy or self.battle.outcome:
            return
        if self.target_action:
            self.set_plan(self.target_action, index)
        elif self.battle.heroes[index].hp > 0:
            self.actor = index
            self.editing_plan = True
            self.refresh()

    def pick(self, slot):
        if self.busy or self.battle.outcome:
            return
        action = self.battle.actions(self.actor)[slot]
        if action in ('heal', 'revive', 'ether'):
            self.target_action = action
            self.refresh()
            self.hint.configure(text=f'{LABELS[action]}：右の仲間の名前をクリック / Escで戻る')
        else:
            self.set_plan(action)

    def set_plan(self, action, target=None):
        error = self.battle.plan(self.actor, action, target)
        if error:
            self.hint.configure(text=error)
            return
        self.target_action = None
        self.editing_plan = False
        pending = [i for i, h in enumerate(self.battle.heroes)
                   if h.hp > 0 and i not in self.battle.plans]
        if pending:
            self.actor = pending[0]
        self.refresh()

    def cancel_target(self):
        self.target_action = None
        self.refresh()

    def clear_plans(self):
        if self.busy or self.battle.outcome:
            return
        self.battle.plans.clear()
        self.editing_plan = False
        self.target_action = None
        self.actor = next(i for i, h in enumerate(self.battle.heroes) if h.hp > 0)
        self.refresh()

    def execute(self):
        if self.busy or self.battle.outcome or self.target_action:
            return
        if any(h.hp > 0 and i not in self.battle.plans for i, h in enumerate(self.battle.heroes)):
            self.hint.configure(text='生存している全員の行動を選んでください')
            return
        self.busy = True
        self.guard_visuals.clear()
        self.display_state = self.battle.snapshot()
        self.append_log(f'── ROUND {self.battle.round:02d} ──')
        self.battle.resolve()
        self.last_events = self.battle.events
        self.refresh()
        self.play_event(0)

    def play_event(self, index):
        self.timer = None
        if index < len(self.last_events):
            event = self.last_events[index]
            self.animation = dict(event=event, offset=0, impact=False, progress=0)
            self.sync_charge_animation()
            self.animate_event(index, time.perf_counter())
        else:
            self.animation = None
            self.busy = False
            self.guard_visuals.clear()
            self.display_state = self.battle.snapshot()
            self.actor = next((i for i, h in enumerate(self.battle.heroes) if h.hp > 0), 0)
            self.refresh()
            if self.battle.outcome:
                self.autosave()

    def animate_event(self, index, started):
        """One timer owns the entire sequence; impact commits text and visible HP."""
        self.timer = None
        event = self.last_events[index]
        moving = event['kind'] in ('attack', 'magic', 'enemy_attack', 'heal', 'taunt', 'revive', 'ether')
        elapsed = time.perf_counter() - started
        duration = 1.05 if event.get('action') == 'heavy' else .65 if event['kind'] == 'charge' \
            else 0.32 if moving else 0.35
        progress = min(1.0, elapsed / duration)
        state = self.animation
        state['progress'] = progress
        # Move forward, hold at impact, then return to the exact origin.
        stride = min(progress / .25, 1.0, max(0.0, (1.0-progress) / .30))
        distance = 32 if event['kind'] in ('attack', 'enemy_attack') else 16
        if event.get('action') == 'heavy':
            distance = 0
        direction = 1 if event['actor'] == 'boss' else -1
        state['offset'] = direction * distance * stride if moving else 0
        if not state['impact'] and (progress >= impact_phase(event) or not moving):
            state['impact'] = True
            self.display_state = event['state']
            if event['kind'] == 'guard':
                self.guard_visuals.add(event['actor'])
            self.append_log(event['text'])
            self.refresh()
        else:
            self.draw_scene()
        if progress < 1.0:
            self.timer = self.root.after(16, lambda: self.animate_event(index, started))
        else:
            self.animation = None
            self.draw_scene()
            self.timer = self.root.after(180, lambda: self.play_event(index + 1))

    def refresh(self):
        battle = self.battle
        if not self.busy:
            self.display_state = battle.snapshot()
        visible_heroes = [SimpleNamespace(**h) for h in self.display_state['heroes']]
        finished = self.display_state['outcome'] is not None
        self.command_title.configure(text='行動を解決中' if self.busy
                                     else f'{battle.heroes[self.actor].name} のコマンド')
        for button, action in zip(self.action_buttons, battle.actions(self.actor)):
            cost = self.settings['mp_costs'].get(action, 0)
            unavailable = battle.heroes[self.actor].mp < cost
            if action in battle.items:
                unavailable |= battle.available_items(action, self.actor) <= 0
                if action == 'revive':
                    unavailable |= not any(h.hp == 0 for h in battle.heroes)
                else:
                    unavailable |= not any(h.hp > 0 and h.mp < h.max_mp for h in battle.heroes)
            suffix = f' ×{battle.items[action]}' if action in battle.items else f'  {cost}MP' if cost else ''
            button.configure(text=LABELS[action] + suffix,
                             state='disabled' if self.busy or finished or unavailable else 'normal')
            button.bind('<Enter>', lambda e, a=action: self.show_detail(a))
            button.bind('<Leave>', lambda e: self.default_hint())
        for i, (button, label) in enumerate(self.party_rows):
            hero = visible_heroes[i]
            plan = battle.plans.get(i)
            desc = '戦闘不能' if hero.hp == 0 else '待機中' if self.busy else '行動を選択'
            if self.busy and self.animation and self.animation['event']['actor'] == i:
                desc = '行動中'
            if plan:
                desc = LABELS[plan[0]] + (f' → {battle.heroes[plan[1]].name}' if plan[1] is not None else '')
            button.configure(text=('▶ ' if i == self.actor else '') + hero.name,
                             fg=RED if hero.hp == 0 else WHITE,
                             disabledforeground=RED if hero.hp == 0 else MUTED,
                             bg='#35528a' if i == self.actor else '#193872',
                             state='disabled' if self.busy or finished else 'normal')
            label.configure(text=f'HP {hero.hp}/{hero.max_hp}    MP {hero.mp}/{hero.max_mp}',
                            fg=RED if hero.hp == 0 else GOLD if hero.hp <= hero.max_hp // 3 else WHITE)
            label.description.configure(text=desc, fg=RED if hero.hp == 0 else MUTED)
        ready = all(h.hp == 0 or i in battle.plans for i, h in enumerate(battle.heroes))
        self.edit_button.configure(state='normal' if ready and not self.busy and not finished else 'disabled')
        self.execute_button.configure(state='normal' if ready and not (self.busy or finished or self.target_action) else 'disabled')
        self.undo_button.configure(state='disabled' if self.busy or finished else 'normal')
        self.default_hint()
        self.sync_charge_animation()
        self.draw_scene()

    def stop_charge_animation(self):
        if self.charge_timer is not None:
            self.root.after_cancel(self.charge_timer)
            self.charge_timer = None

    def sync_charge_animation(self):
        firing = self.animation and self.animation['event'].get('action') == 'heavy'
        charging = self.display_state.get('boss_charging', False) and not self.display_state['outcome'] and not firing
        if charging and self.charge_timer is None:
            self.charge_timer = self.root.after(50, self.pulse_charge)
        elif not charging:
            self.stop_charge_animation()

    def pulse_charge(self):
        self.charge_timer = None
        if self.display_state.get('boss_charging', False) and not self.display_state['outcome']:
            self.charge_phase += 1
            self.draw_scene()
            self.sync_charge_animation()

    def show_detail(self, action):
        if not self.target_action and not self.busy and not self.battle.outcome:
            self.hint.configure(text=self.details[action])

    def default_hint(self):
        if self.busy:
            text = '行動を解決中…'
        elif self.battle.outcome:
            text = '戦闘終了 / 新しい戦闘で再挑戦できます'
        elif self.target_action:
            text = f'{LABELS[self.target_action]}の対象を、右の仲間から選択してください'
        elif all(h.hp == 0 or i in self.battle.plans for i, h in enumerate(self.battle.heroes)):
            text = '全員の入力が完了しました / 行動開始で実行します'
        else:
            text = '3人の行動を選択してください'
        self.hint.configure(text=text)

    def draw_scene(self):
        if not hasattr(self, 'battle'):
            return
        c = self.scene
        c.delete('all')
        visible = self.display_state or self.battle.snapshot()
        heroes = [SimpleNamespace(**h) for h in visible['heroes']]
        animation = self.animation
        acting = animation['event']['actor'] if animation else None
        offset = animation['offset'] if animation else 0
        firing = animation and animation['event'].get('action') == 'heavy'
        charging = visible.get('boss_charging', False) and not visible['outcome'] and not firing
        boss_shake = (-2, 1, -1, 2)[self.charge_phase % 4] if charging else 0
        hidden_targets = blinking_targets(animation['event'], animation['progress']) \
            if animation and animation['impact'] else set()
        width, height = max(900, c.winfo_width()), max(250, c.winfo_height())
        sx, sy = width / 1068, height / 330

        def rect(x1, y1, x2, y2, color, **kw):
            c.create_rectangle(x1*sx, y1*sy, x2*sx, y2*sy, fill=color, outline='', **kw)

        def text(x, y, value, color=WHITE, size=11, bold=False, **kw):
            c.create_text(x*sx, y*sy, text=value, fill=color,
                          font=(NUMBER_FONT if str(value).isascii() else TITLE_FONT, size,
                                'bold' if bold else 'normal'), **kw)

        base = self.assets.base['background']
        background_zoom = math.ceil(max(width / base.width(), height / base.height()))
        background = self.assets.image('background', background_zoom)
        c.create_image(width/2, height, image=background, anchor='s', tags='background')
        sprite_zoom = 1
        # Position feet within the visible floor, accounting for background cropping.
        floor_top = max(height * .42, height - background.height() * .43)
        hero_feet = [floor_top + (height - floor_top) * (.24 + i * .23)
                     for i in range(3)]
        text(28, 23, f"ROUND {visible['round']:02d}", CYAN, 12, anchor='w')
        text(1040, 23, '砦の城壁', MUTED, 11, anchor='e')
        if visible['boss_hp'] or (animation and animation['event']['kind'] in ('attack', 'magic')):
            boss_offset = (offset if acting == 'boss' else 0) + boss_shake
            c.create_oval((170+boss_offset)*sx, 264*sy, (380+boss_offset)*sx, 300*sy,
                          fill='#172933', outline='', tags='boss_shadow')
            c.create_image((310 + boss_offset)*sx, 282*sy,
                           image=self.assets.image('dragon', sprite_zoom, charging=charging), anchor='s', tags='boss_sprite',
                           state='hidden' if 'boss' in hidden_targets else 'normal')
        text(310, 47, self.boss_name, WHITE, 15)
        rect(205, 63, 415, 69, '#000000')
        if visible['boss_hp'] > 0:
            rect(205, 63, 205+210*visible['boss_hp']/self.battle.boss_max_hp, 69, '#74c4cc')
        text(310, 302, f"HP {visible['boss_hp']} / {self.battle.boss_max_hp}", MUTED, 10)
        for i, hero in enumerate(heroes):
            x = 745+i*65 + (offset if acting == i else 0)
            y = hero_feet[i] / sy - 65
            c.create_oval((x-10)*sx, (y+59)*sy, (x+76)*sx, (y+70)*sy, fill='#172933', outline='')
            if i == self.actor and not self.battle.outcome and not self.busy:
                text(x-18, y+32, '▶', GOLD, 17)
            sprite_name = ['warrior', 'mage', 'priest'][i]
            c.create_image((x+32)*sx, (y+65)*sy + self.assets.foot_padding[sprite_name]*sprite_zoom,
                           image=self.assets.image(sprite_name, sprite_zoom, grayscale=hero.hp == 0),
                           anchor='s', tags=f'hero_sprite_{i}',
                           state='hidden' if i in hidden_targets else 'normal')
            text(x+35, y+77, hero.name, RED if hero.hp == 0 else GOLD if hero.hp <= hero.max_hp//3 else WHITE,
                 10, tags=f'hero_name_{i}')
            rect(x+1, y+87, x+69, y+91, '#000000', tags=f'hero_hp_bg_{i}')
            if hero.hp > 0:
                rect(x+1, y+87, x+1+68*hero.hp/hero.max_hp, y+91,
                     '#dfb461' if hero.hp <= hero.max_hp//3 else '#76cfb2', tags=f'hero_hp_fill_{i}')
        centers = {'boss': (310 + (offset if acting == 'boss' else 0) + boss_shake, 170)}
        centers.update({i: (777+i*65+(offset if acting == i else 0), hero_feet[i]/sy-45)
                        for i in range(3)})
        active_guards = {i for i in self.guard_visuals if heroes[i].hp > 0}
        if charging:
            draw_charge(c, sx, sy, centers['boss'], self.charge_phase*.15)
        draw_effects(c, sx, sy, animation['event'] if animation else {'impacts': [], 'kind': 'idle'},
                     animation['progress'] if animation and (animation['impact'] or firing) else 0,
                     centers, active_guards)
        if animation and animation['impact']:
            progress = animation['progress']
            for impact in animation['event']['impacts']:
                target = impact['target']
                if target == 'boss':
                    x, y = 310, 135
                else:
                    x, y = 780+target*65, hero_feet[target] / sy - 49
                rise = 30 * max(0, progress - impact_phase(animation['event']))
                color = CYAN if impact.get('resource') == 'mp' else '#99f4c0' if impact['healing'] else '#fff2c0'
                value = ('MP+' if impact.get('resource') == 'mp' else '+' if impact['healing'] else '') + str(impact['amount'])
                size = damage_font_size(impact['amount'], healing=impact['healing'])
                text(x+2, y-14-rise, value, '#0b1424', size, bold=True, tags='damage_number_shadow')
                text(x, y-16-rise, value, color, size, bold=True, tags='damage_number')
        if visible['outcome'] and not self.busy:
            rect(340, 115, 720, 215, '#102764')
            text(530, 148, {'victory': 'VICTORY', 'defeat': 'DEFEAT', 'timeout': 'BATTLE END'}[visible['outcome']], GOLD, 26)
            text(530, 186, '新しい戦闘から、もう一度挑戦できます', WHITE, 11)

    def write_log(self, path):
        if not self.record_logs:
            return
        payload = dict(schema_version=7, controller=self.battle.experiment['ai']['name'],
                       ai=self.battle.experiment['ai'], settings=self.battle.experiment['settings'],
                       seed=self.battle.seed, saved_at=datetime.now().isoformat(),
                       initial=self.battle.initial_snapshot,
                       rounds=self.battle.history, current=self.battle.snapshot())
        if self.experiment_metadata is not None:
            payload['experiment'] = self.experiment_metadata
        Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    def autosave(self):
        if not self.record_logs:
            return
        try:
            folder = Path(__file__).resolve().parent / 'logs'
            folder.mkdir(exist_ok=True)
            if self.saved_path is None:
                self.saved_path = folder / (datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
            self.write_log(self.saved_path)
            self.append_log(f'戦闘ログを保存しました：{self.saved_path.name}', show=False)
        except OSError as exc:
            messagebox.showerror('保存できません', str(exc))

    def export(self):
        if not self.record_logs:
            return
        path = filedialog.asksaveasfilename(title='戦闘ログを保存', defaultextension='.json',
                                          filetypes=[('JSON', '*.json')])
        if path:
            try:
                self.write_log(path)
                self.hint.configure(text='戦闘ログを保存しました')
            except OSError as exc:
                messagebox.showerror('保存できません', str(exc))

    def close(self):
        self.stop_charge_animation()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.battle.history:
            self.autosave()
        self.root.destroy()
        if self.on_exit is not None:
            callback, self.on_exit = self.on_exit, None
            callback()


if __name__ == '__main__':
    from experiment_launcher import launch
    launch(battle_app_class=App)
