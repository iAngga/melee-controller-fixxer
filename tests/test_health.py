import math
import os
import tempfile
import unittest
from melee_tuner.health import StickHealth, advise, recent_leaks


def leak(peak, after, lasted, release, axis="lx"):
    return f"2026-12-16 12:00:00 [leak] Snapback leak on {axis}: peak {peak:+.2f}, {after}ms after release, " \
           f"lasted {lasted}ms (release took {release}ms)\n"


class AdviceTests(unittest.TestCase):
    def test_long_ones_are_ignored(self):
        ch, text = advise(recent_leaks([leak(0.4, 100, 30, 5)] * 9), 100, 0.7, 55)
        self.assertEqual(ch, {})
        self.assertIn("9 longer", text)

    def test_suggests_what_is_needed(self):
        ch, _ = advise(recent_leaks([leak(-0.8, 7, 6, 2)] * 5), 100, 0.7, 55)
        self.assertEqual(ch, {"intent": 0.88})
        ch, _ = advise(recent_leaks([leak(-0.4, 120, 10, 70)] * 5), 100, 0.7, 55)
        self.assertEqual(ch, {"window_ms": 143.0, "fast_ms": 77.0})

    def test_only_since_last_filter_change(self):
        lines = [leak(0.8, 7, 6, 2)] * 5 + ["x [change] Intent threshold (real flick): 0.7 -> 0.8\n"]
        self.assertEqual(recent_leaks(lines), [])
        self.assertEqual(len(recent_leaks([leak(0.8, 7, 6, 2, "rx")])), 0)


class HealthTests(unittest.TestCase):
    def test_drift_and_reach(self):
        with tempfile.TemporaryDirectory() as d:
            h = StickHealth(os.path.join(d, "h.json"))
            self.assertIn("Not enough", h.verdict(0.03, 0.97)[1])
            for _ in range(6):
                for a in range(0, 360, 10):
                    h.update(0.9 * math.cos(math.radians(a)), 0.9 * math.sin(math.radians(a)))
                for _ in range(40):
                    h.update(0.05, 0)
            self.assertTrue(h.commit("2026-12-16"))
            h = StickHealth(h.path)
            drift, reach = h.day("2026-12-16")
            self.assertAlmostEqual(drift, 0.05)
            self.assertAlmostEqual(reach, 0.9)
            self.assertFalse(h.verdict(0.03, 0.97)[0])
            self.assertTrue(h.verdict(0.08, 0.9)[0])


if __name__ == "__main__":
    unittest.main()
