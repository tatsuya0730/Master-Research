"""Persistent experiment launcher. Worker threads never touch Tk widgets."""
from copy import deepcopy
from datetime import datetime
import json
import gc
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from auto_battle import evaluate, ExperimentCancelled
from battle_config import load_settings
from dragon_ai import FixedCycleAI
from ui_controls import CutEdgeButton
from launcher_settings import (PREFERENCES_PATH, default_preferences, load_preferences,
                               save_preferences, validate_preferences, effective_battle_settings)

from ui_theme import BG, PANEL, WHITE, MUTED, GOLD, CYAN, BORDER, INPUT, BUTTON, ACTIVE, BODY_FONT, TITLE_FONT, NUMBER_FONT, center_window
POLICY_NAMES = {'random': 'ランダム', 'rule': 'ルールベース', 'q_learning': 'Q学習'}


class Toggle(tk.Canvas):
    """Keyboard accessible pill switch, based on the supplied visual reference."""
    def __init__(self, parent, variable, command=None, enabled=True):
        super().__init__(parent, width=68, height=32, bg=PANEL, bd=0,
                         highlightthickness=1, highlightbackground=PANEL,
                         highlightcolor=GOLD, takefocus=enabled,
                         cursor='hand2' if enabled else 'arrow')
        self.variable, self.command, self.enabled = variable, command, enabled
        self.trace = variable.trace_add('write', lambda *args: self.draw())
        self.bind('<Button-1>', self.flip)
        self.bind('<space>', self.flip)
        self.bind('<Return>', self.flip)
        self.draw()

    def draw(self):
        self.delete('all')
        active = self.variable.get()
        color = '#24578e' if active else '#0b1730'
        outline = CYAN if active else '#526b95'
        if not self.enabled:
            color, outline = '#10203b', '#405373'
        self.create_oval(2, 3, 30, 29, fill=color, outline=outline, width=1)
        self.create_oval(36, 3, 64, 29, fill=color, outline=outline, width=1)
        self.create_rectangle(16, 3, 50, 29, fill=color, outline='')
        self.create_line(16, 3, 50, 3, fill=outline, width=1)
        self.create_line(16, 29, 50, 29, fill=outline, width=1)
        self.create_text(22 if active else 46, 16, text='ON' if active else 'OFF',
                         fill=WHITE if self.enabled else '#647a9c', font=(NUMBER_FONT, 8))
        x = 49 if active else 17
        self.create_oval(x-10, 6, x+10, 26, fill=WHITE if self.enabled else '#4c607f',
                         outline='#c2d4f5' if self.enabled else '#617595', width=1)

    def flip(self, event=None):
        if self.enabled:
            self.focus_set()
            old = self.variable.get()
            self.variable.set(not old)
            if self.command is not None and self.command() is False:
                self.variable.set(old)
        return 'break'

    def destroy(self):
        self.variable.trace_remove('write', self.trace)
        super().destroy()


def experiment_worker(preferences, settings, factory, player_model, folder, events, cancel, environment=None):
    """Only pure battle work and filesystem I/O run here, with a frozen config."""
    try:
        if cancel.is_set():
            raise ExperimentCancelled()
        folder.mkdir(parents=True, exist_ok=False)
        manifest = dict(started_at=datetime.now().isoformat(), launcher=preferences,
                        settings=settings, seed=preferences['seed'],
                        player_model_id=player_model.model_id if player_model else None,
                        ai=factory().metadata(), environment=environment)
        (folder / 'experiment.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        report = evaluate(count=preferences['battles'], seed=preferences['seed'],
                          policies=preferences['policies'], settings=settings,
                          dragon_ai_factory=factory, player_model=player_model,
                          log_dir=folder / 'battles' if preferences['detailed_logs'] else None,
                          on_progress=lambda done, total, policy: events.put(('progress', done, total, policy)),
                          cancel_event=cancel)
        path = folder / 'results.json'
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        events.put(('done', report, str(path)))
    except ExperimentCancelled:
        events.put(('cancelled',))
    except Exception as exc:
        events.put(('error', str(exc)))


