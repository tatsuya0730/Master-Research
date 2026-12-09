"""Retro command battle GUI. Run: python rpg_gui/main.py"""
import json
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from battle import Battle


BG = '#090e21'
PANEL = '#102764'
WHITE = '#eef3ff'
MUTED = '#a1b4d4'
GOLD = '#f2cf79'
CYAN = '#78dbdb'
LABELS = dict(attack='たたかう', power='強撃', cover='かばう', heal='ケアル',
              guard='ぼうぎょ', potion='ポーション', revive='フェニックスの羽')
DETAILS = dict(attack='敵単体に通常攻撃', power='MP 3 / 敵に26ダメージ',
               cover='MP 2 / 仲間1人の単体攻撃を引き受け、被害を半減',
               heal='MP 4 / 仲間1人のHPを32回復', guard='このラウンドの被害を半減',
               potion='共有アイテム / 仲間1人のHPを40回復',
               revive='共有アイテム / 戦闘不能の仲間を最大HPの半分で蘇生')

# Original, code-native pixel sprites. No external artwork required.
HERO = [
    '      hh        ', '     hhhh       ', '     hsssh      ',
    '     ssss       ', '      ss        ', '    aaaaa       ',
    '   aaaaaaa      ', '   saaaaass     ', '   saaaaass     ',
    '    aaaaa       ', '    bbbbb       ', '    bb bb       ',
    '    bb bb       ', '   ddd ddd      ',
]
BOSS = [
    '      kk          kk      ', '      kck        kck      ',
    '      kcck      kcck      ', '  kk  kcccckkkkcccck  kk  ',
    '  kck kcccccccccccck kck  ', '  kcckkccwccccwccckkcck  ',
    '   kcccccyccccycccccck   ', '    kccccccccccccccck    ',
    '     kcccssssssccck      ', '    kccccsssssscccck     ',
    '   kcccccssssssccccck    ', '  kcccccccssssccccccck   ',
    ' kccc kcccccccccck ccck  ', ' kcc  kcccllllccck  cck  ',
    ' kk   kcccllllccck   kk  ', '     kccccllllcccck      ',
    '    kcccccllllccccck     ', '   kcccccccllccccccck    ',
    '  kccccc kcccck ccccck   ', '  kcccc  kcccck  cccck   ',
    '  kccc    kcck    ccck   ', ' kcccc    kcck    cccck  ',
    ' kssss    kssk    ssssk  ', ' kkkkk    kkkk    kkkkk  ',
]


