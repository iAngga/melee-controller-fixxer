"""Engine bridge (proses terpisah dari GUI supaya timing input tidak terganggu).

Baca controller asli (XInput) -> filter snapback + tweak -> controller Xbox virtual (ViGEm).
Komunikasi dengan GUI lewat shared memory (multiprocessing.Array) dan Queue event.
"""
import ctypes
import multiprocessing as mp
import time

from .snapback_filter import AxisFilter, FilterConfig, LeakDetector, shape_stick, shape_trigger, outer_gain
from .remap_macro import BITS, GC_FACE, Remapper
from .laser import LaserAssist
from .gate import shape_gate, snap_notches2, notches_from, WD_Y, SD_Y, FF_ANG, MD_X, FFS_X

SETTINGS = {  # nama: (default, min, max, label)
    "filter_on":  (1, 0, 1, "Snapback filter"),
    "window_ms":  (100, 30, 200, "Rebound block window (ms)"),
    "intent":     (0.70, 0.3, 0.9, "Intent threshold (real flick)"),
    "fast_ms":    (55, 10, 80, "Fast-release threshold (ms)"),
    "cfilter_on": (1, 0, 1, "C-stick filter"),
    "center_dz":  (0.03, 0, 0.15, "Center deadzone"),
    "snap_deg":   (6, 0, 15, "Main stick cardinal snap (deg)"),
    "csnap_deg":  (20, 0, 40, "C-stick cardinal snap (deg)"),
    "reach":      (0.97, 0.8, 1.0, "Full-reach radius"),
    "trig_full":  (0.85, 0.5, 1.0, "Trigger full-press point"),
    "trig_dead":  (0.05, 0, 0.3, "Trigger deadzone"),
    "rumble":     (1, 0, 1, "Forward rumble"),
    "gate_mode":  (1, 0, 2, "Gate shape"),
    "oct_diag":   (0.70, 0.6, 0.8, "Octagon diagonal corner (x=y)"),
    "notch_on":   (0, 0, 1, "Melee virtual notches"),
    "notch_diag": (1, 0, 1, "Diagonal notches (45 deg)"),
    "notch_wd":   (1, 0, 1, "Max-length wavedash notch"),
    "wd_y":       (WD_Y, 0.2875, 0.40, "Wavedash notch height (Y)"),
    "notch_md":   (0, 0, 1, "Min-length wavedash notch"),
    "md_x":       (MD_X, 0.2875, 0.40, "Min wavedash notch width (X)"),
    "notch_sd":   (0, 0, 1, "Shield drop notch"),
    "sd_y":       (SD_Y, 0.6625, 0.6875, "Shield drop height (Y)"),
    "notch_ff":   (0, 0, 1, "Firefox notch, low (near horizontal)"),
    "ff_ang":     (FF_ANG, 5, 40, "Firefox angle (deg above horizontal)"),
    "notch_ffs":  (0, 0, 1, "Firefox notch, steep (near straight up)"),
    "ffs_x":      (FFS_X, 0.2875, 0.50, "Steep firefox width (X): smaller = steeper"),
    "notch_cust": (0, 0, 1, "Custom notch (all 4 quadrants)"),
    "notch_ang":  (30.47, 0, 40, "Custom notch angle (deg)"),
    "notch_snap": (4, 0, 10, "Notch capture radius (deg)"),
    "hotkeys":    (1, 0, 1, "Controller hotkeys (hold Back/Select)"),
    "laser_on":   (0, 0, 1, "Laser assist: B = laser, no accidental side B (BANNED in tournament)"),
    "laser_side": (300, 100, 1000, "Side B after holding the stick fully for (ms)"),
    "ls_btn":     (-1, -1, 15, "Light shield button"),
    "ls_level":   (0.25, 0.17, 0.54, "Light shield strength"),
    "macro_on":   (0, 0, 1, "Enable macros (BANNED in tournament/ranked)"),
    "jumpsquat":  (3, 1, 8, "Character jumpsquat for wavedash (frames)"),
}
SKEYS = list(SETTINGS)
NOTCH_KEYS = ["notch_diag", "notch_wd", "wd_y", "notch_sd", "sd_y", "notch_ff", "ff_ang",
              "notch_cust", "notch_ang", "gate_mode", "oct_diag", "notch_md", "md_x", "notch_ffs", "ffs_x"]

