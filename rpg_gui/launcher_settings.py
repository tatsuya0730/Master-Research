"""Persist launcher preferences separately from the shared battle configuration."""
from copy import deepcopy
import json
from pathlib import Path
import os
import tempfile

from battle_config import resolve_settings, RULES_VERSION

BASE = Path(__file__).resolve().parent
PREFERENCES_PATH = BASE / 'user_settings.json'


def default_preferences():
    from train_rl import DEFAULT_TRAINING
    return dict(schema_version=2, mode='balance', boss_kind='dragon',
                rules_version=RULES_VERSION,
                battle=resolve_settings(), ether_enabled=True, revive_enabled=True,
                speed_enabled=False, bard_enabled=False, learned_boss=False,
                boss_model='', player_model='', policies=['random', 'rule'],
                player_models={},
                battles=100, seed=42, detailed_logs=False,
                record_battles=True,
                output_dir=str(BASE.parent / 'out' / 'rpg_gui' / 'experiments'),
                environment_name='', environment_version=1,
                environment_paths=[], selected_environment='',
                condition_name='条件A', condition_paths=[], selected_condition='',
                training=deepcopy(DEFAULT_TRAINING))


def validate_preferences(data):
    if not isinstance(data, dict):
        raise ValueError('設定はJSONオブジェクトで指定してください。')
    result = default_preferences()
    if set(data) - set(result):
        raise ValueError('対応していない設定項目があります。')
    result.update(deepcopy(data))
    if result['schema_version'] == 1:
        result['schema_version'] = 2
        result['mode'] = 'balance' if result['mode'] == 'auto' else result['mode']
    if result['schema_version'] != 2:
        raise ValueError('対応していない設定ファイルの形式です。')
    if result['mode'] not in ('balance', 'learning', 'participant') or result['boss_kind'] != 'dragon':
        raise ValueError('対応していないモードまたはボスです。')
    for key in ('ether_enabled', 'revive_enabled', 'speed_enabled', 'bard_enabled',
                'learned_boss', 'detailed_logs', 'record_battles'):
        if type(result[key]) is not bool:
            raise ValueError(f'{key} はオン・オフで指定してください。')
    if result['speed_enabled'] or result['bard_enabled']:
        raise ValueError('素早さ・吟遊詩人は現在準備中です。')
    for key in ('boss_model', 'player_model', 'output_dir'):
        if not isinstance(result[key], str):
            raise ValueError(f'{key} は文字列で指定してください。')
    if not result['output_dir'].strip():
        raise ValueError('結果の保存先を指定してください。')
    if type(result['battles']) is not int or not 1 <= result['battles'] <= 1000000:
        raise ValueError('対戦数は1〜1,000,000の整数で指定してください。')
    if type(result['seed']) is not int:
        raise ValueError('シードは整数で指定してください。')
    for key in ('environment_name', 'condition_name', 'selected_environment', 'selected_condition'):
        if not isinstance(result[key], str):
            raise ValueError(f'{key} は文字列で指定してください。')
    if type(result['environment_version']) is not int or result['environment_version'] < 1:
        raise ValueError('環境のバージョンは1以上の整数で指定してください。')
    for key in ('environment_paths', 'condition_paths'):
        if not isinstance(result[key], list) or any(not isinstance(p, str) for p in result[key]):
            raise ValueError(f'{key} の指定が不正です。')
    if not isinstance(result['player_models'], dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in result['player_models'].items()):
        raise ValueError('保存済みプレイヤーモデルの一覧が不正です。')
    from train_rl import training_settings
    result['training'] = training_settings(result['training'])
    if (not isinstance(result['policies'], list) or not result['policies'] or
            len(set(result['policies'])) != len(result['policies']) or
            any(p not in ('random', 'rule', 'q_learning') for p in result['policies'])):
        raise ValueError('プレイヤーを1種類以上選択してください。')
    result['battle'] = resolve_settings(result['battle'])
    if data and data.get('rules_version') != RULES_VERSION:
        # Drafts migrate; frozen environments and saved checkpoints remain untouched.
        result['battle']['guard_divisor'] = max(4, result['battle']['guard_divisor'])
        result.update(rules_version=RULES_VERSION, mode='balance',
                      selected_environment='', learned_boss=False)
    return result


def load_preferences(path=PREFERENCES_PATH):
    path = Path(path)
    if not path.exists():
        return default_preferences()
    return validate_preferences(json.loads(path.read_text(encoding='utf-8-sig')))


def save_preferences(data, path=PREFERENCES_PATH):
    data = validate_preferences(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
            name = stream.name
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(name, path)
    finally:
        if name and Path(name).exists():
            Path(name).unlink()


def effective_battle_settings(preferences):
    data = validate_preferences(preferences)
    settings = deepcopy(data['battle'])
    if not data['ether_enabled']:
        settings['initial_items']['ether'] = 0
    if not data['revive_enabled']:
        settings['initial_items']['revive'] = 0
    return resolve_settings(settings)
