import struct
import tempfile
import os
import unittest
from melee_tuner.input_log import InputLog, describe
from melee_tuner.slp import ReplayStats, game_start, my_code, my_port


def slp_file(d, name, players, truncated=False):
    """players: {port index: (external char, code)}"""
    p = bytearray(0x2F9)
    p[0] = 0x36
    for k in range(4):
        p[0x66 + 0x24 * k] = 3
    for k, (ch, code) in players.items():
        p[0x65 + 0x24 * k], p[0x66 + 0x24 * k] = ch, 0
        c = code.replace("#", "＃").encode("shift_jis")
        p[0x221 + 10 * k:0x221 + 10 * k + len(c)] = c
    raw = bytes([0x35, 4, 0x36]) + struct.pack(">H", len(p) - 1) + bytes(p)
    if truncated:
        raw = raw[:200]
    f = os.path.join(d, name)
    with open(f, "wb") as o:
        o.write(b"{U\x03raw[$U#l" + struct.pack(">I", 0) + raw)      # length 0 = still recording
    return f


class ReplayTests(unittest.TestCase):
    def test_live_game_character(self):
        with tempfile.TemporaryDirectory() as d:
            a = slp_file(d, "a.slp", {0: (2, "FOE#1"), 1: (20, "ME#123")})
            b = slp_file(d, "b.slp", {0: (20, "ME#123"), 1: (9, "BAR#2")})
            code = my_code([a, b])
            self.assertEqual(code, "ME#123")
            self.assertEqual([game_start(f)[my_port(game_start(f), code)]["char"] for f in (a, b)], ["Falco"] * 2)
            with self.assertRaises(ValueError):
                game_start(slp_file(d, "c.slp", {0: (2, "")}, truncated=True))

    def test_port_unclear(self):
        self.assertIsNone(my_port({1: {"code": "", "human": True}, 2: {"code": "", "human": True}}, None))
        self.assertEqual(my_port({1: {"code": "", "human": True}, 2: {"code": "", "human": False}}, "X#1"), 1)
        self.assertIsNone(my_port({1: {"code": "FOE#1", "human": True}}, "ME#1"))

    def test_weekly(self):
        with tempfile.TemporaryDirectory() as d:
            s = ReplayStats(os.path.join(d, "s.json"))
            g = dict(wavedashes=3, flat_airdodges=1, wavelands=0, lcancel_ok=5, lcancel_total=10, frames=1, t=1765850000)
            s.games = {"a": g, "b": dict(g, lcancel_ok=10), "c": None}
            w = s.weekly()
            self.assertEqual([round(x[1]) for x in w["L-cancel"] + w["Wavedash"]], [75, 75])


class InputLogTests(unittest.TestCase):
    def test_rows(self):
        self.assertEqual(describe(1, -0.5, 0.25, 1.0, 0x2000), "↘ B+l+R")
        log = InputLog(2)
        for _ in range(3):
            log.update(0, 0, 0, 0, 0)
        log.update(1, 0, 0, 0, 0x1000)
        log.update(1, 0, 0, 0, 0)
        self.assertEqual(log.rows, [["→ A", 1], ["→", 1]])


if __name__ == "__main__":
    unittest.main()