class App:
    def __init__(self, root):
        self.root = root
        root.title('蒼の残響 — RPG Battle Lab')
        root.geometry('1120x820')
        root.minsize(960, 720)
        root.configure(bg=BG)
        self.font = ('Yu Gothic UI', 11)
        self.actor = 0
        self.target_action = None
        self.busy = False
        self.timer = None
        self.last_events = []
        self.saved_path = None
        self.build()
        root.bind('<Return>', lambda e: self.execute())
        root.bind('<Escape>', lambda e: self.cancel_target())
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.new_battle(initial=True)

    def button(self, parent, text, command, **kw):
        return tk.Button(parent, text=text, command=command, font=self.font,
                         bg='#193872', fg=WHITE, activebackground='#31579b',
                         activeforeground=WHITE, relief='flat', bd=0,
                         cursor='hand2', padx=12, pady=7, **kw)

    def build(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill='x', padx=24, pady=(16, 9))
        tk.Label(header, text='蒼 の 残 響', bg=BG, fg=WHITE,
                 font=('Yu Gothic UI', 23, 'bold')).pack(side='left')
        tk.Label(header, text='COMMAND BATTLE / PROTOTYPE', bg=BG, fg=MUTED,
                 font=('Consolas', 10)).pack(side='left', padx=22)
        self.button(header, '新しい戦闘', self.new_battle).pack(side='right')
        self.button(header, 'ログを保存', self.export).pack(side='right', padx=8)
        self.scene = tk.Canvas(self.root, bg='#111b30', highlightthickness=1,
                               highlightbackground='#405275', height=260)
        self.scene.pack(fill='both', expand=True, padx=24)
        self.scene.bind('<Configure>', lambda e: self.draw_scene())
        self.intent_label = tk.Label(self.root, bg='#232e4a', fg=GOLD, anchor='w',
                                     padx=16, pady=10, font=('Yu Gothic UI', 12, 'bold'))
        self.intent_label.pack(fill='x', padx=24, pady=(10, 10))
        lower = tk.Frame(self.root, bg=BG)
        lower.pack(fill='x', padx=24)
        self.commands = tk.Frame(lower, bg=PANEL, padx=14, pady=10,
                                 highlightthickness=2, highlightbackground='#9dacce')
        self.commands.pack(side='left', fill='both', padx=(0, 12))
        self.command_title = tk.Label(self.commands, bg=PANEL, fg=GOLD,
                                      font=('Yu Gothic UI', 12, 'bold'), anchor='w')
        self.command_title.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 7))
        self.action_buttons = []
        for n in range(5):
            b = self.button(self.commands, '', lambda slot=n: self.pick(slot), width=14)
            b.grid(row=1 + n // 2, column=n % 2, padx=3, pady=3, sticky='ew')
            self.action_buttons.append(b)
        self.undo_button = self.button(self.commands, '入力をやり直す', self.clear_plans, width=14)
        self.undo_button.grid(row=3, column=1, padx=3, pady=3)
        party = tk.Frame(lower, bg=PANEL, padx=12, pady=8,
                         highlightthickness=2, highlightbackground='#9dacce')
        party.pack(side='left', fill='both', expand=True)
        self.party_rows = []
        for i in range(3):
            row = tk.Frame(party, bg=PANEL)
            row.pack(fill='x', pady=3)
            b = self.button(row, '', lambda who=i: self.select_hero(who), width=10)
            b.pack(side='left')
            label = tk.Label(row, bg=PANEL, fg=WHITE, anchor='w', justify='left',
                             font=('Yu Gothic UI', 10))
            label.pack(side='left', padx=12, fill='x', expand=True)
            self.party_rows.append((b, label))
        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(fill='x', padx=24, pady=(8, 0))
        self.hint = tk.Label(bottom, bg=BG, fg=CYAN, anchor='w', font=('Yu Gothic UI', 10))
        self.hint.pack(side='left', fill='x', expand=True)
        self.execute_button = self.button(bottom, '行動開始  ▶', self.execute)
        self.execute_button.pack(side='right')
        self.log = tk.Text(self.root, height=4, bg='#0b142a', fg=WHITE,
                           font=('Yu Gothic UI', 10), relief='flat', padx=12, pady=8,
                           wrap='word', state='disabled')
        self.log.pack(fill='x', padx=24, pady=(8, 8))
        tk.Label(self.root, text='味方の名前で切替 / 回復・かばうは対象を選択 / Enter：行動開始 / Esc：対象選択を戻す',
                 bg=BG, fg=MUTED, font=('Yu Gothic UI', 9)).pack(pady=(0, 12))

    def new_battle(self, initial=False):
        if not initial and self.battle.history and not self.battle.outcome:
            if not messagebox.askyesno('新しい戦闘', '進行中の戦闘を終了しますか？ 履歴は自動保存します。'):
                return
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        if not initial and self.battle.history:
            self.autosave()
        self.battle = Battle()
        self.actor = 0
        self.target_action = None
        self.busy = False
        self.last_events = []
        self.saved_path = None
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.append_log('蒼鱗のガルムが現れた！ 予告を確認し、3人の行動を選ぼう。')
        self.refresh()

    def append_log(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def select_hero(self, index):
        if self.busy or self.battle.outcome:
            return
        if self.target_action:
            self.set_plan(self.target_action, index)
        elif self.battle.heroes[index].hp > 0:
            self.actor = index
            self.refresh()

    def pick(self, slot):
        if self.busy or self.battle.outcome:
            return
        action = self.battle.actions(self.actor)[slot]
        if action in ('heal', 'cover', 'potion', 'revive'):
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
        self.append_log(f'── ROUND {self.battle.round:02d} ──')
        self.last_events = self.battle.resolve()
        self.refresh()
        self.play_event(0)

    def play_event(self, index):
        self.timer = None
        if index < len(self.last_events):
            self.append_log(self.last_events[index])
            self.hint.configure(text=self.last_events[index])
            self.timer = self.root.after(380, lambda: self.play_event(index + 1))
        else:
            self.busy = False
            self.actor = next((i for i, h in enumerate(self.battle.heroes) if h.hp > 0), 0)
            self.refresh()
            if self.battle.outcome:
                self.autosave()

    def refresh(self):
        battle = self.battle
        finished = battle.outcome is not None
        self.command_title.configure(text=f'{battle.heroes[self.actor].name} のコマンド')
        for button, action in zip(self.action_buttons, battle.actions(self.actor)):
            cost = {'power': 3, 'cover': 2, 'heal': 4}.get(action, 0)
            unavailable = battle.heroes[self.actor].mp < cost
            if action == 'potion':
                unavailable |= battle.potions <= sum(a == action for i, (a, _) in battle.plans.items() if i != self.actor)
            if action == 'revive':
                unavailable |= battle.revivals <= sum(a == action for i, (a, _) in battle.plans.items() if i != self.actor)
                unavailable |= not any(h.hp == 0 for h in battle.heroes)
            button.configure(text=LABELS[action] + (f'  {cost}MP' if cost else ''),
                             state='disabled' if self.busy or finished or unavailable else 'normal')
            button.bind('<Enter>', lambda e, a=action: self.show_detail(a))
            button.bind('<Leave>', lambda e: self.default_hint())
        for i, (button, label) in enumerate(self.party_rows):
            hero = battle.heroes[i]
            plan = battle.plans.get(i)
            desc = '戦闘不能' if hero.hp == 0 else '行動を選択'
            if plan:
                desc = LABELS[plan[0]] + (f' → {battle.heroes[plan[1]].name}' if plan[1] is not None else '')
            button.configure(text=('▶ ' if i == self.actor else '') + hero.name,
                             bg='#35528a' if i == self.actor else '#193872',
                             state='disabled' if self.busy or finished else 'normal')
            label.configure(text=f'{hero.role}    HP {hero.hp:3}/{hero.max_hp}    MP {hero.mp:2}/{hero.max_mp}\n{desc}',
                            fg='#e9989f' if hero.hp == 0 else GOLD if hero.hp <= hero.max_hp // 3 else WHITE)
        ready = all(h.hp == 0 or i in battle.plans for i, h in enumerate(battle.heroes))
        self.execute_button.configure(state='normal' if ready and not (self.busy or finished or self.target_action) else 'disabled')
        self.undo_button.configure(state='disabled' if self.busy or finished else 'normal')
        self.intent_label.configure(text=('戦闘終了' if finished else '行動を解決中…' if self.busy
                                         else '敵の予告  ▸  ' + battle.intent_text()))
        self.default_hint()
        self.draw_scene()

    def show_detail(self, action):
        if not self.target_action and not self.busy and not self.battle.outcome:
            self.hint.configure(text=DETAILS[action])

    def default_hint(self):
        if self.busy:
            text = '行動を解決中…'
        elif self.battle.outcome:
            text = '戦闘終了 / 新しい戦闘で再挑戦できます'
        elif self.target_action:
            text = f'{LABELS[self.target_action]}の対象を、右の仲間から選択してください'
        else:
            text = f'ポーション {self.battle.potions} 個 / フェニックスの羽 {self.battle.revivals} 個'
        self.hint.configure(text=text)

    def draw_scene(self):
        if not hasattr(self, 'battle'):
            return
        c = self.scene
        c.delete('all')
        width, height = max(900, c.winfo_width()), max(250, c.winfo_height())
        sx, sy = width / 1068, height / 330

        def rect(x1, y1, x2, y2, color, **kw):
            c.create_rectangle(x1*sx, y1*sy, x2*sx, y2*sy, fill=color, outline='', **kw)

        def text(x, y, value, color=WHITE, size=11, **kw):
            c.create_text(x*sx, y*sy, text=value, fill=color,
                          font=('Yu Gothic UI', size), **kw)

        for n in range(18):
            v = 18 + n
            rect(0, n*12, 1068, (n+1)*12, f'#{v//2:02x}{v:02x}{v+22:02x}')
        # Distant mountains and a tiled stone platform.
        for x, peak, span in [(0, 90, 260), (180, 55, 300), (420, 100, 300), (700, 65, 370)]:
            c.create_polygon(x*sx, 216*sy, (x+span/2)*sx, peak*sy,
                             (x+span)*sx, 216*sy, fill='#1e3043', outline='')
        rect(0, 212, 1068, 330, '#273c46')
        for y in range(214, 330, 23):
            rect(0, y, 1068, y+1, '#3a5158')
            for x in range(-40 if (y//23)%2 else 0, 1068, 110):
                rect(x, y, x+1, y+23, '#354c53')
        text(28, 23, f'ROUND {self.battle.round:02d}', CYAN, 12, anchor='w')
        text(1040, 23, '蒼鳴の遺跡', MUTED, 11, anchor='e')
        c.create_oval(195*sx, 260*sy, 430*sx, 282*sy, fill='#172933', outline='')

        def sprite(rows, x, y, scale, colors):
            for yy, row in enumerate(rows):
                for xx, key in enumerate(row):
                    if key in colors:
                        rect(x+xx*scale, y+yy*scale, x+(xx+1)*scale, y+(yy+1)*scale, colors[key])

        if self.battle.boss_hp:
            sprite(BOSS, 207, 81, 8, dict(k='#0b182b', c='#5694b0', s='#9bc8cf',
                                        w='#fff6d3', y='#e9a14d', l='#354e73'))
        text(310, 47, '蒼鱗のガルム', WHITE, 15)
        rect(205, 63, 415, 69, '#0b1424')
        rect(205, 63, 205+210*self.battle.boss_hp/self.battle.boss_max_hp, 69, '#74c4cc')
        text(310, 302, f'HP {self.battle.boss_hp} / {self.battle.boss_max_hp}', MUTED, 10)
        for i, hero in enumerate(self.battle.heroes):
            x, y = 745+i*65, 86+i*58
            c.create_oval((x-10)*sx, (y+59)*sy, (x+76)*sx, (y+70)*sy, fill='#172933', outline='')
            color = ['#759bd5', '#ac91d0', '#d9d6c7'][i] if hero.hp else '#56606b'
            if i == self.actor and not self.battle.outcome and not self.busy:
                text(x-18, y+32, '▶', GOLD, 17)
            sprite(HERO, x, y, 4, dict(h='#e6bf75' if i != 2 else '#d2dce8',
                                      s='#efcfb1', a=color, b='#344766', d='#192333'))
            if i == 0:
                rect(x+2, y+24, x+5, y+55, '#d0e2ed')
                rect(x-3, y+44, x+10, y+47, GOLD)
            elif i == 1:
                rect(x-2, y+27, x+14, y+49, '#bdc9dc')
                rect(x+3, y+30, x+8, y+45, '#7694b2')
            else:
                rect(x, y+14, x+3, y+57, '#ad8a60')
                rect(x-4, y+10, x+7, y+18, CYAN)
            if not hero.hp:
                text(x+30, y+30, 'KO', '#ffb4b4', 17)
            text(x+35, y+77, hero.name, GOLD if hero.hp <= hero.max_hp//3 else WHITE, 10)
            rect(x+1, y+87, x+69, y+91, '#101b2a')
            rect(x+1, y+87, x+1+68*hero.hp/hero.max_hp, y+91,
                 '#dfb461' if hero.hp <= hero.max_hp//3 else '#76cfb2')
        if self.battle.outcome and not self.busy:
            rect(340, 115, 720, 215, '#102764')
            text(530, 148, {'victory': 'VICTORY', 'defeat': 'DEFEAT', 'timeout': 'BATTLE END'}[self.battle.outcome], GOLD, 26)
            text(530, 186, '新しい戦闘から、もう一度挑戦できます', WHITE, 11)

    def write_log(self, path):
        payload = dict(schema_version=1, controller='fixed_cycle_v1', seed=self.battle.seed,
                       saved_at=datetime.now().isoformat(), initial=Battle(self.battle.seed).snapshot(),
                       rounds=self.battle.history, current=self.battle.snapshot())
        Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    def autosave(self):
        try:
            folder = Path(__file__).resolve().parent / 'logs'
            folder.mkdir(exist_ok=True)
            if self.saved_path is None:
                self.saved_path = folder / (datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
            self.write_log(self.saved_path)
            self.append_log(f'戦闘ログを保存しました：{self.saved_path.name}')
        except OSError as exc:
            messagebox.showerror('保存できません', str(exc))

    def export(self):
        path = filedialog.asksaveasfilename(title='戦闘ログを保存', defaultextension='.json',
                                          filetypes=[('JSON', '*.json')])
        if path:
            try:
                self.write_log(path)
                self.hint.configure(text='戦闘ログを保存しました')
            except OSError as exc:
                messagebox.showerror('保存できません', str(exc))

    def close(self):
        if self.battle.history:
            self.autosave()
        self.root.destroy()


if __name__ == '__main__':
    App(tk.Tk()).root.mainloop()
