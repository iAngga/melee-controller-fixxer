"""Unit tests for v2 backend modules: driver, controllers, audio, Dolphin discovery,
Replay Advisor + accidental Side-B detection, L-cancel / Ledgedash drills & daily targets,
and stick health rollover fixes.
"""
import hashlib
import os
import struct
import tempfile
import unittest

from melee_tuner import audio, controllers, dolphin, driver, health, slp
from melee_tuner.trainer import B_A, B_X, B_Z, DEFAULT_TARGETS, Trainer, TrainerHistory


def _make_slp(events):
    """Build a minimal valid .slp binary payload from (cmd, body_bytes) tuples."""
    # Pre-frame 0x37 payload = 0x3A bytes, Post-frame 0x38 payload = 0x38 bytes
    sizes = {0x37: 0x3A, 0x38: 0x38}
    table = bytearray([0x35, 1 + 3 * len(sizes)])
    for cmd, sz in sizes.items():
        table += struct.pack(">BH", cmd, sz)
    stream = bytes(table)
    for cmd, body in events:
        sz = sizes[cmd]
        padded = body[:sz].ljust(sz, b"\x00")
        stream += bytes([cmd]) + padded
    return b"{U\x03raw[$U#l" + struct.pack(">I", len(stream)) + stream


def _pre(frame, port, jx, jy):
    b = bytearray(0x3A)
    struct.pack_into(">iBB", b, 0, frame, port, 0)
    struct.pack_into(">ff", b, 0x18, jx, jy)
    return 0x37, bytes(b)


def _post(frame, port, char_id, state, airborne=0, lc=0):
    b = bytearray(0x38)
    struct.pack_into(">iBB", b, 0, frame, port, 0)
    b[6] = char_id
    struct.pack_into(">H", b, 7, state)
    b[0x2E] = airborne
    b[0x32] = lc
    return 0x38, bytes(b)


class DriverAndControllerTests(unittest.TestCase):
    def test_sha256_and_bundled_installer_validation(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "sample.bin")
            data = b"melee-tuner-checksum-test"
            with open(p, "wb") as f:
                f.write(data)
            self.assertEqual(driver.sha256_file(p), hashlib.sha256(data).hexdigest())
            # Fake file with wrong hash is never accepted as bundled ViGEmBus installer
            drv = os.path.join(td, "drivers")
            os.makedirs(drv)
            with open(os.path.join(drv, driver.VIGEM_FILENAME), "wb") as f:
                f.write(b"not-valid")
            self.assertIsNone(driver.find_bundled_installer(td))

    def test_controller_identification_and_presets(self):
        name, preset = controllers.identify_vid_pid(0x2DC8, 0x310A)
        self.assertIn("8BitDo", name)
        self.assertEqual(preset, "8BitDo Ultimate 2C")
        self.assertIn(preset, controllers.CONTROLLER_PRESETS)

        name2, preset2 = controllers.identify_vid_pid(0x045E, 0x0B12)
        self.assertIn("Xbox", name2)
        self.assertEqual(preset2, "Xbox Series / One")

        name3, preset3 = controllers.identify_vid_pid(0x9999, 0x1234)
        self.assertIn("9999:1234", name3)
        self.assertEqual(preset3, "Generic XInput Pad")

    def test_double_input_status_messages(self):
        lvl, head, _ = controllers.double_input_status(-1, False)
        self.assertEqual(lvl, "warn")
        self.assertIn("not active", head.lower())
        lvl2, head2, _ = controllers.double_input_status(1, True)
        self.assertEqual(lvl2, "ok")
        self.assertIn("HidHide", head2)

    def test_audio_cue_wav_generation(self):
        for name in audio.CUES:
            wav = audio.cue_bytes(name)
            self.assertTrue(wav.startswith(b"RIFF"))
            self.assertIn(b"WAVE", wav[:16])
            self.assertGreater(len(wav), 200)
        self.assertFalse(audio.play_cue("profile", enabled=False))


