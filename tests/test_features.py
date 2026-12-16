import math
import tempfile
import unittest

from melee_tuner.characters import CharacterStore, ComboWatcher, JUMPSQUAT, starter_overrides
from melee_tuner.trainer import Trainer
from melee_tuner.calibration import analyze_center, analyze_spin


class CharacterTests(unittest.TestCase):
    def test_store_roundtrip_and_cycle(self):
        with tempfile.TemporaryDirectory() as d:
            s = CharacterStore(d)
            s.save("Fox", {"jumpsquat": 3}, [0] * 20)
            s.save("Marth", {"jumpsquat": 4}, [0] * 20)
            self.assertEqual(s.load("Fox")["settings"]["jumpsquat"], 3)
            self.assertEqual(s.neighbor("Fox", 1), "Marth")
            self.assertEqual(s.neighbor("Fox", -1), "Marth")

    def test_combo_edge(self):
        w = ComboWatcher()
        self.assertEqual(w.update(0x0008), 0)          # right without Back
        self.assertEqual(w.update(0x0020), 0)
        self.assertEqual(w.update(0x0028), 1)          # Back + right
        self.assertEqual(w.update(0x0028), 0)          # held, no repeat
        self.assertEqual(w.update(0x0024), -1)

    def test_jumpsquat_data(self):
        self.assertEqual(JUMPSQUAT["Fox"], 3)
        self.assertEqual(starter_overrides("Falco")["jumpsquat"], 5)


def practicing():
    t = Trainer()
    t.set_active(True)
    return t


class TrainerTests(unittest.TestCase):
    def test_counts_nothing_until_started(self):
        t = Trainer()
        for _ in range(3):
            t.frame(0, 0, 0, 0); t.frame(0.95, -0.31, 0, 1.0); t.frame(-0.95, 0, 0, 0)
        self.assertEqual(sum(d.total for d in t.drills.values()), 0)

    def test_airdodge_is_not_a_shield_drop(self):
        t = practicing()
        for _ in range(3):
            t.frame(0.7, -0.7, 0, 0); t.frame(0.7, -0.7, 0, 1.0); t.frame(0, 0, 0, 0)
        self.assertEqual(t.drills["Shield drop"].total, 0)

    def test_classify_has_no_success_rate_but_target_does(self):
        t = practicing()
        t.frame(0, 0, 0, 0); t.frame(0.9, 0, 0, 0)
        self.assertEqual((t.drills["Tilt / smash"].total, t.tally["smash"]), (0, 1))
        t.want_smash = False
        t.frame(0, 0, 0, 0); t.frame(0.9, 0, 0, 0)
        d = t.drills["Tilt / smash"]
        self.assertEqual((d.ok, d.total), (0, 1))

    def test_wavedash_flat_vs_good(self):
        t = practicing()
        t.frame(0.95, -0.25, 0, 0); t.frame(0.95, -0.25, 0, 1.0)
        t.frame(0, 0, 0, 0)
        t.frame(0.95, -0.31, 0, 0); t.frame(0.95, -0.31, 0, 1.0)
        d = t.drills["Wavedash"]
        self.assertEqual((d.ok, d.total), (1, 2))

    def test_shield_drop(self):
        t = practicing()
        for y in (0, -0.4, -0.675):
            t.frame(0, y, 0.5, 0)
        t.frame(0, 0, 0.5, 0)
        for y in (-0.4, -0.9):
            t.frame(0, y, 0.5, 0)
        d = t.drills["Shield drop"]
        self.assertEqual((d.ok, d.total), (1, 2))

    def test_tilt_vs_smash(self):
        t = practicing()
        t.frame(0, 0, 0, 0); t.frame(0.5, 0, 0, 0); t.frame(0.9, 0, 0, 0)
        self.assertEqual(t.drills["Tilt / smash"].last, "smash")
        t.frame(0, 0, 0, 0)
        for x in (0.4, 0.5, 0.5, 0.5):
            t.frame(x, 0, 0, 0)
        self.assertEqual(t.drills["Tilt / smash"].last, "tilt")

    def test_dashback(self):
        t = practicing()
        for x in (0.9, 0.0, -0.9):
            t.frame(x, 0, 0, 0)
        for x in (-0.5, -0.5, 0.9):    # wait, coming from -0.9 to +0.9 through -0.5 is same side: fine
            t.frame(x, 0, 0, 0)
        t.frame(0.5, 0, 0, 0); t.frame(-0.4, 0, 0, 0); t.frame(-0.9, 0, 0, 0)
        d = t.drills["Dashback"]
        self.assertEqual(d.total, 3)
        self.assertEqual(d.ok, 2)


