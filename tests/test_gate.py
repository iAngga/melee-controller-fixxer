import math
import unittest
from melee_tuner.gate import shape_gate, snap_notches, melee_notches, GATE_OCTAGON, GATE_SQUARE, GATE_CIRCLE


def p(deg, m=1.0):
    r = math.radians(deg)
    return m * math.cos(r), m * math.sin(r)


class T(unittest.TestCase):
    def test_octagon_corners(self):
        x, y = shape_gate(*p(45), GATE_OCTAGON)
        self.assertAlmostEqual(x, 0.7, 3); self.assertAlmostEqual(y, 0.7, 3)
        self.assertAlmostEqual(shape_gate(*p(0), GATE_OCTAGON)[0], 1.0, 6)

    def test_gate_keeps_angle(self):
        for m in (GATE_OCTAGON, GATE_SQUARE):
            x, y = shape_gate(*p(30, 0.5), m)
            self.assertAlmostEqual(math.degrees(math.atan2(y, x)), 30, 6)

    def test_circle_untouched(self):
        self.assertEqual(shape_gate(0.3, 0.4, GATE_CIRCLE), (0.3, 0.4))

    def test_notch_keeps_distance(self):
        x, y = snap_notches(*p(33, 0.9), melee_notches(30.47), 4)
        self.assertAlmostEqual(math.hypot(x, y), 0.9, 6)
        self.assertAlmostEqual(math.degrees(math.atan2(y, x)), 30.47, 6)

    def test_notch_not_when_far_or_small(self):
        self.assertEqual(snap_notches(*p(38, 0.9), melee_notches(30.47), 4), p(38, 0.9))
        self.assertEqual(snap_notches(*p(33, 0.3), melee_notches(30.47), 4), p(33, 0.3))


class SteepFirefoxTests(unittest.TestCase):
    def test_exact_x_both_sides_and_not_straight_up(self):
        from melee_tuner.gate import FFS_X, build_notches, shape_gate, snap_notches2
        n = build_notches(True, False, 0.3125, False, 0.675, False, 20, False, 30, 1, 0.7, ffs_on=True)
        for raw_x in (0.30, 0.34, 0.36):        # 0.36 / 0.85 is the user's screenshot position
            for s in (1, -1):
                x, y = snap_notches2(*shape_gate(s * raw_x, 0.95, 1, 0.7), n, 4)
                self.assertAlmostEqual(x, s * FFS_X, places=6)
                self.assertGreater(y, 0.8)
                self.assertGreater(abs(x), 0.2875)

    def test_straight_up_and_diagonal_not_pulled(self):
        from melee_tuner.gate import build_notches, snap_notches2
        n = build_notches(False, False, 0.3125, False, 0.675, False, 20, False, 30, 1, 0.7, ffs_on=True)
        for p in ((0.0, 1.0), (0.7, 0.7)):
            self.assertEqual(snap_notches2(*p, n, 4), p)


if __name__ == "__main__":
    unittest.main()


class NotchPresetTests(unittest.TestCase):
    def test_wavedash_y_exact_and_distance_kept(self):
        from melee_tuner.gate import build_notches, snap_notches2, shape_gate, WD_Y, GATE_OCTAGON
        import math
        ns = build_notches(1, 1, WD_Y, 0, 0, 0, 0, 0, 0, GATE_OCTAGON)
        th = math.radians(-22)  # stick a bit off the notch, on the rim
        x, y = shape_gate(math.cos(th), math.sin(th), GATE_OCTAGON)
        ox, oy = snap_notches2(x, y, ns, 4)
        self.assertAlmostEqual(oy, -WD_Y, places=6)
        self.assertAlmostEqual(math.hypot(ox, oy), math.hypot(x, y), places=6)
        self.assertGreater(abs(oy), 0.2875)

    def test_shield_drop_in_vanilla_window(self):
        from melee_tuner.gate import build_notches, snap_notches2, shape_gate, SD_Y, GATE_OCTAGON
        import math
        ns = build_notches(1, 0, 0, 1, SD_Y, 0, 0, 0, 0, GATE_OCTAGON)
        th = math.radians(-135)
        x, y = shape_gate(math.cos(th), math.sin(th), GATE_OCTAGON)
        ox, oy = snap_notches2(x, y, ns, 4)
        self.assertTrue(0.6625 <= -oy <= 0.6875, oy)
        self.assertLess(ox, 0)


class MinWavedashTests(unittest.TestCase):
    def test_x_just_outside_deadzone_distance_kept(self):
        import math
        from melee_tuner.gate import build_notches, snap_notches2, shape_gate, MD_X, GATE_OCTAGON
        ns = build_notches(1, 0, 0, 0, 0, 0, 0, 0, 0, GATE_OCTAGON, md_on=True)
        for deg, sign in ((-75, 1), (-105, -1)):
            th = math.radians(deg)
            x, y = shape_gate(math.cos(th), math.sin(th), GATE_OCTAGON)
            ox, oy = snap_notches2(x, y, ns, 6)
            self.assertAlmostEqual(ox, sign * MD_X, places=6)
            self.assertGreater(abs(ox), 0.2875)
            self.assertLess(oy, -0.8)
            self.assertAlmostEqual(math.hypot(ox, oy), math.hypot(x, y), places=6)


class NotchRimOnlyTests(unittest.TestCase):
    def test_partial_tilt_not_dragged_to_shield_drop_y(self):
        # bug report: raw (-0.60, -0.51) came out as (-0.35, -0.68)
        import math
        from melee_tuner.gate import build_notches, snap_notches2, SD_Y, WD_Y, GATE_OCTAGON
        ns = build_notches(1, 1, WD_Y, 1, SD_Y, 1, 20, 0, 0, GATE_OCTAGON, md_on=True)
        for x, y in ((-0.60, -0.51), (0.54, -0.54)):
            ox, oy = snap_notches2(x, y, ns, 4)
            a0 = math.degrees(math.atan2(y, x))
            a1 = math.degrees(math.atan2(oy, ox))
            self.assertLessEqual(abs((a1 - a0 + 180) % 360 - 180), 4 + 1e-6)
            self.assertAlmostEqual(math.hypot(ox, oy), math.hypot(x, y), places=6)
