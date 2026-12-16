"""Recent inputs as short lines with frame counts, like a fighting game's input display."""
ARROWS = {(0, 0): "·", (1, 0): "→", (-1, 0): "←", (0, 1): "↑", (0, -1): "↓",
          (1, 1): "↗", (-1, 1): "↖", (1, -1): "↘", (-1, -1): "↙"}
NAMES = [(0x1000, "A"), (0x2000, "B"), (0x4000, "X"), (0x8000, "Y"), (0x0200, "Z"), (0x0010, "St")]


def describe(x, y, lt, rt, buttons):
    d = ARROWS[((x >= 0.2875) - (x <= -0.2875), (y >= 0.2875) - (y <= -0.2875))]
    b = [n for m, n in NAMES if buttons & m]
    for v, n in ((lt, "L"), (rt, "R")):
        if v >= 0.95:
            b.append(n)
        elif v >= 0.17:
            b.append(n.lower())       # light press
    return (d + " " + "+".join(b)).strip()


class InputLog:
    def __init__(self, size=12):
        self.size, self.rows = size, []      # newest last: [text, frames]

    def update(self, x, y, lt, rt, buttons):
        t = describe(x, y, lt, rt, int(buttons))
        if self.rows and self.rows[-1][0] == t:
            self.rows[-1][1] += 1
        else:
            self.rows.append([t, 1])
            del self.rows[:-self.size]
