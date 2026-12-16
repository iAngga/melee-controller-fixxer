"""Bridge: 8BitDo (XInput) -> filter snapback -> controller Xbox virtual (ViGEm).

Pemakaian:
  python snapback_bridge.py --monitor   # cuma baca stick & hitung snapback (tanpa ViGEm)
  python snapback_bridge.py             # jalankan bridge; di Dolphin pilih controller virtual
"""
import argparse
import ctypes
import time

from snapback_filter import AxisFilter, FilterConfig, shape_stick, shape_trigger


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte),
                ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short),
                ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", XINPUT_GAMEPAD)]


xinput = ctypes.windll.xinput1_4


def read(slot):
    st = XINPUT_STATE()
    return st if xinput.XInputGetState(slot, ctypes.byref(st)) == 0 else None


def norm(v):
    return max(-1.0, v / 32767.0)


def denorm(v):
    return int(max(-1.0, min(1.0, v)) * 32767)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--monitor", action="store_true", help="tanpa controller virtual")
    ap.add_argument("--slot", type=int, default=None, help="slot XInput controller asli (0-3)")
    ap.add_argument("--window-ms", type=float, default=100.0,
                    help="berapa lama setelah lepas pantulan dicegat")
    ap.add_argument("--no-calibrate", action="store_true", help="lewati kalibrasi tengah")
    ap.add_argument("--center-dz", type=float, default=0.03, help="deadzone kecil di tengah (0 = mati)")
    ap.add_argument("--snap-deg", type=float, default=6.0, help="kunci ke arah lurus dalam X derajat (0 = mati)")
    ap.add_argument("--trigger-full", type=float, default=0.85,
                    help="trigger lewat batas ini dianggap tekan penuh (1 = mati)")
    ap.add_argument("--verbose", action="store_true", help="cetak setiap snapback yang diblok")
    ap.add_argument("--intent", type=float, default=0.55,
                    help="ambang flick sungguhan ke arah berlawanan (0-1)")
    ap.add_argument("--no-cstick", action="store_true", help="jangan filter C-stick")
    a = ap.parse_args()

    slots = [s for s in range(4) if read(s)]
    if not slots:
        raise SystemExit("Tidak ada controller XInput terdeteksi.")
    slot = a.slot if a.slot is not None else slots[0]
    print(f"Controller asli di slot XInput {slot} (terdeteksi: {slots})")

    cfg = FilterConfig(window_ms=a.window_ms, intent_min=a.intent)
    fl = {k: AxisFilter(cfg) for k in ("lx", "ly", "rx", "ry")}

    pad = None
    if not a.monitor:
        import vgamepad as vg
        pad = vg.VX360Gamepad()
        time.sleep(0.5)
        new = [s for s in range(4) if read(s) and s not in slots]
        print(f"Controller virtual dibuat di slot {new}. Di Dolphin pilih XInput/{new[0] if new else '?'}"
              " (BUKAN slot controller asli).")

    # kalibrasi tengah: stick sering tidak pas 0 saat diam
    off = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
    if not a.no_calibrate:
        print("Kalibrasi: JANGAN sentuh stick 1 detik...")
        acc = {k: [] for k in off}
        for _ in range(200):
            st = read(slot)
            if st:
                g = st.Gamepad
                for k, v in (("lx", g.sThumbLX), ("ly", g.sThumbLY), ("rx", g.sThumbRX), ("ry", g.sThumbRY)):
                    acc[k].append(norm(v))
            time.sleep(0.005)
        for k, vals in acc.items():
            m = sum(vals) / len(vals) if vals else 0.0
            off[k] = m if abs(m) < 0.15 else 0.0  # kalau stick sedang dipegang, abaikan
        print("Offset tengah: " + ", ".join(f"{k} {v:+.3f}" for k, v in off.items()))

    k32 = ctypes.windll.kernel32
    k32.SetPriorityClass(k32.GetCurrentProcess(), 0x80)  # HIGH_PRIORITY_CLASS
    timer = k32.CreateWaitableTimerExW(None, None, 0x2, 0x1F0003)  # high-resolution timer
    due = ctypes.c_longlong(-2500)  # 0.25 ms (satuan 100ns, negatif = relatif)

    def tick():
        if timer:
            k32.SetWaitableTimer(timer, ctypes.byref(due), 0, None, None, 0)
            k32.WaitForSingleObject(timer, 0xFFFFFFFF)
        else:
            time.sleep(0.0005)

    ctypes.windll.winmm.timeBeginPeriod(1)
    last_report = None
    blocked = 0
    leaks = 0
    peaks = {k: (0, -1e9) for k in fl}
    leak_t = {k: -1e9 for k in fl}
    last_sum = 0.0
    last_print = 0.0
    t0 = time.perf_counter()
    try:
        while True:
            st = read(slot)
            t = (time.perf_counter() - t0) * 1000.0
            if st is None:
                time.sleep(0.05)
                continue
            g = st.Gamepad
            raw = {"lx": norm(g.sThumbLX) - off["lx"], "ly": norm(g.sThumbLY) - off["ly"],
                   "rx": norm(g.sThumbRX) - off["rx"], "ry": norm(g.sThumbRY) - off["ry"]}
            out = {}
            for k, v in raw.items():
                if a.no_cstick and k in ("rx", "ry"):
                    out[k] = v
                    continue
                was = fl[k].holding
                out[k] = o = fl[k].update(v, t)
                if fl[k].holding and not was:
                    blocked += 1
                    if a.verbose:
                        print(f"[{t/1000:8.2f}s] diblok {k} (raw {v:+.2f})")
                # deteksi yang lolos: nilai > ambang tilt Melee ke arah berlawanan dari puncak barusan
                if abs(o) >= 0.5:
                    peaks[k] = ((o > 0) - (o < 0), t)
                ps, pt = peaks[k]
                if ps and 0.28 <= abs(o) < cfg.intent_min and ((o > 0) - (o < 0)) == -ps \
                        and t - pt < cfg.window_ms and t - leak_t[k] > 50:
                    leak_t[k] = t
                    leaks += 1
                    print(f"[{t/1000:8.2f}s] LOLOS {k}: {o:+.2f} ({t-pt:.0f}ms setelah lepas)")
            if t - last_sum > 10000:
                last_sum = t
                print(f"[{t/1000:8.2f}s] 10 detik terakhir dst. total diblok {blocked}, lolos {leaks}")

            out["lx"], out["ly"] = shape_stick(out["lx"], out["ly"], a.center_dz, a.snap_deg)
            out["rx"], out["ry"] = shape_stick(out["rx"], out["ry"], a.center_dz, 0)

            rep = (g.wButtons, shape_trigger(g.bLeftTrigger, a.trigger_full),
                   shape_trigger(g.bRightTrigger, a.trigger_full),
                   denorm(out["lx"]), denorm(out["ly"]), denorm(out["rx"]), denorm(out["ry"]))
            if pad and rep != last_report:  # kirim hanya kalau berubah
                last_report = rep
                r = pad.report
                (r.wButtons, r.bLeftTrigger, r.bRightTrigger,
                 r.sThumbLX, r.sThumbLY, r.sThumbRX, r.sThumbRY) = rep
                pad.update()

            if a.monitor and t - last_print > 500:
                last_print = t
                print(f"stick L ({raw['lx']:+.2f},{raw['ly']:+.2f})  total diblok: {blocked}")
            tick()
    except KeyboardInterrupt:
        print(f"\nSelesai. Total snapback diblok: {blocked}")
    finally:
        ctypes.windll.winmm.timeEndPeriod(1)


if __name__ == "__main__":
    main()
