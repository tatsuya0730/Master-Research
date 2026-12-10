"""Immutable environments and self-contained participant condition bundles."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import uuid

from battle_config import resolve_settings, RULES_VERSION
from q_learning import QTable, settings_id

def environment_identity(settings, boss_kind='dragon', rules_version=RULES_VERSION):
    payload = dict(settings=settings, boss_kind=boss_kind, rules_version=rules_version)
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def validate_environment(record, allow_legacy=False):
    if not isinstance(record, dict) or record.get('schema_version') != 1:
        raise ValueError('対応していない環境ファイルです。')
    allowed_rules = (RULES_VERSION, 'battle_v1_three_heroes_fixed_order') if allow_legacy else (RULES_VERSION,)
    if record.get('rules_version') not in allowed_rules or record.get('boss_kind') != 'dragon':
        raise ValueError('旧ルールの環境です。環境調整で新しい環境を確定してください。')
    if not isinstance(record.get('name'), str) or not record['name'].strip():
        raise ValueError('環境名を入力してください。')
    if type(record.get('version')) is not int or record['version'] < 1:
        raise ValueError('環境のバージョンは1以上の整数で指定してください。')
    settings = resolve_settings(record['settings'])
    if record.get('environment_id') != environment_identity(settings, record['boss_kind'], record['rules_version']):
        raise ValueError('確定した環境の内容が変更されています。別バージョンとして確定してください。')
    result = deepcopy(record)
    result['settings'] = settings
    return result


def load_environment(path, allow_legacy=False):
    return validate_environment(json.loads(Path(path).read_text(encoding='utf-8-sig')), allow_legacy)


def freeze_environment(directory, name, version, settings):
    settings = resolve_settings(settings)
    record = dict(schema_version=1, name=name.strip(), version=version,
                  boss_kind='dragon', rules_version=RULES_VERSION,
                  environment_id=environment_identity(settings), settings=settings,
                  created_at=datetime.now().isoformat())
    record = validate_environment(record)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for path in directory.glob('*.json'):
        existing = load_environment(path, allow_legacy=True)
        if existing['name'] == record['name'] and existing['version'] == version:
            if existing['settings'] == settings:
                return path.resolve(), existing
            raise ValueError('同じ環境名・バージョンが存在します。バージョンを上げて保存してください。')
    path = directory / (uuid.uuid4().hex + '.json')
    with path.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    return path.resolve(), record


def register_condition(directory, name, environment_path, boss_model=None, seed=None):
    if not isinstance(name, str) or not name.strip():
        raise ValueError('条件名を入力してください。')
    environment = load_environment(environment_path)
    seed = environment['settings']['default_seed'] if seed is None else seed
    if type(seed) is not int:
        raise ValueError('実験条件のシードは整数で指定してください。')
    model = QTable.load(boss_model, 'boss', environment['settings']) if boss_model else None
    folder = Path(directory) / uuid.uuid4().hex
    folder.mkdir(parents=True, exist_ok=False)
    try:
        if model:
            shutil.copyfile(boss_model, folder / 'boss_q.json')
            if QTable.load(folder / 'boss_q.json', 'boss', environment['settings']).model_id != model.model_id:
                raise ValueError('モデルが登録中に変更されました。再度登録してください。')
        record = dict(schema_version=1, condition_id=folder.name, name=name.strip(),
                      environment=environment, created_at=datetime.now().isoformat(),
                      seed=seed,
                      controller='q_learning_dragon' if model else 'fixed_cycle_v5_charge',
                      boss_model='boss_q.json' if model else None,
                      model_id=model.model_id if model else None)
        path = folder / 'condition.json'
        with path.open('x', encoding='utf-8') as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
        return path.resolve(), record
    except Exception:
        # Only our newly created bundle is rolled back; never remove existing data.
        for child in folder.iterdir():
            child.unlink()
        folder.rmdir()
        raise


def load_condition(path):
    path = Path(path)
    record = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(record, dict) or record.get('schema_version') != 1:
        raise ValueError('対応していない実験条件です。')
    validate_environment(record['environment'])
    if type(record.get('seed')) is not int:
        raise ValueError('実験条件のシードが不正です。')
    if record.get('controller') == 'q_learning_dragon':
        if record.get('boss_model') != 'boss_q.json':
            raise ValueError('条件内のボスモデル指定が不正です。')
        model = QTable.load(path.parent / 'boss_q.json', 'boss', record['environment']['settings'])
        if model.model_id != record.get('model_id'):
            raise ValueError('登録時のボスモデルと一致しません。')
    elif (record.get('controller') != 'fixed_cycle_v5_charge' or
          record.get('boss_model') is not None or record.get('model_id') is not None):
        raise ValueError('対応していない行動モデルです。')
    return record


def condition_factory(path):
    from dragon_ai import FixedCycleAI
    from rl_dragon import checkpoint_factory
    record = load_condition(path)
    settings = deepcopy(record['environment']['settings'])
    factory = (checkpoint_factory(Path(path).parent / 'boss_q.json', settings)
               if record['boss_model'] else FixedCycleAI)
    return record, settings, factory
