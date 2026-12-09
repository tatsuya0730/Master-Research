"""Location helpers for archived experiments; no combat or analysis policy."""
from pathlib import Path
import re
import sys

ARCHIVE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ARCHIVE_ROOT.parent
for _folder in sorted(ARCHIVE_ROOT.glob('20??-??-??')):
    if _folder.is_dir() and str(_folder) not in sys.path:
        sys.path.append(str(_folder))


def source_path(name):
    """Locate a source by its unchanged, unique original filename."""
    matches = list(ARCHIVE_ROOT.glob('20??-??-??/' + name))
    if len(matches) != 1:
        raise FileNotFoundError(f'Expected one archived source for {name}: {matches}')
    return matches[0]


def output_path(folder):
    """Locate experiment outputs which were historically under out/<folder>."""
    match = re.search(r'2026(\d{2})(\d{2})', folder)
    if match:
        return PROJECT_ROOT / 'out' / f'2026-{match[1]}-{match[2]}' / folder
    if '1013' in folder:
        return PROJECT_ROOT / 'out/2026-10-13' / folder
    return PROJECT_ROOT / 'out' / folder
