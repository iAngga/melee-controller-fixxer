import unittest
from melee_tuner.remap_macro import Remapper, default_remap, BITS, MACRO_SH, MACRO_WD, RT_FULL, FRAME_MS, GC_FACE, JUMP_BIT, to_gc


class T(unittest.TestCase):
    def test_identity(self):
        r = Remapper()
        self.assertEqual(r.apply(1 << BITS["A"], 10, 20, default_remap(), 0, 3, 0), (1 << BITS["A"], 10, 20))

    def test_swap(self):
        m = default_remap(); m[BITS["X"]] = BITS["RB (Z)"]; m[BITS["RB (Z)"]] = BITS["X"]
        out, _, _ = Remapper().apply(1 << BITS["RB (Z)"], 0, 0, m, 0, 3, 0)
        self.assertEqual(out, 1 << BITS["X"])

    def test_button_to_full_trigger(self):
        m = default_remap(); m[RT_FULL] = BITS["LB"]
        self.assertEqual(Remapper().apply(1 << BITS["LB"], 0, 0, m, 0, 3, 0)[2], 255)

    def test_shorthop(self):
        m = default_remap(); m[MACRO_SH] = BITS["D-Down"]
        r = Remapper(); held = 1 << BITS["D-Down"]
        seq = [r.apply(held, 0, 0, m, 1, 3, i * FRAME_MS)[0] for i in range(4)]
        X = 1 << JUMP_BIT
        self.assertEqual([bool(s & X) for s in seq], [True, False, False, False])
        self.assertFalse(seq[0] & held)  # tombol pemicu tidak ikut diteruskan

    def test_gamecube_names_match_dolphin_map(self):
        from melee_tuner.dolphin import STANDARD_MAP
        for gc, bit in GC_FACE.items():
            xbox = next(n for n, b in BITS.items() if b == bit)
            self.assertEqual(STANDARD_MAP[f"Buttons/{gc}"], f"`Button {xbox}`")

    def test_gc_b_from_physical_x_reaches_game_as_b(self):
        m = default_remap(); m[GC_FACE["B"]] = BITS["X"]
        out, _, _ = Remapper().apply(1 << BITS["X"], 0, 0, m, 0, 3, 0)
        self.assertEqual(to_gc(out), 1 << BITS["B"])

    def test_wavedash(self):
        m = default_remap(); m[MACRO_WD] = BITS["D-Up"]
        r = Remapper()
        rts = [r.apply(1 << BITS["D-Up"], 0, 0, m, 1, 3, i * FRAME_MS)[2] for i in range(7)]
        self.assertEqual(rts, [0, 0, 0, 255, 255, 0, 0])


if __name__ == "__main__":
    unittest.main()