STATE = ["running", "connected", "slot", "vslot", "bat_type", "bat_level", "in_hz", "loop_hz",
         "blocked", "leaks", "lasers",
         "rlx", "rly", "rrx", "rry", "olx", "oly", "orx", "ory",
         "rlt", "rrt", "olt", "ort", "buttons", "obuttons",
         "lat_proc", "lat_vig", "lat_vig_max", "ctl_int", "ctl_int_min"] \
    + [f"p{i}" for i in range(16)] + [f"d{i}" for i in range(16)]      # per button: presses, double clicks
BOUNCE_MS = 25      # a new press this soon after the release is the switch, not the finger
SI = {k: i for i, k in enumerate(STATE)}

HIST = 2000  # 2 detik, 1 sampel/ms: raw lx, out lx, raw ly, out ly

BAT_TYPES = {0: "disconnected", 1: "wired", 2: "battery", 3: "battery", 0xFF: "unknown"}


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte),
                ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short),
                ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", XINPUT_GAMEPAD)]


class XINPUT_VIBRATION(ctypes.Structure):
    _fields_ = [("wLeftMotorSpeed", ctypes.c_ushort), ("wRightMotorSpeed", ctypes.c_ushort)]


class XINPUT_BATTERY(ctypes.Structure):
    _fields_ = [("BatteryType", ctypes.c_ubyte), ("BatteryLevel", ctypes.c_ubyte)]


def _xi():
    return ctypes.windll.xinput1_4


def read(slot):
    st = XINPUT_STATE()
    return st if _xi().XInputGetState(slot, ctypes.byref(st)) == 0 else None


def battery(slot):
    b = XINPUT_BATTERY()
    if _xi().XInputGetBatteryInformation(slot, 0, ctypes.byref(b)) != 0:
        return 0, 0
    return b.BatteryType, b.BatteryLevel


def norm(v):
    return max(-1.0, v / 32767.0)


def denorm(v):
    return int(max(-1.0, min(1.0, v)) * 32767)


