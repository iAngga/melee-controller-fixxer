import math
import unittest
from melee_tuner.snapback_filter import AxisFilter, LeakDetector, shape_stick, shape_trigger


class TweakTests(unittest.TestCase):
    def test_center_jitter_removed(self):
        self.assertEqual(shape_stick(0.02, -0.01, 0.03, 6), (0.0, 0.0))

    def test_near_cardinal_snaps(self):
        x, y = shape_stick(0.99, 0.08, 0.03, 6)  # ~4.6 derajat dari kanan
        self.assertEqual(y, 0.0)
        self.assertAlmostEqual(x, math.hypot(0.99, 0.08))

    def test_diagonal_untouched(self):
        self.assertEqual(shape_stick(0.7, 0.7, 0.03, 6), (0.7, 0.7))

    def test_trigger(self):
        self.assertEqual(shape_trigger(220, 0.85), 255)
        self.assertEqual(shape_trigger(100, 0.85), 100)


def run(f, samples):
    return [f.update(v, t) for t, v in samples]


class Tests(unittest.TestCase):
    def test_release_snapback_is_removed(self):
        # tahan kanan penuh 50ms, lalu lepas: osilasi teredam (overshoot -0.55)
        s = [(t, 1.0) for t in range(50)]
        for i in range(60):
            s.append((50 + i, 0.9 * math.exp(-i / 8) * math.cos(i * math.pi / 5)))
        out = run(AxisFilter(), s)
        self.assertTrue(min(s[50:], key=lambda x: x[1])[1] < -0.4)  # snapback ada di input
        self.assertGreaterEqual(min(out[50:]), -0.08)  # tapi tidak di output

    def test_intentional_dashback_passes_fast(self):
        s = [(t, 1.0) for t in range(50)]
        s += [(50, 0.3), (51, -0.4), (52, -0.9)] + [(t, -1.0) for t in range(53, 80)]
        out = run(AxisFilter(), s)
        self.assertEqual(out[52], -0.9)  # paling telat 1ms
        self.assertTrue(all(o == -1.0 for o in out[53:]))

    def test_normal_slow_movement_untouched(self):
        s = [(t, math.sin(t / 100)) for t in range(0, 1000)]
        out = run(AxisFilter(), s)
        diff = sum(1 for a, b in zip(s, out) if a[1] != b)
        self.assertLess(diff, 30)

    def test_hold_expires(self):
        s = [(t, 1.0) for t in range(10)] + [(t, -0.4) for t in range(10, 130)]
        out = run(AxisFilter(), s)
        self.assertEqual(out[50], 0.0)
        self.assertEqual(out[120], -0.4)  # setelah window (100ms) diteruskan

    def test_same_direction_not_delayed(self):
        s = [(t, 1.0) for t in range(10)] + [(t, 0.3) for t in range(10, 40)]
        out = run(AxisFilter(), s)
        self.assertEqual(out[11], 0.3)  # balik ke tilt searah: tidak ditahan

    def test_slow_wobble_second_bounce_blocked(self):
        # pegas lambat: osilasi periode 40ms, overshoot 0.35 lalu pantul balik 0.3
        s = [(t, 1.0) for t in range(50)]
        for i in range(150):
            s.append((50 + i, math.exp(-i / 25) * math.cos(i * math.pi / 20)))
        out = run(AxisFilter(), s)
        self.assertTrue(all(abs(o) < 0.28 for o in out[60:]))


def leaks(samples, filt=None):
    d = LeakDetector()
    out = [(filt.update(v, t) if filt else v, t) for t, v in samples]
    return [r for r in (d.update(v, t, 0.279, 0.70) for v, t in out) if r]


def ring(peak, half=20):
    return [(t, 1.0) for t in range(50)] + [
        (50 + i, math.exp(-i / peak) * math.cos(i * math.pi / half)) for i in range(200)]


class StrongReboundTests(unittest.TestCase):
    def rebound(self, peak):
        # the user's stick (log 2026-12-16): center after 2 ms, peak +-0.6, about 6 ms past the deadzone
        s = [(t, -1.0) for t in range(50)] + [(50, -0.4), (51, 0.0)]
        s += [(52 + i, peak * math.sin(math.pi * i / 9)) for i in range(10)]
        s += [(62 + i, -0.6 * peak * math.sin(math.pi * i / 9)) for i in range(10)]
        return s + [(72 + i, 0.0) for i in range(60)]

    def test_rebound_over_half_is_blocked_both_ways(self):
        for peak in (0.45, 0.5, 0.55, 0.63, 0.68):
            out = run(AxisFilter(), self.rebound(peak))
            self.assertTrue(all(abs(o) < 0.2875 for o in out[51:]), peak)

    def test_diagonal_turn_passes_within_a_frame(self):
        s = [(t, 1.0) for t in range(50)] + [(50, 0.2), (51, -0.3)] + [(t, -0.65) for t in range(52, 90)]
        out = run(AxisFilter(), s)
        self.assertTrue(all(o == -0.65 for o in out[65:]))

    def test_full_flick_is_not_delayed(self):
        s = [(t, 1.0) for t in range(50)] + [(50, 0.2), (51, -0.5), (52, -0.9), (53, -1.0)]
        self.assertEqual(run(AxisFilter(), s)[52:], [-0.9, -1.0])


class LeakTests(unittest.TestCase):
    def test_unfiltered_rebound_is_reported(self):
        r = leaks(ring(25))
        self.assertGreaterEqual(len(r), 1)
        self.assertLess(r[0][0], -0.28)

    def test_filtered_rebound_is_clean(self):
        self.assertEqual(leaks(ring(25), AxisFilter()), [])

    def test_slow_turn_to_other_side_is_not_a_leak(self):
        # crosses -0.28 about 90 ms after leaving +0.5: what the old detector logged
        s = [(t, 1.0) for t in range(50)] + [(50 + i, max(-1.0, 1.0 - i * 0.0087)) for i in range(300)]
        self.assertEqual(leaks(s, AxisFilter()), [])

    def test_held_opposite_tilt_is_not_a_leak(self):
        s = [(t, 1.0) for t in range(50)] + [(50 + i, max(-0.4, 1.0 - i * 0.0087)) for i in range(400)]
        s += [(450 + i, 0.0) for i in range(20)]
        self.assertEqual(leaks(s, AxisFilter()), [])

    def test_strong_rebound_is_reported(self):
        s = [(t, -1.0) for t in range(50)] + [(50 + i, 0.85 * math.sin(math.pi * i / 9)) for i in range(10)]
        self.assertEqual(len(leaks(s + [(60 + i, 0.0) for i in range(50)])), 1)

    def test_dashback_is_not_a_leak(self):
        s = [(t, 1.0) for t in range(50)] + [(t, -1.0) for t in range(50, 200)] + [(t, 0.0) for t in range(200, 300)]
        self.assertEqual(leaks(s), [])

    def test_window_too_short_is_reported(self):
        from melee_tuner.snapback_filter import FilterConfig
        self.assertTrue(leaks(ring(50), AxisFilter(FilterConfig(window_ms=30, fast_ms=10))))


if __name__ == "__main__":
    unittest.main()
