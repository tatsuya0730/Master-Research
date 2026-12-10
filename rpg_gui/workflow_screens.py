"""Three-stage screens; battle rules remain shared with the headless engine."""
from copy import deepcopy
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import threading
import queue
import time
import gc
from datetime import datetime

from ui_theme import PANEL, INPUT, WHITE, MUTED, BODY_FONT
from launcher_settings import effective_battle_settings, validate_preferences
from experiment_registry import (freeze_environment, load_environment, register_condition,
                                 load_condition, condition_factory, environment_identity)
from dragon_ai import FixedCycleAI
from train_rl import training_settings
from player_models import find_player_model
from q_learning import settings_id

NAMES = {'random': 'ランダム', 'rule': 'ルールベース', 'q_learning': 'Q学習'}


class WorkflowScreens:
    def __init__(self, *args, participant_only=False, condition_path=None, **kwargs):
        self.participant_only = participant_only
        self.participant_id = ''
        if condition_path:
            load_condition(condition_path)
            overrides = deepcopy(kwargs.get('overrides') or {})
            overrides.update(selected_condition=str(Path(condition_path).resolve()), mode='participant')
            kwargs['overrides'] = overrides
        if participant_only and not condition_path:
            raise ValueError('被験者専用起動には --condition で登録済み条件を指定してください。')
        super().__init__(*args, **kwargs)

    @property
    def library(self):
        return self.preferences_path.parent / 'experiment_library'

    def switch_mode(self, mode):
        if self.participant_only:
            return
        candidate = deepcopy(self.preferences)
        candidate['mode'] = mode
        if self.save(candidate):
            self.show_title()

    def selected_environment(self):
        path = self.preferences['selected_environment']
        if not path:
            raise ValueError('先に「環境調整」で環境を確定するか、確定済み環境を読み込んでください。')
        return load_environment(path)

    def environment_label(self, record):
        settings = record['settings']
        stamp = record.get('created_at', '')
        date = (stamp[5:10].replace('-', '/') + ' ' + stamp[11:16]).strip() if stamp else ''
        return (f"{date}｜{settings['boss_name']} HP{settings['boss_hp']}｜"
                f"MP薬{settings['initial_items']['ether']}・復活{settings['initial_items']['revive']}｜防御1/{settings['guard_divisor']}")

    def automatic_environment_name(self, settings):
        return (f"{datetime.now():%Y-%m-%d %H:%M} {settings['boss_name']} HP{settings['boss_hp']} "
                f"MP薬{settings['initial_items']['ether']} 復活{settings['initial_items']['revive']} 防御1/{settings['guard_divisor']}")

    def reusable_player(self, environment):
        path, model = find_player_model(environment['settings'],
            candidates=(self.preferences['player_model'],
                        self.preferences['player_models'].get(environment['environment_id'], '')),
            directories=(self.preferences['output_dir'], self.library / 'models'))
        if path:
            self.preferences['player_model'] = str(path)
            self.preferences['player_models'][environment['environment_id']] = str(path)
        return path, model

    def preparation_status(self):
        try:
            environment = self.selected_environment()
            if environment['settings'] != effective_battle_settings(self.preferences):
                return None, None, '変更した環境を確定してから、モデルを準備してください。'
            path, model = self.reusable_player(environment)
            if path:
                return environment, model, f"プレイヤー：準備済み（{model.training.get('episodes', 0):,}戦時点のモデルを再利用）"
            return environment, None, 'プレイヤー：この環境に対応するモデルはありません。'
        except (ValueError, OSError, KeyError):
            return None, None, '環境を確定すると、対応モデルの確認・作成ができます。'

    def select_record(self, parent, kind):
        paths_key, selected_key = ('environment_paths', 'selected_environment') if kind == 'environment' else ('condition_paths', 'selected_condition')
        loader = load_environment if kind == 'environment' else load_condition
        paths, labels = [], []
        for path in self.preferences[paths_key]:
            try:
                record = loader(path)
                label = self.environment_label(record) if kind == 'environment' else record['name']
                paths.append(path)
                labels.append(label)
            except (OSError, ValueError, KeyError, TypeError):
                continue
        self.label(parent, '確定済み環境' if kind == 'environment' else '実験者：登録済み条件を選択', 10, MUTED).pack(anchor='w', pady=(10, 4))
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=(0, 10))
        combo = ttk.Combobox(row, values=labels, state='readonly', style='Experiment.TCombobox')
        combo.pack(side='left', fill='x', expand=True, ipady=4)
        if self.preferences[selected_key] in paths:
            combo.current(paths.index(self.preferences[selected_key]))
        def changed(event=None):
            index = combo.current()
            if index >= 0:
                candidate = deepcopy(self.preferences)
                candidate[selected_key] = paths[index]
                if self.save(candidate):
                    self.show_title()
        combo.bind('<<ComboboxSelected>>', changed)
        self.button(row, '読み込む', lambda: self.import_record(kind)).pack(side='right', padx=(8, 0))

    def import_record(self, kind):
        if self.participant_only:
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=[('JSON', '*.json')])
        if not path:
            return
        try:
            (load_environment if kind == 'environment' else load_condition)(path)
            paths_key, selected_key = ('environment_paths', 'selected_environment') if kind == 'environment' else ('condition_paths', 'selected_condition')
            candidate = deepcopy(self.preferences)
            resolved = str(Path(path).resolve())
            if resolved not in candidate[paths_key]:
                candidate[paths_key].append(resolved)
            candidate[selected_key] = resolved
            if self.save(candidate):
                self.show_title()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            messagebox.showerror('読み込めません', str(exc), parent=self.root)

    def show_title(self):
        self.page = 'title'
        mode = self.preferences['mode']
        body = self.shell('ボス戦対戦環境', '環境を決める → ボスを育てる → 人間に評価してもらう')
        content = tk.Frame(body, bg=PANEL)
        content.pack(fill='both', expand=True, padx=55)
        if not self.participant_only:
            for key, title in (('balance', '①  環境調整'), ('learning', '②  ボス学習'), ('participant', '③  被験者実験')):
                button = self.button(content, ('▶  ' if mode == key else '     ') + title,
                                     lambda m=key: self.switch_mode(m), primary=mode == key)
                button.configure(pady=7)
                button.pack(fill='x', pady=3)
        self.section(content, {'balance': '編集中の環境', 'learning': '確定済み環境を使用・戦闘設定は編集不可',
                               'participant': '環境とボスを選んでプレイ・学習なし'}[mode]).pack(fill='x', pady=(16, 7))
        if mode == 'balance':
            settings = effective_battle_settings(self.preferences)
            self.summary(content, settings, '編集中：' + self.automatic_environment_name(settings))
            actions = [('環境を調整', self.show_settings), ('自動対戦で確認', self.start),
                       ('この環境を確定', self.confirm_environment)]
            if 'q_learning' in self.preferences['policies']:
                environment, model, status = self.preparation_status()
                self.label(content, status, 10, MUTED).pack(anchor='w', pady=6)
                if environment and model is None:
                    actions.append(('プレイヤーモデルを作成', lambda: self.start_training('player')))
        elif mode == 'learning':
            self.select_record(content, 'environment')
            try:
                environment = self.selected_environment()
                self.summary(content, environment['settings'], self.environment_label(environment))
            except (ValueError, OSError, KeyError) as exc:
                self.label(content, str(exc), 10, MUTED, wraplength=740).pack(anchor='w')
            actions = [('学習設定', self.show_settings), ('学習開始', lambda: self.start_training('boss'))]
            if 'q_learning' in self.preferences['policies']:
                try:
                    path, model = self.reusable_player(self.selected_environment())
                    self.label(content, 'プレイヤー：準備済み' if path else 'プレイヤー未準備：①環境調整で作成してください。',
                               10, MUTED).pack(anchor='w', pady=5)
                except (ValueError, OSError, KeyError):
                    pass
        else:
            if self.participant_only:
                condition = load_condition(self.preferences['selected_condition'])
                self.summary(content, condition['environment']['settings'], condition['name'])
            else:
                self.select_record(content, 'environment')
                self.participant_boss_controls(content)
            self.record_var = tk.BooleanVar(self.root, value=self.preferences['record_battles'])
            from experiment_launcher import Toggle
            row = tk.Frame(content, bg=PANEL)
            row.pack(fill='x', pady=12)
            def record_changed():
                candidate = deepcopy(self.preferences)
                candidate['record_battles'] = self.record_var.get()
                return self.save(candidate)
            Toggle(row, self.record_var, record_changed).pack(side='left', padx=(0, 10))
            self.label(row, '対戦記録を保存する', 11).pack(side='left')
            actions = [('戦闘開始', self.start)]
        buttons = tk.Frame(content, bg=PANEL)
        buttons.pack(fill='x', pady=(12, 0))
        for index, (label, command) in enumerate(actions):
            button = self.button(buttons, label, command,
                                 primary=label in ('自動対戦で確認', '学習開始', '戦闘開始'))
            button.configure(pady=8)
            button.grid(row=index // 2, column=index % 2, sticky='ew', padx=4, pady=5)
            if index == 0:
                self.settings_button = button
        buttons.columnconfigure((0, 1), weight=1)
        self.label(body, self.notice or '設定は自動保存。確定済み環境は上書きせず、新しいバージョンとして管理します。',
                   10, MUTED, wraplength=850).pack(side='bottom', pady=(12, 0))

    def summary(self, parent, settings, caption):
        self.label(parent, caption, 10, MUTED).pack(anchor='w', pady=(0, 5))
        self.label(parent, f"{settings['boss_name']}  HP {settings['boss_hp']}  ／  味方3人・素早さなし\n"
                   f"MP回復薬 {settings['initial_items']['ether']}個・復活薬 {settings['initial_items']['revive']}個"
                   f"  ／  最大{settings['max_rounds']}ラウンド", 11, justify='left').pack(anchor='w')

    def form_shell(self, title, subtitle, kind):
        self.settings_kind = kind
        self.page = 'settings'
        body = self.shell(title, subtitle)
        footer = tk.Frame(body, bg=PANEL)
        footer.pack(side='bottom', fill='x', pady=(12, 0))
        self.button(footer, '保存して戻る', self.finish_settings, primary=True).pack(side='right')
        if kind == 'balance':
            self.button(footer, '戦闘設定を読み込む', self.import_battle).pack(side='left')
        self.save_hint = self.label(footer, '保存済み', 9, MUTED)
        self.save_hint.pack(side='left', padx=12)
        view = tk.Frame(body, bg=PANEL)
        view.pack(fill='both', expand=True)
        canvas = tk.Canvas(view, bg=PANEL, highlightthickness=0)
        bar = ttk.Scrollbar(view, orient='vertical', command=canvas.yview, style='Experiment.Vertical.TScrollbar')
        bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        canvas.configure(yscrollcommand=bar.set)
        form = tk.Frame(canvas, bg=PANEL)
        item = canvas.create_window(0, 0, window=form, anchor='nw')
        form.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(item, width=e.width))
        self.vars, self.fields = {}, {}
        self.form_canvas = canvas
        return form

    def bind_form_wheel(self, widget):
        widget.bind('<MouseWheel>', lambda e: self.form_canvas.yview_scroll(-int(e.delta / 120), 'units'), add='+')
        for child in widget.winfo_children():
            self.bind_form_wheel(child)

    def text_row(self, parent, label, key, value):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=6)
        self.label(row, label, 11).pack(side='left')
        variable = tk.StringVar(self.root, value=value)
        self.vars[key] = variable
        entry = tk.Entry(row, textvariable=variable, bg=INPUT, fg=WHITE, insertbackground=WHITE, font=(BODY_FONT, 11))
        entry.pack(side='right', fill='x', expand=True, padx=(18, 0), ipady=5)
        entry.bind('<FocusOut>', lambda e: self.autosave_form(silent=True))
        entry.bind('<Return>', lambda e: self.autosave_form())

    def show_settings(self):
        mode = self.preferences['mode']
        if self.participant_only or mode == 'participant':
            return
        if mode == 'learning':
            self.show_learning_settings()
            return
        form = self.form_shell('環境調整', '戦闘条件を編集し、固定パターンのボスでバランスを確認します。', 'balance')
        p = self.preferences
        self.text_row(form, '環境名（空欄なら日付・主要設定から自動生成）', 'environment_name', p['environment_name'])
        self.number_row(form, '確定時のバージョン', 'environment_version', p['environment_version'], 1, 9999)
        self.section(form, 'ボス・戦闘ルール').pack(fill='x', pady=10)
        self.label(form, '紅翼竜（ドラゴン）／召喚型ボスは準備中', 11, MUTED).pack(anchor='w')
        self.toggle_row(form, '素早さで行動順を決める', 'speed_enabled', enabled=False, note='準備中')
        self.toggle_row(form, '吟遊詩人を追加する', 'bard_enabled', enabled=False, note='準備中')
        self.number_row(form, 'ボスの最大HP', 'boss_hp', p['battle']['boss_hp'], 1, 1000000)
        self.number_row(form, '最大ラウンド数', 'max_rounds', p['battle']['max_rounds'], 1, 10000)
        self.number_row(form, '防御時の被ダメージ（1 / この値）', 'guard_divisor', p['battle']['guard_divisor'], 1, 100)
        self.section(form, 'アイテム').pack(fill='x', pady=10)
        self.toggle_row(form, 'MP回復薬を使用する', 'ether_enabled')
        self.number_row(form, 'MP回復薬の開始個数', 'ether_count', p['battle']['initial_items']['ether'], 0, 999)
        self.toggle_row(form, '復活薬を使用する', 'revive_enabled')
        self.number_row(form, '復活薬の開始個数', 'revive_count', p['battle']['initial_items']['revive'], 0, 999)
        self.section(form, 'バランス確認（学習ではありません）').pack(fill='x', pady=10)
        self.policy_fields(form)
        if 'q_learning' in p['policies']:
            self.number_row(form, 'プレイヤーモデルの学習回数', 'train_player_episodes', p['training']['player_episodes'], 1, 1000000)
        self.number_row(form, '評価対戦数（各プレイヤー）', 'battles', p['battles'], 1, 1000000)
        self.common_fields(form)
        self.bind_form_wheel(form)

    def policy_fields(self, form):
        for policy, name in NAMES.items():
            self.toggle_row(form, name + 'プレイヤー', 'policy_' + policy, value=policy in self.preferences['policies'])
        if 'q_learning' in self.preferences['policies']:
            self.path_row(form, '固定して使用するQ学習プレイヤーモデル', 'player_model')
            self.label(form, 'モデルがなければ、この環境を確定してから①環境調整で作成します。', 10, MUTED).pack(anchor='w')

    def on_toggle_saved(self, key):
        if key == 'policy_q_learning' and self.page == 'settings':
            self.show_settings()

    def participant_boss_controls(self, parent):
        from experiment_launcher import Toggle
        variable = tk.BooleanVar(self.root, value=self.preferences['learned_boss'])
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=8)
        def changed():
            candidate = deepcopy(self.preferences)
            candidate['learned_boss'] = variable.get()
            if self.save(candidate):
                self.show_title()
                return True
            return False
        Toggle(row, variable, changed).pack(side='left', padx=(0, 10))
        self.label(row, '学習済みボスを使用する（オフ：固定パターン）', 11).pack(side='left')
        if self.preferences['learned_boss']:
            line = tk.Frame(parent, bg=PANEL)
            line.pack(fill='x', pady=5)
            path_var = tk.StringVar(self.root, value=self.preferences['boss_model'])
            self.participant_model_var = path_var
            field = tk.Entry(line, textvariable=path_var, readonlybackground=INPUT, fg=WHITE, state='readonly')
            field.pack(side='left', fill='x', expand=True, ipady=6)
            def browse():
                path = filedialog.askopenfilename(parent=self.root, filetypes=[('JSON', '*.json')])
                if path:
                    candidate = deepcopy(self.preferences)
                    candidate['boss_model'] = path
                    if self.save(candidate):
                        self.show_title()
            self.button(line, 'モデルを選択', browse).pack(side='right', padx=(8, 0))

    def common_fields(self, form):
        self.number_row(form, '開始シード', 'seed', self.preferences['seed'], -2147483648, 2147483647)
        self.toggle_row(form, '評価時に各戦闘の詳細ログを保存', 'detailed_logs')
        self.path_row(form, '結果の保存先', 'output_dir', directory=True)

    def show_learning_settings(self):
        try:
            environment = self.selected_environment()
        except (ValueError, OSError, KeyError) as exc:
            messagebox.showerror('環境を選択してください', str(exc), parent=self.root)
            return
        form = self.form_shell('ボス学習の設定', '学習後は自動で成績を確認し、結果を表示します。', 'learning')
        self.summary(form, environment['settings'], self.environment_label(environment) + ' ／ 設定固定')
        t = self.preferences['training']
        if 'q_learning' in self.preferences['policies']:
            self.section(form, '準備済みのQ学習プレイヤーを使用').pack(fill='x', pady=12)
            self.path_row(form, '保存済みプレイヤーモデル（作成は①環境調整）', 'player_model')
        self.section(form, 'ボス学習：以下は全プレイヤー合計の回数').pack(fill='x', pady=12)
        self.number_row(form, 'ボスの学習回数（合計）', 'train_boss_episodes', t['boss_episodes'], 1, 1000000)
        self.label(form, '学習相手：' + '・'.join(NAMES[p] for p in self.preferences['policies']), 11).pack(anchor='w', pady=8)
        self.label(form, 'プレイヤー種類の変更は「環境調整」で行います。', 10, MUTED).pack(anchor='w')
        for policy in self.preferences['policies']:
            name = NAMES[policy]
            self.number_row(form, name + 'の選択割合（相対値）', 'weight_' + policy, t['opponent_weights'][policy], 0, 100)
        self.label(form, '例：2種類をオン・割合を各1 → 合計20,000戦の相手を毎戦50%ずつ選択。', 10, MUTED).pack(anchor='w', pady=8)
        self.section(form, '検証と評価（学習回数とは別）').pack(fill='x', pady=12)
        for key, label in (('checkpoint_every', '何戦ごとに検証するか'), ('validation_battles', '検証対戦数（各相手）'), ('eval_battles', '評価対戦数（各相手）')):
            self.number_row(form, label, 'train_' + key, t[key], 1, 1000000)
        self.section(form, '学習パラメータ・ボス報酬').pack(fill='x', pady=12)
        for key, label in (('alpha', '学習率'), ('gamma', '割引率')):
            self.number_row(form, label, 'train_' + key, t[key], 0, 1)
        for key, label in (('trajectory_weight', 'HP推移の重み'), ('terminal_weight', '終了時HPの重み'), ('timeout_penalty', 'タイムアウト罰則'), ('step_penalty', '1ラウンドの罰則')):
            self.number_row(form, label, 'reward_' + key, t['reward'][key], 0, 100)
        self.common_fields(form)
        self.bind_form_wheel(form)


    def form_preferences(self):
        p = deepcopy(self.preferences)
        for key, variable in self.vars.items():
            value = variable.get()
            if key.startswith('policy_') or key in ('speed_enabled', 'bard_enabled'):
                continue
            if key in ('boss_hp', 'max_rounds', 'guard_divisor'):
                p['battle'][key] = int(value)
            elif key in ('ether_count', 'revive_count'):
                p['battle']['initial_items']['ether' if key == 'ether_count' else 'revive'] = int(value)
            elif key.startswith('train_'):
                field = key[6:]
                p['training'][field] = float(value) if field in ('alpha', 'gamma') else int(value)
            elif key.startswith('weight_'):
                p['training']['opponent_weights'][key[7:]] = float(value)
            elif key.startswith('reward_'):
                p['training']['reward'][key[7:]] = float(value)
            elif key in ('battles', 'seed', 'environment_version'):
                p[key] = int(value)
            else:
                p[key] = value.strip() if isinstance(value, str) else value
        if any('policy_' + key in self.vars for key in NAMES):
            p['policies'] = [key for key in NAMES if self.vars['policy_' + key].get()]
        p['training']['opponent_policies'] = list(p['policies'])
        return validate_preferences(p)

    def confirm_environment(self):
        if self.participant_only or self.preferences['mode'] != 'balance':
            return
        try:
            settings = effective_battle_settings(self.preferences)
            name = self.preferences['environment_name'].strip()
            automatic = not name or name == '標準環境'
            existing = None
            if automatic:
                for candidate in self.preferences['environment_paths']:
                    try:
                        record = load_environment(candidate)
                        if record['settings'] == settings:
                            existing = (Path(candidate).resolve(), record)
                            break
                    except (OSError, ValueError, KeyError):
                        continue
            path, record = existing or freeze_environment(self.library / 'environments',
                self.automatic_environment_name(settings) if automatic else name,
                self.preferences['environment_version'], settings)
            p = deepcopy(self.preferences)
            if str(path) not in p['environment_paths']:
                p['environment_paths'].append(str(path))
            p.update(selected_environment=str(path), mode='balance' if 'q_learning' in p['policies'] else 'learning')
            if self.save(p):
                self.notice = '環境を確定しました：' + self.environment_label(record)
                self.show_title()
        except (ValueError, OSError, KeyError) as exc:
            messagebox.showerror('確定できません', str(exc), parent=self.root)


    def prepare(self):
        from q_learning import QTable
        from rl_dragon import checkpoint_factory
        mode = self.preferences['mode']
        if mode == 'participant':
            if self.participant_only:
                record, settings, factory = condition_factory(self.preferences['selected_condition'])
            else:
                environment = self.selected_environment()
                settings = environment['settings']
                factory = FixedCycleAI
                if self.preferences['learned_boss']:
                    if not self.preferences['boss_model']:
                        raise ValueError('使用するボスモデルを選択してください。')
                    factory = checkpoint_factory(self.preferences['boss_model'], settings)
                record = dict(environment=environment, seed=self.preferences['seed'],
                              controller=factory().metadata(), name=environment['name'])
            self.active_condition = record
            return settings, factory, None
        settings = (effective_battle_settings(self.preferences) if mode == 'balance' else self.selected_environment()['settings'])
        factory = (self.custom_factory or FixedCycleAI) if mode == 'balance' else FixedCycleAI
        if mode == 'learning' and self.preferences['learned_boss']:
            if not self.preferences['boss_model']:
                raise ValueError('評価するボスモデルを指定してください。')
            factory = checkpoint_factory(self.preferences['boss_model'], settings)
        player = None
        if 'q_learning' in self.preferences['policies']:
            path, player = self.reusable_player(dict(settings=settings,
                environment_id=environment_identity(settings)))
            if player is None:
                raise ValueError('この環境のプレイヤーを①環境調整で作成してください。')
        return settings, factory, player

    def start(self):
        if self.preferences['mode'] == 'learning':
            self.start_training('boss')
            return
        try:
            settings, factory, player = self.prepare()
            mode = self.preferences['mode']
            if mode == 'participant':
                description = (f"環境：{self.environment_label(self.active_condition['environment'])}\n"
                               f"ボス：{'学習済みモデル' if factory().metadata()['name'] == 'q_learning_dragon' else '固定パターン'}\n"
                               f"対戦記録：{'保存する' if self.preferences['record_battles'] else '保存しない'}")
            else:
                names = '・'.join(NAMES[p] for p in self.preferences['policies'])
                description = f"相手：固定パターンのボス\nプレイヤー：{names}\n各{self.preferences['battles']:,}戦（合計{self.preferences['battles'] * len(self.preferences['policies']):,}戦）"
            if not messagebox.askyesno('開始確認', description + '\n\n開始しますか？', parent=self.root, default='no'):
                return
            if not self.participant_only and not self.save():
                return
            if mode == 'participant':
                self.start_participant(settings, factory)
            else:
                count = self.preferences['battles'] if mode == 'balance' else self.preferences['training']['eval_battles']
                self.start_auto(settings, factory, player, count=count,
                                environment=None if mode == 'balance' else self.selected_environment())
        except (ValueError, OSError, KeyError, TypeError, ImportError) as exc:
            messagebox.showerror('開始できません', str(exc), parent=self.root)


    def start_training(self, job):
        from q_learning import QTable
        from experiment_jobs import learning_worker
        if self.participant_only or (job == 'boss' and self.preferences['mode'] != 'learning'):
            return
        if job == 'player' and self.preferences['mode'] != 'balance':
            return
        if job == 'player' and 'q_learning' not in self.preferences['policies']:
            return
        try:
            environment = self.selected_environment()
            player = None
            if job == 'player':
                if environment['settings'] != effective_battle_settings(self.preferences):
                    raise ValueError('変更した環境を先に確定してください。')
                path, existing = self.reusable_player(environment)
                if path:
                    self.notice = '対応するプレイヤーモデルが見つかったため、既存モデルを使用します。'
                    self.save()
                    self.show_title()
                    return
            if job == 'boss' and 'q_learning' in self.preferences['policies']:
                _, player = self.reusable_player(environment)
                if player is None:
                    raise ValueError('①環境調整で対応するプレイヤーモデルを準備してください。')
            config = deepcopy(self.preferences['training'])
            config['opponent_policies'] = list(self.preferences['policies'])
            training_settings(config)
            episodes = config['player_episodes' if job == 'player' else 'boss_episodes']
            names = '・'.join(NAMES[p] for p in self.preferences['policies'])
            weights = config['opponent_weights']
            weight_total = sum(weights[p] for p in self.preferences['policies'])
            mix = '、'.join(f"{NAMES[p]} {weights[p]/weight_total:.0%}" for p in self.preferences['policies'])
            description = (f"環境：{self.environment_label(environment)}\n"
                           f"{'プレイヤー' if job == 'player' else 'ボス'}学習：{episodes:,}戦\n" +
                           ('学習相手：固定パターンのボス\n' if job == 'player' else f'学習相手：{mix}\n') +
                           f"学習後の評価：各{config['eval_battles']:,}戦\n\n開始しますか？")
            if not messagebox.askyesno('開始確認', description, parent=self.root, default='no'):
                return
            eval_total = config['eval_battles'] if job == 'player' else config['eval_battles'] * len(self.preferences['policies']) * 2
            self.begin_progress(episodes + eval_total,
                'プレイヤーを学習中' if job == 'player' else 'ボスを学習中',
                '学習 → 自動で成績を確認 → 結果表示。検証・評価・保存まで続けて実行します。')
            self.worker = threading.Thread(target=learning_worker,
                args=(deepcopy(self.preferences), environment, job, player, self.output_folder,
                      self.events, self.cancel), daemon=True)
            gc.collect()
            self.worker.start()
            self.poll_id = self.root.after(80, self.poll_worker)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            messagebox.showerror('学習を開始できません', str(exc), parent=self.root)

    def on_training_complete(self, report, path):
        key = 'player_model' if report['job'] == 'player' else 'boss_model'
        self.preferences[key] = report['model_path']
        if report['job'] == 'player':
            self.preferences['player_models'][report['environment']['environment_id']] = report['model_path']
        if report['job'] == 'boss':
            self.preferences['learned_boss'] = True
        self.save()
        self.last_report, self.last_result_path = report, path
        self.page = 'result'
        body = self.shell('学習・成績確認が完了', 'モデルを固定した評価結果です。次回から保存済みモデルを繰り返し使用できます。')
        self.label(body, f"学習した回数：{report['episodes_attempted']:,}戦\n採用モデル：{report['selected_episode']:,}戦時点\n"
                   f"環境：{report['environment']['name']} v{report['environment']['version']}", 12, justify='left').pack(anchor='w', pady=12)
        table = tk.Frame(body, bg=PANEL)
        table.pack(fill='x', pady=12)
        for col, label in enumerate(('ボス／プレイヤー', 'プレイヤー勝率', '平均HP差', '接戦終了率')):
            self.label(table, label, 10, MUTED).grid(row=0, column=col, sticky='w', padx=8, pady=6)
            table.columnconfigure(col, weight=1, uniform='eval')
        row = 1
        for name, evaluation in report.get('evaluation', {}).items():
            for policy, result in evaluation['results'].items():
                cells = (('固定' if name == 'fixed_cycle' else '学習済み') + '／' + NAMES[policy],
                         f"{result['win_rate']:.0%}", f"{result['mean_hp_gap']:.3f}", f"{result['close_finish_rate']:.0%}")
                for col, value in enumerate(cells):
                    self.label(table, value, 10).grid(row=row, column=col, sticky='w', padx=8, pady=5)
                row += 1
        self.label(body, report['model_path'], 10, MUTED, wraplength=820, justify='left').pack(anchor='w')
        self.button(body, 'モード選択へ戻る', self.show_title, primary=True).pack(side='bottom', pady=20)