class CalibrationTests(unittest.TestCase):
    def test_center(self):
        r = analyze_center([(0.01, 0.0), (0.012, 0.002), (0.008, -0.002)])
        self.assertGreaterEqual(r["center_dz"], 0.02)
        self.assertAlmostEqual(r["offset"][0], 0.01, places=3)

    def test_spin_reach(self):
        pts = [(0.9 * math.cos(math.radians(a)), 0.9 * math.sin(math.radians(a))) for a in range(0, 360, 2)]
        r = analyze_spin(pts)
        self.assertAlmostEqual(r["reach"], 0.88, places=2)
        self.assertIsNone(analyze_spin(pts[:20])["reach"])



class LegalityTests(unittest.TestCase):
    def test_snap_and_macro_flags(self):
        from melee_tuner.legality import check, tournament_safe_values, BAD, OK
        vals = {"macro_on": 1, "laser_on": 0, "snap_deg": 6, "csnap_deg": 20, "notch_on": 1, "filter_on": 1, "gate_mode": 1}
        r = {item: st for st, item, _ in check(vals.get, 8)}
        self.assertEqual(r["Macros"], BAD)
        self.assertEqual(r["Main stick cardinal snap"], BAD)
        fix = tournament_safe_values(vals.get)
        self.assertEqual(fix["snap_deg"], 4)
        vals.update(fix)
        r = {item: st for st, item, _ in check(vals.get, 8)}
        self.assertEqual(r["Main stick cardinal snap"], OK)
        self.assertEqual(r["Macros"], OK)


class ShieldDropCoordTests(unittest.TestCase):
    def test_matches_ucf_ideal_notch(self):
        # UCF thread: ideal vanilla shield drop notches at (+-0.725, -0.675)
        import math
        from melee_tuner.gate import build_notches, snap_notches2, shape_gate, SD_Y, GATE_OCTAGON
        ns = build_notches(1, 0, 0, 1, SD_Y, 0, 0, 0, 0, GATE_OCTAGON)
        th = math.radians(-45)
        ox, oy = snap_notches2(*shape_gate(math.cos(th), math.sin(th), GATE_OCTAGON), ns, 4)
        self.assertAlmostEqual(oy, -0.675, places=3)
        self.assertAlmostEqual(ox, 0.725, delta=0.03)


class NewDrillTests(unittest.TestCase):
    B, X = 0x2000, 0x4000

    def pivot(self, x_at_b, frames, raw=None):
        t = practicing()
        for _ in range(3):
            t.frame(-1, 0, 0, 0)
        t.frame(0, 0, 0, 0)
        t.frame(0.5, 0, 0, 0)
        t.frame(0.9, 0, 0, 0, self.X)
        for _ in range(frames - 1):
            t.frame(0.9, 0, 0, 0)
        t.frame(x_at_b, 0, 0, 0, self.B, raw)
        return t.drills["Pivot laser"]

    def test_pivot_laser(self):
        self.assertEqual((self.pivot(0.2, 8).ok, self.pivot(0.9, 8).ok, self.pivot(0.2, 3).ok), (1, 0, 0))
        self.assertIn("side B", self.pivot(0.9, 8).last)
        self.assertIn("saved", self.pivot(0.55, 8, raw=0.95).last)

    def test_plain_laser_is_not_a_pivot_laser(self):
        t = practicing()
        t.frame(0, 0, 0, 0, self.X)
        for _ in range(8):
            t.frame(0, 0, 0, 0)
        t.frame(0, 0, 0, 0, self.B)
        self.assertEqual(t.drills["Pivot laser"].total, 0)

    def test_firefox_angle(self):
        import math
        t = practicing()
        for target, held, ok in ((20, 21, 1), (110, 116, 0)):
            t.ff_target, t.ff_wait = target, False
            for _ in range(12):
                t.frame(math.cos(math.radians(held)), math.sin(math.radians(held)), 0, 0)
            d = t.drills["Firefox angle"]
            self.assertEqual((d.history[-1], d.total), (bool(ok), 1 if ok else 2))
            t.frame(0, 0, 0, 0)
            self.assertNotEqual(t.ff_target, target)


if __name__ == "__main__":
    unittest.main()
