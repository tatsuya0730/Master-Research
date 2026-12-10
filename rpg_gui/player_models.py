"""Find reusable player checkpoints without modifying existing experiments."""
from pathlib import Path
from q_learning import QTable


def find_player_model(settings, candidates=(), directories=()):
    seen = set()
    paths = [Path(p) for p in candidates if p]
    for directory in directories:
        directory = Path(directory)
        if directory.is_dir():
            paths.extend(sorted(directory.rglob('player_q.json'),
                                key=lambda p: p.stat().st_mtime, reverse=True))
    for path in paths:
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            model = QTable.load(path, 'player', settings)
            return path.resolve(), model
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None, None
