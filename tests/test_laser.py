import unittest
from melee_tuner.characters import starter_overrides
from melee_tuner.laser import CAP, SIDE_B, LaserAssist


def play(samples, side_ms=300):
    a = LaserAssist()
    return [a.update(x, y, b, lb, side_ms, t) for t, x, y, b, lb in samples], a


class LaserTests(unittest.TestCase):
    def test_quick_side_push_gives_laser_and_keeps_direction(self):
        for s in (1, -1):
            out, a = play([(0, 0, 0, 0, 0), (50, s, 0, 0, 0), (120, s, 0, 1, 0)])
            self.assertEqual(out[-1][0], s * CAP)
            self.assertLess(abs(out[-1][0]), SIDE_B)
            self.assertEqual(a.count, 1)

    def test_stick_arriving_just_after_b_is_capped_then_released(self):
        out, _ = play([(0, 0, 0, 1, 0), (20, 1, 0, 1, 0), (60, 1, 0, 1, 0)])
        self.assertEqual([o[0] for o in out], [0, CAP, 1])

    def test_held_side_gives_side_b(self):
        out, _ = play([(0, 1, 0, 0, 0), (350, 1, 0, 1, 0)])
        self.assertEqual(out[-1][0], 1)

    def test_changing_side_restarts_the_hold(self):
        out, _ = play([(0, 1, 0, 0, 0), (350, -1, 0, 0, 0), (400, -1, 0, 1, 0)])
        self.assertEqual(out[-1][0], -CAP)

    def test_lb_forces_side_b_and_is_hidden_from_walk_modifier(self):
        out, _ = play([(0, 1, 0, 0, 1), (20, 1, 0, 1, 1), (100, 1, 0, 1, 1)])
        self.assertEqual(out, [(1, False), (1, True), (1, False)])

    def test_up_b_angles_untouched(self):
        out, _ = play([(0, 0.7, 0.7, 1, 0)])
        self.assertEqual(out[0][0], 0.7)

    def test_no_b_no_change(self):
        out, _ = play([(0, 1, 0, 0, 0), (10, -1, 0, 0, 0)])
        self.assertEqual([o[0] for o in out], [1, -1])

    def test_new_non_spacie_profile_starts_with_it_off(self):
        self.assertEqual(starter_overrides("Marth")["laser_on"], 0)
        self.assertNotIn("laser_on", starter_overrides("Falco"))


if __name__ == "__main__":
    unittest.main()
