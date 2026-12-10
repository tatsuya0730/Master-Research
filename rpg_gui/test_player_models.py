import tempfile
from pathlib import Path
import unittest

from battle_config import resolve_settings
from player_models import find_player_model
from q_learning import QTable
from ui_theme import centered_geometry


class ModelAndWindowTests(unittest.TestCase):
    def test_only_compatible_player_is_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = resolve_settings()
            QTable('boss', settings).save(root / 'wrong_role' / 'player_q.json')
            QTable('player', resolve_settings(dict(boss_hp=999))).save(root / 'wrong_env' / 'player_q.json')
            path, model = find_player_model(settings, directories=[root])
            self.assertIsNone(path)
            valid = root / 'valid' / 'player_q.json'
            QTable('player', settings).save(valid)
            path, model = find_player_model(settings, directories=[root])
            self.assertEqual(path, valid.resolve())
            self.assertEqual(model.role, 'player')

    def test_centered_geometry_fits_work_area(self):
        width, height, geometry = centered_geometry(1040, 820, 1920, 1040)
        self.assertEqual(geometry, '1040x820+440+95')
        width, height, geometry = centered_geometry(1040, 820, 1024, 768)
        self.assertLessEqual(width, 1024)
        self.assertLessEqual(height + 30, 768)


if __name__ == '__main__':
    unittest.main()
