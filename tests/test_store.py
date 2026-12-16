import json
import os
import tempfile
import unittest
import zipfile
from melee_tuner import dolphin
from melee_tuner.store import SessionTracker, SettingsHistory, diff_settings, make_backup, restore_backup


class HistoryTests(unittest.TestCase):
    def test_merges_quick_edits_and_skips_same(self):
        with tempfile.TemporaryDirectory() as d:
            h = SettingsHistory(os.path.join(d, "h.json"))
            h.add({"a": 1}, [0], "Fox", now=1000, force=True)
            self.assertFalse(h.add({"a": 1}, [0], "Fox", now=1001))
            h.add({"a": 2}, [0], "Fox", now=1100)
            h.add({"a": 3}, [0], "Fox", now=1110)          # same drag: merged
            h.add({"a": 4}, [0], "Fox", now=1300)
            self.assertEqual([e["settings"]["a"] for e in SettingsHistory(h.path).items], [1, 3, 4])

    def test_diff(self):
        self.assertEqual(diff_settings({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}), [("b", 2, 3)])


class BackupTests(unittest.TestCase):
    def test_roundtrip_without_logs(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            os.makedirs(d + "/characters"); os.makedirs(d + "/logs")
            for n in ("profile.json", "characters/Falco.json", "logs/x.json"):
                with open(f"{d}/{n}", "w") as f:
                    json.dump({"n": n}, f)
            self.assertEqual(make_backup(d, o + "/b.zip"), 2)
            os.remove(d + "/profile.json")
            self.assertEqual(restore_backup(o + "/b.zip", d), 2)
            self.assertTrue(os.path.exists(d + "/profile.json"))

    def test_foreign_paths_are_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            z = d + "/b.zip"
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("melee-tuner-backup.txt", "x")
                f.writestr("../evil.json", "{}")
                f.writestr("characters/../../evil.json", "{}")
            os.makedirs(d + "/data")
            self.assertEqual(restore_backup(z, d + "/data"), 0)
            self.assertFalse(os.path.exists(d + "/evil.json"))


class SessionTests(unittest.TestCase):
    def test_counts_across_engine_restart(self):
        t = SessionTracker()
        t.update(True, {"blocked": 100, "leaks": 5, "lasers": 0}, now=1)
        t.update(True, {"blocked": 110, "leaks": 6, "lasers": 2}, now=60)
        t.update(True, {"blocked": 4, "leaks": 0, "lasers": 1}, now=100)     # engine restarted
        r = t.update(False, {"blocked": 4, "leaks": 0, "lasers": 1}, now=200)
        self.assertEqual((r["blocked"], r["leaks"], r["lasers"]), (14, 1, 3))
        self.assertIsNone(t.update(False, {"blocked": 4, "leaks": 0, "lasers": 1}, now=210))

    def test_process_check_runs(self):
        self.assertIn(dolphin.dolphin_running(), (True, False))


if __name__ == "__main__":
    unittest.main()
