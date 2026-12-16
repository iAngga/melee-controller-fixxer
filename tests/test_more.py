import os
import struct
import tempfile
import unittest


def make_slp(path, frames):
    """frames: list of (frame, action_state, jx, jy, airborne, lcancel) for port 0."""
    PRE, POST = 0x40, 0x34
    body = bytes([0x35, 7, 0x37]) + struct.pack(">H", PRE) + bytes([0x38]) + struct.pack(">H", POST)
    for f, st, jx, jy, air, lc in frames:
        pre = bytearray(PRE + 1)
        pre[0] = 0x37
        pre[1:7] = struct.pack(">iBB", f, 0, 0)
        pre[0x19:0x21] = struct.pack(">ff", jx, jy)
        post = bytearray(POST + 1)
        post[0] = 0x38
        post[1:7] = struct.pack(">iBB", f, 0, 0)
        post[7] = 1                     # Fox
        post[8:10] = struct.pack(">H", st)
        post[0x2F] = air
        post[0x33] = lc
        body += bytes(pre) + bytes(post)
    with open(path, "wb") as fh:
        fh.write(b"{U\x03raw[$U#l" + struct.pack(">I", len(body)) + body + b"}")


class SlpTests(unittest.TestCase):
    def test_wavedash_flat_and_lcancel(self):
        from melee_tuner.slp import analyze
        fr = []
        t = 0
        def add(st, jx=0.0, jy=0.0, air=0, lc=0, n=1):
            nonlocal t
            for _ in range(n):
                fr.append((t, st, jx, jy, air, lc)); t += 1
        add(14, n=3)                                   # wait
        add(24, n=3)                                   # kneebend
        add(236, 0.95, -0.31, 1)                       # airdodge
        add(43, n=5)                                   # landing special = wavedash
        add(14, n=3)
        add(24, n=3)
        add(236, 0.95, -0.1, 1, n=6)                   # flat airdodge (stays airborne)
        add(14, n=3)
        add(65, air=1, n=3)                            # aerial
        add(70, lc=1, n=2)                             # landing, l-cancel ok
        add(66, air=1, n=3)
        add(71, lc=2, n=2)                             # miss
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "g.slp")
            make_slp(p, fr)
            r = analyze(p)[1]
        self.assertEqual(r["character"], "Fox")
        self.assertEqual(r["wavedashes"], 1)
        self.assertAlmostEqual(r["wavedash_avg_angle"], 18.07, places=1)
        self.assertEqual(r["flat_airdodges"], 1)
        self.assertEqual((r["lcancel_ok"], r["lcancel_total"]), (1, 2))


class SnapTuneTests(unittest.TestCase):
    def test_suggest_from_ringing_release(self):
        import math
        from melee_tuner.snaptune import measure, suggest
        tr = [0.95] * 50 + [0.95 * math.exp(-i / 30) * math.cos(i / 6) for i in range(150)]
        m = measure(tr)
        self.assertGreater(m["rebound_peak"], 0.3)
        s = suggest([m] * 6)
        self.assertGreater(s["window_ms"], m["rebound_end_ms"])
        self.assertGreater(s["intent"], m["rebound_peak"])
        self.assertIsNone(suggest([m] * 2))

    def test_clean_flicks_do_not_weaken_the_filter(self):
        from melee_tuner.snaptune import suggest
        s = suggest([{"release_ms": 5, "rebound_peak": 0.2, "rebound_end_ms": 0}] * 10)
        self.assertGreaterEqual(s["fast_ms"], 55)
        self.assertGreaterEqual(s["window_ms"], 100)


class ShareTests(unittest.TestCase):
    def test_code_roundtrip(self):
        from melee_tuner.share import pack, to_code, from_code
        p = pack("Fox", {"window_ms": 100, "intent": 0.55}, [0] * 20)
        code = to_code(p)
        self.assertTrue(code.startswith("MT1:"))
        self.assertEqual(from_code(code)["settings"]["intent"], 0.55)
        with self.assertRaises(ValueError):
            from_code("hello")


class HistoryTests(unittest.TestCase):
    def test_commit_is_incremental(self):
        from melee_tuner.trainer import Trainer, TrainerHistory
        with tempfile.TemporaryDirectory() as d:
            h = TrainerHistory(os.path.join(d, "h.json"))
            t = Trainer()
            t.drills["Wavedash"].record(True, "")
            h.commit(t, "2026-12-12")
            t.drills["Wavedash"].record(False, "")
            h.commit(t, "2026-12-12")
            self.assertEqual(h.data["2026-12-12"]["Wavedash"], [1, 2])
            self.assertEqual(h.series("Wavedash")[0][1], 50.0)


class HotkeyTests(unittest.TestCase):
    def test_back_plus_a(self):
        from melee_tuner.characters import ComboWatcher
        w = ComboWatcher()
        w.update(0x0020)
        w.update(0x1020)
        self.assertEqual(w.last_hotkey, "A")
        w.update(0x1020)
        self.assertIsNone(w.last_hotkey)


class DolphinSyncTests(unittest.TestCase):
    def test_read_device(self):
        from melee_tuner.dolphin import read_device
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "GCPadNew.ini")
            with open(p, "w") as f:
                f.write("[GCPad1]\nDevice = XInput/2/Gamepad\n[GCPad2]\nDevice = XInput/0/Gamepad\n")
            self.assertEqual(read_device(p, 1), "XInput/2/Gamepad")
            self.assertEqual(read_device(p, 2), "XInput/0/Gamepad")


if __name__ == "__main__":
    unittest.main()
