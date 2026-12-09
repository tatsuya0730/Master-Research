
# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import copy
import unittest

from RPG_1013 import Battle, DEFAULT_CONFIG
from RPG_1013_analysis import extract


class AnalysisTests(unittest.TestCase):
    def test_features_do_not_use_future_outcome(self):
        record=Battle(DEFAULT_CONFIG,42).run()
        record["battle_id"]=0
        changed=copy.deepcopy(record)
        changed["outcome"]="heroes_win" if record["outcome"]=="boss_win" else "boss_win"
        original=extract(record)
        modified=extract(changed)
        for a,b in zip(original,modified):
            self.assertEqual([a[f"f{i:02}"] for i in range(1,61)],
                             [b[f"f{i:02}"] for i in range(1,61)])
            self.assertEqual(a["final_win"],1-a["final_loss"])
            self.assertNotEqual(a["final_win"],b["final_win"])

    def test_safe_states_and_predictions_are_not_fabricated(self):
        record=Battle(DEFAULT_CONFIG,42).run(); record["battle_id"]=0
        rows=extract(record)
        self.assertIsNone(rows[0]["recovery_soon"])
        self.assertIsNone(rows[0]["recovery_ever"])
        self.assertTrue(all(r["f41"] is None for r in rows))
        self.assertEqual(rows[0]["f51"],None)

    def test_truncation_does_not_become_a_negative_result(self):
        config=copy.deepcopy(DEFAULT_CONFIG); config["max_turns"]=1
        record=Battle(config,42).run(); record["battle_id"]=0
        row=extract(record)[0]
        self.assertIsNone(row["final_win"])
        self.assertIsNone(row["ko_soon"])
        self.assertIsNone(row["urgency"])


if __name__=="__main__":
    unittest.main()