class DolphinDiscoveryTests(unittest.TestCase):
    def test_find_config_in_dir_and_port_status(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = os.path.join(td, "User", "Config")
            os.makedirs(cfg_dir)
            ini = os.path.join(cfg_dir, "GCPadNew.ini")
            # Even before GCPadNew.ini exists, portable User/Config resolves to target path
            self.assertEqual(dolphin.find_config_in_dir(td), os.path.normpath(ini))
            dolphin.apply(ini, 1, dolphin.ideal_values(1), os.path.join(td, "bk"))
            self.assertEqual(dolphin.find_config_in_dir(ini), os.path.normpath(ini))
            code, cur = dolphin.port_status(ini, 1, 1)
            self.assertEqual(code, "ready")
            self.assertEqual(cur, "XInput/1/Gamepad")
            code2, _ = dolphin.port_status(ini, 1, 2)
            self.assertEqual(code2, "mismatch")
            code3, _ = dolphin.port_status(ini, 1, -1)
            self.assertEqual(code3, "no_virtual_pad")
            # Device synced but Radius 100 / Dead Zone 8 must report needs_tuning, not ready
            dolphin.apply(ini, 1, {"Main Stick/Radius": "100.0", "Main Stick/Dead Zone": "8.0"}, os.path.join(td, "bk"))
            code4, detail4 = dolphin.port_status(ini, 1, 1)
            self.assertEqual(code4, "needs_tuning")
            self.assertIn("100", detail4)


class ReplayAdvisorAndSideBTests(unittest.TestCase):
    def test_spacie_accidental_side_b_and_shield_drop_detection(self):
        events = []
        # Falco (char_id 22) fires 1 laser, 1 intentional held Side-B, 1 accidental snapback Side-B
        # Laser at frame 10
        events += [_pre(10, 0, 0.20, 0.0), _post(10, 0, 22, 344, airborne=1)]
        # Intentional Side-B at frame 50 (stick held >= 0.8 for 12 frames before)
        for f in range(38, 51):
            events += [_pre(f, 0, 0.90, 0.0), _post(f, 0, 22, 350 if f == 50 else 25, airborne=1)]
        # Accidental Side-B at frame 90 (stick flipped from -0.8 to +0.65 for only 2 frames)
        events += [_pre(86, 0, -0.85, 0.0), _post(86, 0, 22, 25, airborne=1)]
        events += [_pre(87, 0, -0.30, 0.0), _post(87, 0, 22, 25, airborne=1)]
        events += [_pre(88, 0, 0.00, 0.0), _post(88, 0, 22, 25, airborne=1)]
        events += [_pre(89, 0, 0.65, 0.0), _post(89, 0, 22, 25, airborne=1)]
        events += [_pre(90, 0, 0.66, 0.0), _post(90, 0, 22, 350, airborne=1)]
        # Shield drop clean (Guard -> Pass) and spotdodge miss (Guard -> EscapeN with y=-0.8)
        events += [_pre(110, 0, 0.0, 0.0), _post(110, 0, 22, slp.GUARD)]
        events += [_pre(111, 0, 0.0, -0.675), _post(111, 0, 22, slp.PASS)]
        events += [_pre(120, 0, 0.0, 0.0), _post(120, 0, 22, slp.GUARD)]
        events += [_pre(121, 0, 0.0, -0.85), _post(121, 0, 22, slp.ESCAPE_N)]

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "falco.slp")
            with open(p, "wb") as f:
                f.write(_make_slp(events))
            res = slp.analyze(p)[1]
        self.assertEqual(res["character"], "Falco")
        self.assertEqual(res["lasers"], 1)
        self.assertEqual(res["side_bs"], 2)
        self.assertEqual(res["accidental_side_bs"], 1)
        self.assertEqual(res["sd_ok"], 1)
        self.assertEqual(res["sd_miss"], 1)

    def test_advise_replays_generates_legal_fixes(self):
        cfg = {"notch_on": 0, "notch_wd": 0, "notch_sd": 0, "wd_y": 25 / 80,
               "filter_on": 1, "window_ms": 100.0, "intent": 0.70}
        agg = {
            "wavedashes": 6, "flat_airdodges": 4, "wavedash_avg_angle": 25.0,
            "sd_ok": 2, "sd_miss": 4,
            "lasers": 12, "side_bs": 5, "accidental_side_bs": 3,
            "lcancel_ok": 6, "lcancel_total": 12,
        }
        recs = slp.advise_replays(agg, cfg.get, tourney=True)
        ids = {r["id"] for r in recs}
        self.assertIn("wd_flat_notch", ids)
        self.assertIn("sd_notch", ids)
        self.assertIn("acc_side_b", ids)
        self.assertIn("lcancel_practice", ids)
        self.assertTrue(all(r["legal"] for r in recs))