def engine_main(settings, state, hist, hidx, events, stop, remap):
    """Dijalankan di proses terpisah oleh GUI."""
    def S(k):
        return settings[SKEYS.index(k)]

    def put(k, v):
        state[SI[k]] = v

    def event(kind, text):
        try:
            events.put_nowait((kind, text))
        except Exception:
            pass

    before = {s for s in range(4) if read(s)}
    try:
        import vgamepad as vg
        pad = vg.VX360Gamepad()
    except Exception as e:  # driver ViGEmBus tidak ada, dll.
        event("error", f"Failed to create virtual controller: {e}")
        return
    time.sleep(0.5)
    vslots = {s for s in range(4) if read(s)} - before
    vslot = min(vslots) if vslots else -1
    put("vslot", vslot)
    event("info", f"Virtual controller active on XInput/{vslot}. Select it in Dolphin.")

    def find_real(prefer):
        cands = [s for s in range(4) if s != vslot and read(s)]
        if prefer in cands:
            return prefer
        return cands[0] if cands else None

    slot = find_real(min(before) if before else 0)
    k32 = ctypes.windll.kernel32
    k32.SetPriorityClass(k32.GetCurrentProcess(), 0x80)
    ctypes.windll.winmm.timeBeginPeriod(1)
    timer = k32.CreateWaitableTimerExW(None, None, 0x2, 0x1F0003)
    due = ctypes.c_longlong(-2500)

    def tick():
        if timer:
            k32.SetWaitableTimer(timer, ctypes.byref(due), 0, None, None, 0)
            k32.WaitForSingleObject(timer, 0xFFFFFFFF)
        else:
            time.sleep(0.0005)

    cur = {"slot": slot}

    def on_rumble(client, target, large_motor, small_motor, led_number, user_data):
        s = cur["slot"]
        if s is None:
            return
        on = S("rumble") >= 0.5
        vib = XINPUT_VIBRATION(large_motor * 257 if on else 0, small_motor * 257 if on else 0)
        _xi().XInputSetState(s, ctypes.byref(vib))

    try:
        pad.register_notification(callback_function=on_rumble)
    except Exception:
        pass

    axes = ("lx", "ly", "rx", "ry")
    sig = None
    fl = {}
    det = {k: LeakDetector() for k in axes}
    blocked = leaks = 0
    last_report = None
    last_pkt = None
    pkt_count = loops = 0
    last_sec = 0.0
    last_hist_ms = -1
    bat_prev = None
    t0 = time.perf_counter()
    put("running", 1)
    rm = Remapper()
    laser = LaserAssist()
    btn_prev, btn_up = 0, [-1e9] * 16
    notch_key, notch_list = None, []
    proc_us = []
    vig_us = []
    ints = []
    last_change = None
    last_vig = 0.0

    if slot is None:
        event("warn", "Physical controller not detected. Plug in / power on the controller.")
        put("connected", 0)
    else:
        put("connected", 1)
        put("slot", slot)

    try:
        parent = mp.parent_process()
        parent_check = 0
        while not stop.is_set():
            parent_check += 1
            if parent_check >= 2000:          # ~1 s: exit if the GUI died (force-closed), freeing the virtual pad
                parent_check = 0
                if parent is not None and not parent.is_alive():
                    break
            t = (time.perf_counter() - t0) * 1000.0
            loops += 1

            # setting berubah -> bangun ulang filter
            s_now = tuple(settings[:])
            if s_now != sig:
                sig = s_now
                cfg = FilterConfig(window_ms=S("window_ms"), intent_min=S("intent"), fast_ms=S("fast_ms"))
                for k in axes:
                    if k not in fl:
                        fl[k] = AxisFilter(cfg)
                    fl[k].cfg = cfg

            st = read(cur["slot"]) if cur["slot"] is not None else None
            if st is None:
                if state[SI["connected"]]:
                    put("connected", 0)
                    event("warn", "Controller DISCONNECTED! Output to Dolphin neutralized.")
                    pad.reset()
                    pad.update()
                    last_report = None
                    bat_prev = None
                    for d in det.values():
                        d.reset()
                ns = find_real(cur["slot"])
                if ns is not None:
                    cur["slot"] = ns
                    put("slot", ns)
                    put("connected", 1)
                    bt, _ = battery(ns)
                    event("ok", f"Controller reconnected (XInput/{ns}, mode: {BAT_TYPES.get(bt, bt)}).")
                time.sleep(0.1)
                continue

            g = st.Gamepad
            t_read = time.perf_counter()
            if st.dwPacketNumber != last_pkt:
                last_pkt = st.dwPacketNumber
                pkt_count += 1
                if last_change is not None:
                    dt = (t_read - last_change) * 1000
                    if dt < 50:  # hanya saat stick/tombol terus bergerak
                        ints.append(dt)
                last_change = t_read

            raw = {"lx": norm(g.sThumbLX), "ly": norm(g.sThumbLY),
                   "rx": norm(g.sThumbRX), "ry": norm(g.sThumbRY)}
            out = {}
            for k, v in raw.items():
                on = S("filter_on") >= 0.5 and (k in ("lx", "ly") or S("cfilter_on") >= 0.5)
                was = fl[k].holding
                o = fl[k].update(v, t)
                if not on:
                    o = v
                    fl[k].holding = False
                out[k] = o
                if fl[k].holding and not was:
                    blocked += 1
                # level: the value that leaves Melee's deadzone once the reach gain is applied
                lk = det[k].update(o, t, 0.2875 * S("reach"), S("intent")) if on else det[k].reset()
                if lk:
                    leaks += 1
                    event("leak", f"Snapback leak on {k}: peak {lk[0]:+.2f}, {lk[1]:.0f}ms after release, "
                                  f"lasted {lk[2]:.0f}ms (release took {lk[3]:.0f}ms)")

            reach = S("reach")
            gm, gd = int(round(S("gate_mode"))), S("oct_diag")
            lx, ly = outer_gain(*shape_stick(out["lx"], out["ly"], S("center_dz"), S("snap_deg")), reach)
            lx, ly = shape_gate(lx, ly, gm, gd)
            if S("notch_on") >= 0.5:
                if notch_key != (nk := tuple(settings[SKEYS.index(n)] for n in NOTCH_KEYS)):
                    notch_key, notch_list = nk, notches_from(S)
                lx, ly = snap_notches2(lx, ly, notch_list, S("notch_snap"))
            out["lx"], out["ly"] = lx, ly
            rx, ry = outer_gain(*shape_stick(out["rx"], out["ry"], S("center_dz"), S("csnap_deg")), reach)
            out["rx"], out["ry"] = shape_gate(rx, ry, gm, gd)
            olt = shape_trigger(g.bLeftTrigger, S("trig_full"), S("trig_dead"))
            ort = shape_trigger(g.bRightTrigger, S("trig_full"), S("trig_dead"))
            changed = g.wButtons ^ btn_prev
            if changed:
                for bi in range(16):
                    if changed >> bi & 1:
                        if g.wButtons >> bi & 1:
                            state[SI["p0"] + bi] += 1
                            if t - btn_up[bi] < BOUNCE_MS:
                                state[SI["d0"] + bi] += 1
                        else:
                            btn_up[bi] = t
                btn_prev = g.wButtons
            src, lsb = g.wButtons, int(S("ls_btn"))
            if lsb >= 0 and src >> lsb & 1:
                src &= ~(1 << lsb)            # this button is only light shield now
                ort = max(ort, int(S("ls_level") * 255 + 0.5))
            obtn, olt, ort = rm.apply(src, olt, ort, remap, S("macro_on") >= 0.5, S("jumpsquat"), t)
            if S("hotkeys") >= 0.5 and g.wButtons & 0x0020:
                obtn &= ~0xF01F   # Back held: hotkey combo, keep A/B/X/Y/Start/D-pad out of the game
            if S("laser_on") >= 0.5:
                out["lx"], hide_lb = laser.update(out["lx"], out["ly"], bool(obtn & (1 << GC_FACE["B"])),
                                                  bool(obtn & (1 << BITS["LB"])), S("laser_side"), t)
                if hide_lb:
                    obtn &= ~(1 << BITS["LB"])

            rep = (obtn, olt, ort, denorm(out["lx"]), denorm(out["ly"]),
                   denorm(out["rx"]), denorm(out["ry"]))
            if rep != last_report:
                last_report = rep
                r = pad.report
                (r.wButtons, r.bLeftTrigger, r.bRightTrigger,
                 r.sThumbLX, r.sThumbLY, r.sThumbRX, r.sThumbRY) = rep
                pad.update()
                t_sent = time.perf_counter()
                proc_us.append((t_sent - t_read) * 1e6)
                # round-trip ViGEm: kapan Windows melihat nilai baru di controller virtual
                if vslot >= 0 and t - last_vig > 200:
                    last_vig = t
                    while time.perf_counter() - t_read < 0.005:
                        vs = read(vslot)
                        if vs and vs.Gamepad.wButtons == rep[0] and vs.Gamepad.sThumbLX == rep[3] \
                                and vs.Gamepad.sThumbLY == rep[4]:
                            vig_us.append((time.perf_counter() - t_read) * 1e6)
                            break

            # state untuk GUI
            for k in axes:
                state[SI["r" + k]] = raw[k]
                state[SI["o" + k]] = out[k]
            state[SI["rlt"]], state[SI["rrt"]] = g.bLeftTrigger / 255, g.bRightTrigger / 255
            state[SI["olt"]], state[SI["ort"]] = olt / 255, ort / 255
            state[SI["buttons"]] = g.wButtons
            state[SI["obuttons"]] = obtn
            state[SI["blocked"]], state[SI["leaks"]], state[SI["lasers"]] = blocked, leaks, laser.count

            ms = int(t)
            if ms != last_hist_ms:
                last_hist_ms = ms
                i = hidx.value
                base = i * 4
                hist[base], hist[base + 1] = raw["lx"], out["lx"]
                hist[base + 2], hist[base + 3] = raw["ly"], out["ly"]
                hidx.value = (i + 1) % HIST

            if t - last_sec >= 1000:
                put("in_hz", pkt_count)
                put("loop_hz", loops)
                if proc_us:
                    put("lat_proc", sum(proc_us) / len(proc_us))
                if vig_us:
                    put("lat_vig", sum(vig_us) / len(vig_us))
                    put("lat_vig_max", max(vig_us))
                if ints:
                    put("ctl_int", sum(ints) / len(ints))
                    put("ctl_int_min", min(ints))
                proc_us.clear(); vig_us.clear(); ints.clear()
                pkt_count = loops = 0
                last_sec = t
                bt, bl = battery(cur["slot"])
                put("bat_type", bt)
                put("bat_level", bl)
                if bat_prev is not None and bt != bat_prev and bt != 0:
                    event("warn", f"Connection mode changed: {BAT_TYPES.get(bat_prev, bat_prev)} -> "
                                  f"{BAT_TYPES.get(bt, bt)}.")
                bat_prev = bt
            tick()
    finally:
        try:
            pad.reset()
            pad.update()
        except Exception:
            pass
        put("running", 0)
        ctypes.windll.winmm.timeEndPeriod(1)
