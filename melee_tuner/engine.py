"""Engine bridge (separate process from the GUI so UI painting never delays input).

Reads the physical XInput controller -> snapback filter + Melee stick shaping -> virtual Xbox 360 pad (ViGEm).
If ViGEmBus is not installed yet, the engine automatically runs in Live Preview mode so the controller
visualizer, oscilloscope, calibration, stick health, and trainer still work right away.
"""
import ctypes
import multiprocessing as mp
import time

from .snapback_filter import AxisFilter, FilterConfig, LeakDetector, shape_stick, shape_trigger, outer_gain
from .remap_macro import BITS, GC_FACE, Remapper
from .laser import LaserAssist
from .gate import shape_gate, snap_notches2, notches_from, WD_Y, SD_Y, FF_ANG, MD_X, FFS_X

SETTINGS = {  # key: (default, min, max, label)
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
SIDX = {k: i for i, k in enumerate(SKEYS)}
NOTCH_KEYS = ["notch_diag", "notch_wd", "wd_y", "notch_sd", "sd_y", "notch_ff", "ff_ang",
              "notch_cust", "notch_ang", "gate_mode", "oct_diag", "notch_md", "md_x", "notch_ffs", "ffs_x"]
NOTCH_IDXS = tuple(SIDX[k] for k in NOTCH_KEYS)

# Pre-bound integer indices for zero-lookup 1650 Hz hot loop
_I_FILTER_ON = SIDX["filter_on"]
_I_WINDOW_MS = SIDX["window_ms"]
_I_INTENT = SIDX["intent"]
_I_FAST_MS = SIDX["fast_ms"]
_I_CFILTER_ON = SIDX["cfilter_on"]
_I_CENTER_DZ = SIDX["center_dz"]
_I_SNAP_DEG = SIDX["snap_deg"]
_I_CSNAP_DEG = SIDX["csnap_deg"]
_I_REACH = SIDX["reach"]
_I_TRIG_FULL = SIDX["trig_full"]
_I_TRIG_DEAD = SIDX["trig_dead"]
_I_RUMBLE = SIDX["rumble"]
_I_GATE_MODE = SIDX["gate_mode"]
_I_OCT_DIAG = SIDX["oct_diag"]
_I_NOTCH_ON = SIDX["notch_on"]
_I_NOTCH_SNAP = SIDX["notch_snap"]
_I_HOTKEYS = SIDX["hotkeys"]
_I_LASER_ON = SIDX["laser_on"]
_I_LASER_SIDE = SIDX["laser_side"]
_I_LS_BTN = SIDX["ls_btn"]
_I_LS_LEVEL = SIDX["ls_level"]
_I_MACRO_ON = SIDX["macro_on"]
_I_JUMPSQUAT = SIDX["jumpsquat"]

STATE = ["running", "connected", "slot", "vslot", "bat_type", "bat_level", "in_hz", "loop_hz",
         "blocked", "leaks", "lasers",
         "rlx", "rly", "rrx", "rry", "olx", "oly", "orx", "ory",
         "rlt", "rrt", "olt", "ort", "buttons", "obuttons",
         "lat_proc", "lat_vig", "lat_vig_max", "ctl_int", "ctl_int_min",
         "vigem_ok"] \
    + [f"p{i}" for i in range(16)] + [f"d{i}" for i in range(16)]      # per button: presses, double clicks
BOUNCE_MS = 25      # a new press this soon after the release is the switch, not the finger
SI = {k: i for i, k in enumerate(STATE)}

# Pre-bound state indices for hot loop
_S_RUNNING = SI["running"]
_S_CONNECTED = SI["connected"]
_S_SLOT = SI["slot"]
_S_VSLOT = SI["vslot"]
_S_VIGEM_OK = SI["vigem_ok"]
_S_RLX, _S_RLY, _S_RRX, _S_RRY = SI["rlx"], SI["rly"], SI["rrx"], SI["rry"]
_S_OLX, _S_OLY, _S_ORX, _S_ORY = SI["olx"], SI["oly"], SI["orx"], SI["ory"]
_S_RLT, _S_RRT, _S_OLT, _S_ORT = SI["rlt"], SI["rrt"], SI["olt"], SI["ort"]
_S_BUTTONS, _S_OBUTTONS = SI["buttons"], SI["obuttons"]
_S_BLOCKED, _S_LEAKS, _S_LASERS = SI["blocked"], SI["leaks"], SI["lasers"]
_S_P0, _S_D0 = SI["p0"], SI["d0"]

HIST = 2000  # 2 seconds, 1 sample/ms: raw lx, out lx, raw ly, out ly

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


_XINPUT_DLL = None


def _xi():
    global _XINPUT_DLL
    if _XINPUT_DLL is None:
        _XINPUT_DLL = ctypes.windll.xinput1_4
    return _XINPUT_DLL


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


def engine_main(settings, state, hist, hidx, events, stop, remap, settings_gen=None):
    """Run in a dedicated high-priority process started by the GUI."""
    def put(k, v):
        state[SI[k]] = v

    def event(kind, text):
        try:
            events.put_nowait((kind, text))
        except Exception:
            pass

    before = {s for s in range(4) if read(s)}
    pad = None
    vslot = -1
    try:
        import vgamepad as vg
        pad = vg.VX360Gamepad()
    except Exception as e:  # ViGEmBus driver missing or unavailable -> run in Live Preview mode
        put("vigem_ok", 0)
        put("vslot", -1)
        err_str = str(e)
        if "VIGEM_ERROR_BUS_NOT_FOUND" in err_str or "vigem" in err_str.lower():
            event("preview", "Virtual controller driver (ViGEmBus) is not installed. Running in Live Preview mode.")
        else:
            event("preview", f"Virtual controller unavailable ({err_str}). Running in Live Preview mode.")
    else:
        time.sleep(0.35)
        vslots = {s for s in range(4) if read(s)} - before
        vslot = min(vslots) if vslots else -1
        put("vigem_ok", 1)
        put("vslot", vslot)
        event("info", f"Virtual controller active on XInput/{vslot}. Select it in Slippi Dolphin.")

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

    if pad is not None:
        def on_rumble(client, target, large_motor, small_motor, led_number, user_data):
            s = cur["slot"]
            if s is None:
                return
            on = settings[_I_RUMBLE] >= 0.5
            vib = XINPUT_VIBRATION(large_motor * 257 if on else 0, small_motor * 257 if on else 0)
            _xi().XInputSetState(s, ctypes.byref(vib))

        try:
            pad.register_notification(callback_function=on_rumble)
        except Exception:
            pass

    # Local zero-allocation snapshot of settings refreshed only when modified
    n_settings = len(SKEYS)
    s_cache = [settings[i] for i in range(n_settings)]
    last_gen = -1
    poll_div = 0

    def S_cached(k):
        return s_cache[SIDX[k]]

    cfg = FilterConfig(window_ms=s_cache[_I_WINDOW_MS], intent_min=s_cache[_I_INTENT], fast_ms=s_cache[_I_FAST_MS])
    fl_lx, fl_ly, fl_rx, fl_ry = AxisFilter(cfg), AxisFilter(cfg), AxisFilter(cfg), AxisFilter(cfg)
    det_lx, det_ly, det_rx, det_ry = LeakDetector(), LeakDetector(), LeakDetector(), LeakDetector()
    notch_key = tuple(s_cache[i] for i in NOTCH_IDXS)
    notch_list = notches_from(S_cached)

    blocked = leaks = 0
    last_report = None
    last_pkt = None
    pkt_count = loops = 0
    last_sec = 0.0
    last_hist_ms = -1
    bat_prev = None
    t0 = time.perf_counter()
    state[_S_RUNNING] = 1
    rm = Remapper()
    laser = LaserAssist()
    btn_prev, btn_up = 0, [-1e9] * 16
    proc_us = []
    vig_us = []
    ints = []
    last_change = None
    last_vig = 0.0
    probe_t = None
    probe_rep = None

    b_mask_b = 1 << GC_FACE["B"]
    b_mask_lb = 1 << BITS["LB"]
    xi_get = _xi().XInputGetState
    xi_state = XINPUT_STATE()
    xi_ref = ctypes.byref(xi_state)
    vs_state = XINPUT_STATE()
    vs_ref = ctypes.byref(vs_state)

    if slot is None:
        if pad is not None:
            event("warn", "Physical controller not detected. Plug in or power on your controller.")
        else:
            event("info", "Waiting for physical controller for Live Preview.")
        state[_S_CONNECTED] = 0
    else:
        state[_S_CONNECTED] = 1
        state[_S_SLOT] = slot

    try:
        parent = mp.parent_process()
        parent_check = 0
        while not stop.is_set():
            parent_check += 1
            if parent_check >= 2000:          # ~1 s: exit if the GUI died, freeing the virtual pad
                parent_check = 0
                if parent is not None and not parent.is_alive():
                    break
            now_perf = time.perf_counter()
            t = (now_perf - t0) * 1000.0
            loops += 1

            # Refresh local settings snapshot only when generation changes (or every 16 loops if no gen counter)
            need_sync = False
            if settings_gen is not None:
                g_val = settings_gen.value
                if g_val != last_gen:
                    last_gen = g_val
                    need_sync = True
            else:
                poll_div += 1
                if poll_div >= 16:
                    poll_div = 0
                    for idx in range(n_settings):
                        if settings[idx] != s_cache[idx]:
                            need_sync = True
                            break
            if need_sync:
                for idx in range(n_settings):
                    s_cache[idx] = settings[idx]
                cfg = FilterConfig(window_ms=s_cache[_I_WINDOW_MS],
                                   intent_min=s_cache[_I_INTENT],
                                   fast_ms=s_cache[_I_FAST_MS])
                fl_lx.cfg = fl_ly.cfg = fl_rx.cfg = fl_ry.cfg = cfg
                nk = tuple(s_cache[i] for i in NOTCH_IDXS)
                if nk != notch_key:
                    notch_key = nk
                    notch_list = notches_from(S_cached)

            cur_slot = cur["slot"]
            if cur_slot is None or xi_get(cur_slot, xi_ref) != 0:
                if state[_S_CONNECTED]:
                    state[_S_CONNECTED] = 0
                    event("warn", "Controller disconnected. Output to Dolphin neutralized.")
                    if pad is not None:
                        pad.reset()
                        pad.update()
                    last_report = None
                    bat_prev = None
                    probe_t = None
                    det_lx.reset(); det_ly.reset(); det_rx.reset(); det_ry.reset()
                ns = find_real(cur_slot)
                if ns is not None:
                    cur["slot"] = ns
                    state[_S_SLOT] = ns
                    state[_S_CONNECTED] = 1
                    bt, _ = battery(ns)
                    event("ok", f"Controller connected on XInput/{ns} ({BAT_TYPES.get(bt, bt)}).")
                time.sleep(0.1)
                continue

            g = xi_state.Gamepad
            t_read = time.perf_counter()
            if xi_state.dwPacketNumber != last_pkt:
                last_pkt = xi_state.dwPacketNumber
                pkt_count += 1
                if last_change is not None:
                    dt = (t_read - last_change) * 1000.0
                    if dt < 50.0:
                        ints.append(dt)
                last_change = t_read

            rlx = max(-1.0, g.sThumbLX / 32767.0)
            rly = max(-1.0, g.sThumbLY / 32767.0)
            rrx = max(-1.0, g.sThumbRX / 32767.0)
            rry = max(-1.0, g.sThumbRY / 32767.0)

            filt_on = s_cache[_I_FILTER_ON] >= 0.5
            cfilt_on = filt_on and (s_cache[_I_CFILTER_ON] >= 0.5)
            reach = s_cache[_I_REACH]
            intent = s_cache[_I_INTENT]
            leak_lvl = 0.2875 * reach

            # Main stick X
            was = fl_lx.holding
            olx = fl_lx.update(rlx, t)
            if not filt_on:
                olx = rlx
                fl_lx.holding = False
            elif fl_lx.holding and not was:
                blocked += 1
            lk = det_lx.update(olx, t, leak_lvl, intent) if filt_on else det_lx.reset()
            if lk:
                leaks += 1
                event("leak", f"Snapback leak on lx: peak {lk[0]:+.2f}, {lk[1]:.0f}ms after release, "
                              f"lasted {lk[2]:.0f}ms (release took {lk[3]:.0f}ms)")

            # Main stick Y
            was = fl_ly.holding
            oly = fl_ly.update(rly, t)
            if not filt_on:
                oly = rly
                fl_ly.holding = False
            elif fl_ly.holding and not was:
                blocked += 1
            lk = det_ly.update(oly, t, leak_lvl, intent) if filt_on else det_ly.reset()
            if lk:
                leaks += 1
                event("leak", f"Snapback leak on ly: peak {lk[0]:+.2f}, {lk[1]:.0f}ms after release, "
                              f"lasted {lk[2]:.0f}ms (release took {lk[3]:.0f}ms)")

            # C-stick X / Y
            was = fl_rx.holding
            orx = fl_rx.update(rrx, t)
            if not cfilt_on:
                orx = rrx
                fl_rx.holding = False
            elif fl_rx.holding and not was:
                blocked += 1
            lk = det_rx.update(orx, t, leak_lvl, intent) if cfilt_on else det_rx.reset()
            if lk:
                leaks += 1
                event("leak", f"Snapback leak on rx: peak {lk[0]:+.2f}, {lk[1]:.0f}ms after release, "
                              f"lasted {lk[2]:.0f}ms (release took {lk[3]:.0f}ms)")

            was = fl_ry.holding
            ory = fl_ry.update(rry, t)
            if not cfilt_on:
                ory = rry
                fl_ry.holding = False
            elif fl_ry.holding and not was:
                blocked += 1
            lk = det_ry.update(ory, t, leak_lvl, intent) if cfilt_on else det_ry.reset()
            if lk:
                leaks += 1
                event("leak", f"Snapback leak on ry: peak {lk[0]:+.2f}, {lk[1]:.0f}ms after release, "
                              f"lasted {lk[2]:.0f}ms (release took {lk[3]:.0f}ms)")

            gm = int(round(s_cache[_I_GATE_MODE]))
            gd = s_cache[_I_OCT_DIAG]
            cdz = s_cache[_I_CENTER_DZ]
            olx, oly = outer_gain(*shape_stick(olx, oly, cdz, s_cache[_I_SNAP_DEG]), reach)
            olx, oly = shape_gate(olx, oly, gm, gd)
            if s_cache[_I_NOTCH_ON] >= 0.5:
                olx, oly = snap_notches2(olx, oly, notch_list, s_cache[_I_NOTCH_SNAP])

            orx, ory = outer_gain(*shape_stick(orx, ory, cdz, s_cache[_I_CSNAP_DEG]), reach)
            orx, ory = shape_gate(orx, ory, gm, gd)

            t_full = s_cache[_I_TRIG_FULL]
            t_dead = s_cache[_I_TRIG_DEAD]
            olt = shape_trigger(g.bLeftTrigger, t_full, t_dead)
            ort = shape_trigger(g.bRightTrigger, t_full, t_dead)

            wbtn = g.wButtons
            changed = wbtn ^ btn_prev
            if changed:
                for bi in range(16):
                    if changed >> bi & 1:
                        if wbtn >> bi & 1:
                            state[_S_P0 + bi] += 1
                            if t - btn_up[bi] < BOUNCE_MS:
                                state[_S_D0 + bi] += 1
                        else:
                            btn_up[bi] = t
                btn_prev = wbtn

            src = wbtn
            lsb = int(s_cache[_I_LS_BTN])
            if lsb >= 0 and src >> lsb & 1:
                src &= ~(1 << lsb)
                ort = max(ort, int(s_cache[_I_LS_LEVEL] * 255 + 0.5))
            obtn, olt, ort = rm.apply(src, olt, ort, remap, s_cache[_I_MACRO_ON] >= 0.5, s_cache[_I_JUMPSQUAT], t)
            if s_cache[_I_HOTKEYS] >= 0.5 and wbtn & 0x0020:
                obtn &= ~0xF01F   # Back held: hotkey combo, keep A/B/X/Y/Start/D-pad out of the game
            if s_cache[_I_LASER_ON] >= 0.5:
                olx, hide_lb = laser.update(olx, oly, bool(obtn & b_mask_b),
                                            bool(obtn & b_mask_lb), s_cache[_I_LASER_SIDE], t)
                if hide_lb:
                    obtn &= ~b_mask_lb

            if pad is not None:
                rep = (obtn, olt, ort, denorm(olx), denorm(oly), denorm(orx), denorm(ory))
                if rep != last_report:
                    last_report = rep
                    r = pad.report
                    (r.wButtons, r.bLeftTrigger, r.bRightTrigger,
                     r.sThumbLX, r.sThumbLY, r.sThumbRX, r.sThumbRY) = rep
                    pad.update()
                    t_sent = time.perf_counter()
                    proc_us.append((t_sent - t_read) * 1e6)
                    # Non-blocking ViGEm round-trip probe: arm and check on subsequent ticks
                    if vslot >= 0 and probe_t is None and t - last_vig > 200.0:
                        last_vig = t
                        probe_t = t_read
                        probe_rep = rep
                if probe_t is not None and vslot >= 0:
                    elapsed_s = time.perf_counter() - probe_t
                    if elapsed_s >= 0.006:
                        probe_t = None
                    elif xi_get(vslot, vs_ref) == 0:
                        vg_pad = vs_state.Gamepad
                        if (vg_pad.wButtons == probe_rep[0] and vg_pad.sThumbLX == probe_rep[3]
                                and vg_pad.sThumbLY == probe_rep[4]):
                            vig_us.append(elapsed_s * 1e6)
                            probe_t = None
            else:
                proc_us.append((time.perf_counter() - t_read) * 1e6)

            # Publish state to GUI shared memory
            state[_S_RLX], state[_S_RLY] = rlx, rly
            state[_S_RRX], state[_S_RRY] = rrx, rry
            state[_S_OLX], state[_S_OLY] = olx, oly
            state[_S_ORX], state[_S_ORY] = orx, ory
            state[_S_RLT], state[_S_RRT] = g.bLeftTrigger / 255.0, g.bRightTrigger / 255.0
            state[_S_OLT], state[_S_ORT] = olt / 255.0, ort / 255.0
            state[_S_BUTTONS] = wbtn
            state[_S_OBUTTONS] = obtn
            state[_S_BLOCKED], state[_S_LEAKS], state[_S_LASERS] = blocked, leaks, laser.count

            ms = int(t)
            if ms != last_hist_ms:
                last_hist_ms = ms
                i = hidx.value
                base = i * 4
                hist[base], hist[base + 1] = rlx, olx
                hist[base + 2], hist[base + 3] = rly, oly
                hidx.value = (i + 1) % HIST

            if t - last_sec >= 1000.0:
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
                bt, bl = battery(cur_slot)
                put("bat_type", bt)
                put("bat_level", bl)
                if bat_prev is not None and bt != bat_prev and bt != 0:
                    event("warn", f"Connection mode changed: {BAT_TYPES.get(bat_prev, bat_prev)} -> "
                                  f"{BAT_TYPES.get(bt, bt)}.")
                bat_prev = bt
            tick()
    finally:
        if pad is not None:
            try:
                pad.reset()
                pad.update()
            except Exception:
                pass
        state[_S_RUNNING] = 0
        ctypes.windll.winmm.timeEndPeriod(1)