class LauncherView:
    def __init__(self, root, preferences_path=PREFERENCES_PATH, battle_app_class=None,
                 overrides=None, custom_factory=None):
        self.root, self.preferences_path = root, Path(preferences_path)
        self.battle_app_class, self.custom_factory = battle_app_class, custom_factory
        self.notice = ''
        try:
            self.preferences = load_preferences(self.preferences_path)
        except (OSError, ValueError, TypeError) as exc:
            self.preferences = default_preferences()
            self.notice = f'保存設定を読み込めませんでした。標準設定で開きました：{exc}'
        if overrides:
            self.preferences.update(deepcopy(overrides))
            self.preferences = validate_preferences(self.preferences)
        self.worker = None
        self.cancel = threading.Event()
        self.events = queue.Queue()
        self.poll_id = None
        self.closing = False
        self.participant_window = None
        self.frame = None
        self.root.title('紅竜の砦 — 実験ランチャー')
        self.root.geometry('1040x820')
        self.root.minsize(860, 700)
        center_window(self.root, 1040, 820)
        self.root.configure(bg=BG)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.styles()
        self.show_title()

    def styles(self):
        style = ttk.Style(self.root)
        if style.theme_use() != 'clam':
            style.theme_use('clam')
        style.configure('Experiment.Horizontal.TProgressbar', troughcolor=INPUT,
                        background=CYAN, bordercolor=BORDER, lightcolor=CYAN, darkcolor='#4a9fbc')
        style.configure('Experiment.TCombobox', fieldbackground=INPUT, foreground=WHITE,
                        background=BUTTON, padding=5)
        style.map('Experiment.TCombobox', fieldbackground=[('readonly', INPUT)],
                  foreground=[('readonly', WHITE)], selectbackground=[('readonly', ACTIVE)],
                  selectforeground=[('readonly', WHITE)])
        style.configure('Experiment.Vertical.TScrollbar', background=BUTTON, troughcolor=INPUT,
                        bordercolor=PANEL, arrowcolor=MUTED, lightcolor=BUTTON, darkcolor=BUTTON)

    def button(self, parent, text, command, primary=False, **kwargs):
        return CutEdgeButton(parent, text=text, command=command, primary=primary, **kwargs)

    def label(self, parent, text='', size=11, color=WHITE, **kwargs):
        return tk.Label(parent, text=text, font=(BODY_FONT, size), bg=PANEL, fg=color, **kwargs)

    def shell(self, title, subtitle):
        if self.frame is not None:
            self.frame.destroy()
        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(fill='both', expand=True, padx=24, pady=22)
        border = tk.Frame(self.frame, bg=BORDER, padx=2, pady=2)
        border.pack(fill='both', expand=True)
        inset = tk.Frame(border, bg=BG, padx=2, pady=2)
        inset.pack(fill='both', expand=True)
        body = tk.Frame(inset, bg=PANEL, padx=28, pady=22)
        body.pack(fill='both', expand=True)
        captions = dict(title='RPG BATTLE LAB', settings='CONFIGURATION', progress='AUTO BATTLE', result='RESULT')
        caption = self.label(body, captions.get(self.page, 'RPG BATTLE LAB'), 10, CYAN)
        caption.configure(font=(NUMBER_FONT, 10))
        caption.pack(anchor='w', pady=(0, 8))
        heading = self.label(body, title, 24)
        heading.configure(font=(TITLE_FONT, 24))
        heading.pack(anchor='w')
        self.label(body, subtitle, 10, MUTED).pack(anchor='w', pady=(7, 15))
        tk.Frame(body, bg='#426193', height=1).pack(fill='x', pady=(0, 18))
        return body

    def save(self, candidate=None):
        try:
            candidate = validate_preferences(candidate if candidate is not None else self.preferences)
            save_preferences(candidate, self.preferences_path)
            self.preferences = candidate
            return True
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror('設定を保存できません', str(exc), parent=self.root)
            return False



    def section(self, parent, text):
        return tk.Label(parent, text='  ' + text, bg=BUTTON, fg=CYAN,
                        font=(TITLE_FONT, 11), anchor='w', padx=8, pady=7)


    def toggle_row(self, parent, text, key, enabled=True, note='', value=None):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=5)
        variable = tk.BooleanVar(self.root, value=self.preferences.get(key, False) if value is None else value)
        self.vars[key] = variable
        def changed():
            if not self.autosave_form():
                return False
            if hasattr(self, 'on_toggle_saved'):
                self.on_toggle_saved(key)
            return True
        Toggle(row, variable, changed, enabled=enabled).pack(side='left', padx=(0, 12))
        self.label(row, text, 11, WHITE if enabled else MUTED).pack(side='left')
        if note:
            self.label(row, note, 10, MUTED).pack(side='right', padx=12)

    def number_row(self, parent, text, key, value, minimum, maximum):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=5)
        self.label(row, text).pack(side='left', padx=(4, 12))
        variable = tk.StringVar(self.root, value=str(value))
        self.vars[key] = variable
        field = tk.Spinbox(row, from_=minimum, to=maximum, textvariable=variable, width=12,
                           increment=.001 if key == 'reward_step_penalty' else .01 if key in ('train_alpha', 'train_gamma') else .1 if key.startswith(('reward_', 'weight_')) else 1,
                           font=(NUMBER_FONT, 11), bg=INPUT, fg=WHITE, relief='solid', bd=1,
                           buttonbackground=BUTTON, insertbackground=WHITE, highlightthickness=1, highlightbackground=BORDER, command=self.autosave_form)
        field.pack(side='right', padx=8)
        self.fields[key] = field
        field.bind('<FocusOut>', lambda e: self.autosave_form(silent=True))
        field.bind('<Return>', lambda e: self.autosave_form())

    def path_row(self, parent, text, key, directory=False):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=6)
        self.label(row, text, 10).pack(anchor='w')
        line = tk.Frame(row, bg=PANEL)
        line.pack(fill='x', pady=4)
        variable = tk.StringVar(self.root, value=self.preferences[key])
        self.vars[key] = variable
        entry = tk.Entry(line, textvariable=variable, bg=INPUT, fg=WHITE, insertbackground=WHITE, font=(BODY_FONT, 10), relief='solid', bd=1)
        entry.pack(side='left', fill='x', expand=True, ipady=6)
        entry.bind('<FocusOut>', lambda e: self.autosave_form(silent=True))
        entry.bind('<Return>', lambda e: self.autosave_form())
        def browse():
            path = (filedialog.askdirectory(parent=self.root) if directory else
                    filedialog.askopenfilename(parent=self.root, filetypes=[('JSON', '*.json')]))
            if path:
                variable.set(path)
                self.autosave_form()
        self.button(line, '参照', browse).pack(side='right', padx=(8, 0))


    def autosave_form(self, silent=False):
        if self.page != 'settings':
            return True
        try:
            candidate = self.form_preferences()
            save_preferences(candidate, self.preferences_path)
            self.preferences = candidate
            self.save_hint.configure(text='保存済み', fg=MUTED)
            return True
        except (OSError, ValueError, TypeError) as exc:
            self.save_hint.configure(text='未保存：入力を確認', fg='#ff9b8c')
            if not silent:
                messagebox.showerror('設定を保存できません', str(exc), parent=self.root)
            return False

    def finish_settings(self):
        if self.autosave_form():
            self.show_title()

    def import_battle(self):
        if not self.autosave_form():
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=[('JSON', '*.json')])
        if path:
            try:
                settings = load_settings(path)
                candidate = deepcopy(self.preferences)
                candidate['battle'] = settings
                candidate['seed'] = settings['default_seed']
                if self.save(candidate):
                    self.show_settings()
            except (ValueError, OSError) as exc:
                messagebox.showerror('読み込めません', str(exc), parent=self.root)



    def start_participant(self, settings, factory):
        if self.battle_app_class is None:
            from main import App
            self.battle_app_class = App
        window = tk.Toplevel(self.root)
        try:
            self.participant_app = self.battle_app_class(window, settings=settings,
                dragon_ai_factory=factory,
                seed=self.active_condition['seed'] if self.preferences['mode'] == 'participant' else self.preferences['seed'],
                on_exit=self.participant_closed,
                record_logs=self.preferences['record_battles'],
                experiment_metadata=dict(mode='participant' if self.preferences['mode'] == 'participant' else 'balance_test',
                                         boss_kind='dragon', settings=deepcopy(settings),
                                         condition=deepcopy(self.active_condition) if self.preferences['mode'] == 'participant' else None,
                                         participant_id=self.participant_id if self.preferences['mode'] == 'participant' else None))
        except Exception:
            window.destroy()
            raise
        self.participant_window = window
        self.root.withdraw()

    def participant_closed(self):
        self.participant_window = None
        if not self.closing:
            self.root.deiconify()
            self.show_title()

    def begin_progress(self, total, title, subtitle):
        self.page = 'progress'
        self.cancel.clear()
        self.events = queue.Queue()
        self.completed = 0
        self.total = total
        self.started = time.monotonic()
        self.output_folder = Path(self.preferences['output_dir']) / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        body = self.shell(title, subtitle)
        content = tk.Frame(body, bg=PANEL)
        content.pack(fill='both', expand=True, padx=80, pady=65)
        self.spinner = self.label(content, 'RUNNING', 11, CYAN)
        self.spinner.pack(pady=(10, 16))
        self.progress_text = self.label(content, '0.0 %', 40)
        self.progress_text.pack(pady=(0, 16))
        self.progress_value = tk.DoubleVar(self.root, value=0)
        ttk.Progressbar(content, maximum=self.total, variable=self.progress_value,
                        style='Experiment.Horizontal.TProgressbar').pack(fill='x', ipady=10)
        self.counter_text = self.label(content, f'0 / {self.total} 戦', 14)
        self.counter_text.pack(pady=(22, 8))
        self.speed_text = self.label(content, '進行速度を計測しています…', 11, MUTED)
        self.speed_text.pack()
        self.policy_text = self.label(content, '', 11, MUTED)
        self.policy_text.pack(pady=12)
        self.cancel_button = self.button(content, '実験を中止', self.cancel_auto)
        self.cancel_button.pack(pady=(28, 0))

    def start_auto(self, settings, factory, player_model, count=None, environment=None):
        execution = deepcopy(self.preferences)
        execution['battles'] = self.preferences['battles'] if count is None else count
        self.begin_progress(execution['battles'] * len(execution['policies']), '評価対戦を実行中',
                            'モデルを更新せず、共通の戦闘環境で対戦しています。')
        self.worker = threading.Thread(target=experiment_worker,
            args=(execution, deepcopy(settings), factory, player_model,
                  self.output_folder, self.events, self.cancel, environment), daemon=True)
        # Dispose cycles from destroyed Tk pages on the UI thread, before starting
        # a worker that could otherwise trigger Tk finalizers during collection.
        gc.collect()
        self.worker.start()
        self.poll_id = self.root.after(80, self.poll_worker)

    def poll_worker(self):
        self.poll_id = None
        terminal = None
        latest_progress = None
        # Coalesce fast worker updates. Updating Tk for every battle can starve
        # its event loop, preventing repainting, cancellation and navigation.
        for _ in range(512):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == 'progress':
                latest_progress = event
            else:
                terminal = event
        if latest_progress is not None:
            _, self.completed, self.total, policy = latest_progress
            self.progress_value.set(self.completed)
            self.policy_text.configure(text=POLICY_NAMES[policy] + 'プレイヤーを評価中' if policy in POLICY_NAMES else policy)
        elapsed = max(.001, time.monotonic() - self.started)
        self.progress_text.configure(text=f'{100*self.completed/self.total:.1f} %')
        self.counter_text.configure(text=f'{self.completed:,} / {self.total:,} 戦')
        speed = self.completed / elapsed
        remaining = (self.total - self.completed) / speed if speed else None
        self.speed_text.configure(text=f'{speed:.1f} 戦/秒  ／  経過 {elapsed:.1f}秒' +
                                  (f'  ／  残り約 {remaining:.1f}秒' if remaining is not None else ''))
        self.spinner.configure(text='RUNNING' + '.' * (int(elapsed * 3) % 4))
        if terminal:
            self.worker = None
            if self.closing:
                self.root.destroy()
            elif terminal[0] == 'done':
                self.show_result(terminal[1], terminal[2])
            elif terminal[0] == 'trained':
                self.on_training_complete(terminal[1], terminal[2])
            elif terminal[0] == 'cancelled':
                self.notice = f'実験を中止しました（{self.completed} / {self.total}戦完了）。完了結果としての集計は保存していません。'
                self.show_title()
            else:
                self.notice = '実験はエラーで停止しました。'
                self.show_title()
                messagebox.showerror('実験を実行できません', terminal[1], parent=self.root)
        else:
            self.poll_id = self.root.after(80, self.poll_worker)

    def cancel_auto(self):
        self.cancel.set()
        self.cancel_button.configure(text='中止しています…', state='disabled')

    def show_result(self, report, path):
        self.page = 'result'
        self.last_report, self.last_result_path = report, path
        body = self.shell('実験完了', f'{self.total:,}戦の自動対戦が完了しました。')
        table = tk.Frame(body, bg=PANEL)
        table.pack(fill='x', pady=28)
        for col, label in enumerate(('プレイヤー', '勝率', '平均HP差', '接戦終了率')):
            self.label(table, label, 11, MUTED).grid(row=0, column=col, padx=20, pady=12, sticky='w')
            table.columnconfigure(col, weight=1, uniform='results', minsize=170)
        for row, (policy, result) in enumerate(report['results'].items(), start=1):
            values = (POLICY_NAMES[policy], f"{result['win_rate']:.1%}",
                      f"{result['mean_hp_gap']:.3f}", f"{result['close_finish_rate']:.1%}")
            for col, value in enumerate(values):
                self.label(table, value, 13).grid(row=row, column=col, padx=20, pady=17, sticky='w')
        self.label(body, '結果の保存先', 10, MUTED).pack(anchor='w', pady=(24, 4))
        entry = tk.Entry(body, readonlybackground=INPUT, fg=WHITE, font=(BODY_FONT, 10))
        entry.insert(0, path)
        entry.configure(state='readonly')
        entry.pack(fill='x', ipady=8)
        self.label(body, '実験条件は experiment.json、対戦結果は results.json に保存しました。',
                   10, MUTED).pack(anchor='w', pady=10)
        self.button(body, 'タイトルへ戻る', self.show_title, primary=True).pack(side='bottom', pady=20)

    def close(self):
        if self.worker is not None:
            self.closing = True
            self.cancel_auto()
            return
        if self.page == 'settings':
            if not self.autosave_form():
                return
        self.closing = True
        if self.participant_window is not None:
            self.participant_app.close()
        self.root.destroy()