class NewDrillsAndDailyTargetsTests(unittest.TestCase):
    def test_lcancel_light_vs_digital_press(self):
        tr = Trainer()
        tr.jumpsquat = 3
        tr.set_active(True)
        # Clean light L-cancel: jump -> 4f -> A aerial -> 10f -> light trigger 0.35
        tr.frame(0, 0, 0, 0, B_X)
        for _ in range(4):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_A)
        for _ in range(10):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0.35, 0, 0)
        tr.frame(0, 0, 0, 0, 0)
        d = tr.drills["L-cancel"]
        self.assertEqual((d.ok, d.total), (1, 1))
        self.assertIn("tech-safe", d.last)

        # Wait 10 frames then do a digital press L-cancel (fails tech-lockout check)
        for _ in range(10):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_X)
        for _ in range(4):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, 0, cx=0.9, cy=0.0)   # C-stick aerial
        for _ in range(8):
            tr.frame(0, 0, 0, 0, 0, cx=0.0, cy=0.0)
        tr.frame(0, 0, 1.0, 0, 0)                 # digital press
        self.assertEqual((d.ok, d.total), (1, 2))
        self.assertIn("lockout", d.last)

        # Z press counts as tech-safe L-cancel
        for _ in range(10):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_X)
        for _ in range(4):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_A)
        for _ in range(8):
            tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_Z)
        self.assertEqual((d.ok, d.total), (2, 3))

    def test_ledgedash_good_vs_flat_sd_risk(self):
        tr = Trainer()
        tr.set_active(True)
        # Neutral -> drop down -> 2f -> jump -> 4f -> down-right digital airdodge (Y = -0.35)
        tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, -0.8, 0, 0, 0)
        tr.frame(0, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_X)
        for _ in range(3):
            tr.frame(0.8, -0.35, 0, 0, 0)
        tr.frame(0.85, -0.35, 1.0, 0, 0)
        d = tr.drills["Ledgedash"]
        self.assertEqual((d.ok, d.total), (1, 1))

        # Flat SD risk: Y = -0.20 inside 23u deadzone
        tr.frame(0, 0, 0, 0, 0)
        tr.frame(-0.8, 0, 0, 0, 0)
        tr.frame(0, 0, 0, 0, B_X)
        for _ in range(2):
            tr.frame(0.9, -0.20, 0, 0, 0)
        tr.frame(0.9, -0.20, 1.0, 0, 0)
        self.assertEqual((d.ok, d.total), (1, 2))
        self.assertIn("SD risk", d.last)

    def test_daily_targets_merge_live_and_saved(self):
        with tempfile.TemporaryDirectory() as td:
            hist = TrainerHistory(os.path.join(td, "h.json"))
            tr = Trainer()
            tr.drills["Wavedash"].record(True, "ok")
            hist.commit(tr, "2026-12-23")
            tr.drills["Wavedash"].record(True, "ok")   # uncommitted live success
            rows = {r["name"]: r for r in hist.target_progress("2026-12-23", {"Wavedash": 2}, tr)}
            self.assertEqual(rows["Wavedash"]["ok"], 2)
            self.assertTrue(rows["Wavedash"]["met"])
            self.assertIn("L-cancel", DEFAULT_TARGETS)
            self.assertIn("Ledgedash", DEFAULT_TARGETS)


class HealthFixesTests(unittest.TestCase):
    def test_day_rollover_resets_reach_and_profile_resets_leaks(self):
        with tempfile.TemporaryDirectory() as td:
            sh = health.StickHealth(os.path.join(td, "sh.json"))
            sh.update(0.99, 0.0)
            sh.commit("2026-12-22")
            sh.update(0.80, 0.0)
            sh.commit("2026-12-23")
            # Day 2 reach in sector 0 must reflect day 2 (0.80), not bleed day 1 (0.99)
            self.assertAlmostEqual(sh.days["2026-12-23"]["reach"][0], 0.80, places=2)
        lines = [
            "2026-12-23 10:00:00 [leak] Snapback leak on lx: peak +0.62, 70ms after release, lasted 8ms (release took 20ms)",
            "2026-12-23 10:05:00 [ok] Profile active: Fox",
            "2026-12-23 10:06:00 [leak] Snapback leak on lx: peak +0.60, 65ms after release, lasted 7ms (release took 20ms)",
        ]
        self.assertEqual(len(health.recent_leaks(lines)), 1)


if __name__ == "__main__":
    unittest.main()
