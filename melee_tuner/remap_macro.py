"""Remap tombol dan macro (dipisah supaya bisa dites tanpa controller)."""

FRAME_MS = 1000 / 60

# bit tombol XInput
BITS = {"D-Up": 0, "D-Down": 1, "D-Left": 2, "D-Right": 3, "Start": 4, "Back": 5,
        "L-Stick click": 6, "R-Stick click": 7, "LB": 8, "RB (Z)": 9,
        "A": 12, "B": 13, "X": 14, "Y": 15}
BIT_NAMES = {v: k for k, v in BITS.items()}

# slot di array remap
OUT_BITS = list(BITS.values())          # 0..15: output tombol -> sumber
LT_FULL, RT_FULL = 16, 17                # tombol yang menekan trigger penuh
MACRO_SH, MACRO_WD = 18, 19              # tombol pemicu macro
REMAP_LEN = 20

# Dolphin reads the virtual pad with this face-button layout (dolphin.STANDARD_MAP):
# GameCube button -> virtual Xbox button. Everything shown to the user is in GameCube names.
GC_FACE = {"A": BITS["A"], "B": BITS["X"], "X": BITS["Y"], "Y": BITS["B"]}
JUMP_BIT = GC_FACE["X"]


def to_gc(buttons):
    """Virtual-pad bits -> same bits, but A/B/X/Y mean the GameCube buttons the game receives."""
    out = buttons & ~0xF000
    for name, bit in GC_FACE.items():
        if buttons & (1 << bit):
            out |= 1 << BITS[name]
    return out


def default_remap():
    r = [-1] * REMAP_LEN
    for b in OUT_BITS:
        r[b] = b
    return r


class Remapper:
    def __init__(self):
        self.macro = None   # (jenis, waktu mulai)
        self.prev = 0

    def apply(self, buttons, lt, rt, remap, macros_on, jumpsquat, t):
        """Kembalikan (buttons, lt, rt) setelah remap + macro."""
        src = buttons
        mask = 0
        if macros_on:
            for slot, kind in ((MACRO_SH, "sh"), (MACRO_WD, "wd")):
                b = int(remap[slot])
                if b >= 0:
                    mask |= 1 << b
                    if src & (1 << b) and not self.prev & (1 << b) and self.macro is None:
                        self.macro = (kind, t)
        self.prev = src
        src &= ~mask

        out = 0
        for ob in OUT_BITS:
            sb = int(remap[ob])
            if sb >= 0 and src & (1 << sb):
                out |= 1 << ob
        if int(remap[LT_FULL]) >= 0 and src & (1 << int(remap[LT_FULL])):
            lt = 255
        if int(remap[RT_FULL]) >= 0 and src & (1 << int(remap[RT_FULL])):
            rt = 255

        if self.macro:
            kind, t0 = self.macro
            f = (t - t0) / FRAME_MS
            if f < 1:                       # frame 0: lompat
                out |= 1 << JUMP_BIT
            if kind == "sh" and f >= 2:
                self.macro = None
            elif kind == "wd":
                if jumpsquat <= f < jumpsquat + 2:   # akhir jumpsquat: airdodge (R penuh)
                    rt = 255
                elif f >= jumpsquat + 2:
                    self.macro = None
        return out, lt, rt
