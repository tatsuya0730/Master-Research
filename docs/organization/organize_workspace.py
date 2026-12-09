"""One-time, collision-checked workspace organization (2026-12-09)."""
import ast
import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / 'docs/organization/2026-12-09.json'
if RECORD.exists():
    raise SystemExit('Organization record already exists; refusing to repeat moves.')


def date_of(name):
    match = re.search(r'2026(\d{2})(\d{2})', name)
    if match:
        return '2026-' + match[1] + '-' + match[2]
    if '1013' in name or '2026年10月13日' in name:
        return '2026-10-13'
    return None


mapping = {}
for p in ROOT.iterdir():
    if p.is_file() and (p.name.startswith('RPG_') or p.name.startswith('test_RPG_')):
        day = date_of(p.name)
        if not day:
            raise RuntimeError('Unknown experiment date: ' + p.name)
        mapping[p.name] = f'archive/{day}/{p.name}'
    elif p.is_file() and p.name.startswith('AGAIN_'):
        mapping[p.name] = 'docs/datasets/again/' + p.name
mapping.update({'Mail_memo.md': 'docs/notes/Mail_memo.md',
                'README.md': 'docs/reference/DeepFace_README.md',
                'csv': 'data/csv', 'clean_data': 'data/clean_data',
                '2026-04-22_131630_SlayTheSpire2.exe':
                    'data/recordings/2026-04-22_131630_SlayTheSpire2.exe'})
for p in (ROOT / 'out').iterdir():
    day = date_of(p.name)
    if day:
        mapping['out/' + p.name] = f'out/{day}/{p.name}'
    elif p.name == 'rpg_gui_preview.png':
        mapping['out/' + p.name] = 'out/rpg_gui/' + p.name


def safe(path):
    path = path.resolve()
    if ROOT not in path.parents:
        raise RuntimeError('Path outside workspace: ' + str(path))
    return path


def inventory(path):
    files = [path] if path.is_file() else [p for p in path.rglob('*') if p.is_file()]
    return {'files': len(files), 'bytes': sum(p.stat().st_size for p in files)}


records = []
for old, new in mapping.items():
    source, target = safe(ROOT / old), safe(ROOT / new)
    if not source.exists() or target.exists():
        raise RuntimeError(f'Missing source or destination collision: {old} -> {new}')
    record = dict(old=old, new=new, inventory=inventory(source))
    if source.is_file():
        record['sha256_before'] = hashlib.sha256(source.read_bytes()).hexdigest()
    records.append(record)

# Preserve exact research code before path edits, including frozen source hashes.
backup = ROOT / 'docs/organization/original_sources'
for record in records:
    if record['old'].endswith('.py'):
        dest = backup / record['new']
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / record['old'], dest)

# Validate all absolute targets before moving any directory. No deletion or overwrite.
for record in records:
    source, target = safe(ROOT / record['old']), safe(ROOT / record['new'])
    target.parent.mkdir(parents=True, exist_ok=True)
    source.rename(target)
    if inventory(target) != record['inventory']:
        raise RuntimeError('Post-move inventory mismatch: ' + str(target))

bootstrap = '''
# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

'''
changed = []
for record in records:
    path = ROOT / record['new']
    if path.suffix != '.py':
        continue
    raw = path.read_bytes()
    text = raw.decode('utf-8-sig')
    tree = ast.parse(text)
    insert_after = 0
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and insert_after == 0:
            insert_after = node.end_lineno
        elif isinstance(node, ast.ImportFrom) and node.module == '__future__':
            insert_after = node.end_lineno
        else:
            break
    lines = text.splitlines(keepends=True)
    text = ''.join(lines[:insert_after]) + bootstrap + ''.join(lines[insert_after:])
    # Literal output paths, longest prefixes first to avoid partial substitutions.
    for old, new in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        if old.startswith('out/'):
            text = text.replace(old, new)
    text = text.replace("Path('out')/folder", 'output_path(folder)')
    text = text.replace("Path('out')/OLD[kind]", 'output_path(OLD[kind])')
    # Make explicit Path('out/...') independent of current working directory.
    text = re.sub(r'''Path\((['"])(out/[^'"]+)\1\)''',
                  lambda m: '(PROJECT_ROOT / ' + repr(m[2]) + ')', text)
    text = text.replace('Path(__file__).resolve().parent / ".rpg_plot_dependencies"',
                        'PROJECT_ROOT / ".rpg_plot_dependencies"')
    text = re.sub(r'''Path\((['"])(RPG_[^'"]+\.py)\1\)''',
                  lambda m: 'source_path(' + repr(m[2]) + ')', text)
    fixed_lines = []
    for line in text.splitlines(keepends=True):
        if 'sha256' in line:
            for variable in ('p', 'f', 'name'):
                line = line.replace(f'Path({variable}).read_bytes()', f'source_path({variable}).read_bytes()')
        fixed_lines.append(line)
    text = ''.join(fixed_lines)
    ast.parse(text)
    # Keep all original line endings uniform with each source file.
    newline = '\r\n' if b'\r\n' in raw else '\n'
    path.write_bytes(text.replace('\r\n', '\n').replace('\n', newline).encode('utf-8'))
    record['sha256_after'] = hashlib.sha256(path.read_bytes()).hexdigest()
    changed.append(record['new'])

# Update only notebook source cells; embedded results/figures remain untouched.
notebook_edits = []
for path in (ROOT / 'ipynb').glob('*.ipynb'):
    original = path.read_bytes()
    notebook = json.loads(original)
    modified = False
    for cell in notebook.get('cells', []):
        source = cell.get('source', [])
        source = ''.join(source) if isinstance(source, list) else source
        updated = source.replace('../clean_data/', '../data/clean_data/')
        updated = updated.replace('../csv/', '../data/csv/')
        # mouse.ipynb uses the recordings folder relative to its notebook directory.
        updated = updated.replace('2026-04-22_131630_SlayTheSpire2.exe\\',
                                  '../data/recordings/2026-04-22_131630_SlayTheSpire2.exe/')
        if updated != source:
            cell['source'] = updated.splitlines(keepends=True)
            modified = True
    if modified:
        dest = backup / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(original)
        path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        notebook_edits.append(str(path.relative_to(ROOT)).replace('\\', '/'))

# Refresh archived instructions, not historical result manifests/logs.
for path in list((ROOT / 'archive').rglob('*.md')):
    text = path.read_text(encoding='utf-8-sig')
    for old, new in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        if old.startswith('out/'):
            text = text.replace(old, new)
        if old.endswith('.py'):
            text = text.replace('python ' + old, 'python ' + new)
    path.write_text(text, encoding='utf-8')

ignore = ROOT / '.gitignore'
text = ignore.read_text(encoding='utf-8')
if 'data/clean_data/' not in text:
    ignore.write_text(text.rstrip() + '\n\n# Relocated cleaned dataset\ndata/clean_data/\n', encoding='utf-8')

RECORD.parent.mkdir(parents=True, exist_ok=True)
RECORD.write_text(json.dumps(dict(date='2026-12-09', moves=records,
                                 path_adjusted_sources=changed, notebook_sources_updated=notebook_edits,
                                 historical_results_modified=False), ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(dict(moved=len(records), archived_code=len(changed),
                      notebooks_updated=notebook_edits, move_inventory_verified=True), ensure_ascii=False))
