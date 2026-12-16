import os
import tempfile
import unittest

from melee_tuner.dolphin import update_ini, ideal_values, apply, IDEAL_RADIUS

SAMPLE = """[GCPad1]
Device = XInput/0/Gamepad
Buttons/A = `Button A`
Main Stick/Radius = 87.000000000000000
Main Stick/Dead Zone = 10.000000000000000
[GCPad2]
Device = XInput/0/Gamepad
Main Stick/Radius = 0.0000000000000000
"""


class DolphinTests(unittest.TestCase):
    def test_ideal_radius_matches_melee_units(self):
        self.assertEqual(IDEAL_RADIUS, 63)

    def test_updates_only_target_section(self):
        out = update_ini(SAMPLE, "GCPad1", ideal_values(1))
        p1, p2 = out.split("[GCPad2]")
        self.assertIn("Device = XInput/1/Gamepad", p1)
        self.assertIn("Main Stick/Radius = 63.000000000000000", p1)
        self.assertIn("Main Stick/Dead Zone = 0.000000000000000", p1)
        self.assertIn("Triggers/L-Analog = `Trigger L`", p1)
        self.assertIn("Device = XInput/0/Gamepad", p2)
        self.assertIn("Main Stick/Radius = 0.0000000000000000", p2)
        self.assertEqual(p1.count("Main Stick/Radius"), 1)

    def test_missing_section_is_added(self):
        out = update_ini(SAMPLE, "GCPad3", {"Device": "XInput/1/Gamepad"})
        self.assertTrue(out.rstrip().endswith("[GCPad3]\nDevice = XInput/1/Gamepad"))

    def test_apply_makes_backup(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "GCPadNew.ini")
            with open(p, "w") as f:
                f.write(SAMPLE)
            b = apply(p, 1, ideal_values(1), os.path.join(d, "bk"))
            with open(b) as f:
                self.assertEqual(f.read(), SAMPLE)
            with open(p) as f:
                self.assertIn("Radius = 63", f.read())


if __name__ == "__main__":
    unittest.main()