from workflow_screens import WorkflowScreens


class ExperimentLauncher(WorkflowScreens, LauncherView):
    """Shared presentation with stage-specific workflow and immutable records."""


def launch(battle_app_class=None):
    import argparse
    from auto_battle import load_ai_factory
    parser = argparse.ArgumentParser(description='RPG experiment launcher')
    parser.add_argument('--config', help='Shared battle settings JSON')
    parser.add_argument('--seed', type=int)
    parser.add_argument('--dragon-ai', help='Optional module:ClassName policy override')
    parser.add_argument('--boss-model', help='Frozen learned boss checkpoint')
    parser.add_argument('--participant-only', action='store_true', help='Show only the participant screen')
    parser.add_argument('--condition', help='Registered condition.json for participant play')
    args = parser.parse_args()
    try:
        overrides = {}
        if args.config:
            overrides['battle'] = load_settings(args.config)
        if args.seed is not None:
            overrides['seed'] = args.seed
        elif args.config:
            overrides['seed'] = overrides['battle']['default_seed']
        if args.boss_model:
            overrides.update(learned_boss=True, boss_model=str(Path(args.boss_model).resolve()))
        factory = load_ai_factory(args.dragon_ai) if args.dragon_ai else None
        root = tk.Tk()
        ExperimentLauncher(root, battle_app_class=battle_app_class, overrides=overrides, custom_factory=factory,
                           participant_only=args.participant_only, condition_path=args.condition)
        root.mainloop()
    except (ValueError, OSError, ImportError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    launch()
