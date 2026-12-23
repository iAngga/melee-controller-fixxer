"""Multi-controller presets, lightweight USB/HID hardware detection, and double-input advice.

No external dependencies: uses Windows Raw Input API via ctypes when available, and gracefully
returns an empty list on non-Windows systems.
"""
import ctypes
import sys

# Tested starting presets keyed by controller family.
# Each preset tunes snapback, deadzone, reach, and GameCube octagon gate for that hardware.
CONTROLLER_PRESETS = {
    "8BitDo Ultimate 2C": {
        "note": "Hall-effect sticks with brisk spring rebound (0.50–0.63). Tight center, GC octagon.",
        "settings": {
            "filter_on": 1, "window_ms": 100, "intent": 0.70, "fast_ms": 55, "cfilter_on": 1,
            "center_dz": 0.03, "reach": 0.97, "gate_mode": 1, "oct_diag": 0.70,
            "trig_full": 0.85, "trig_dead": 0.05,
        },
    },
    "Xbox Series / One": {
        "note": "ALPS potentiometer sticks. Slightly wider center deadzone, balanced snapback window.",
        "settings": {
            "filter_on": 1, "window_ms": 90, "intent": 0.65, "fast_ms": 50, "cfilter_on": 1,
            "center_dz": 0.05, "reach": 0.96, "gate_mode": 1, "oct_diag": 0.70,
            "trig_full": 0.85, "trig_dead": 0.05,
        },
    },
    "Hall-Effect Pad (GameSir / Gulikit / Flydigi)": {
        "note": "Low-drift magnetic sticks with snappy return to center.",
        "settings": {
            "filter_on": 1, "window_ms": 105, "intent": 0.70, "fast_ms": 55, "cfilter_on": 1,
            "center_dz": 0.03, "reach": 0.98, "gate_mode": 1, "oct_diag": 0.70,
            "trig_full": 0.85, "trig_dead": 0.04,
        },
    },
    "DualSense / DS4 (via XInput bridge)": {
        "note": "Smooth circular housing with lighter stick return. Works via DS4Windows or Steam XInput.",
        "settings": {
            "filter_on": 1, "window_ms": 85, "intent": 0.60, "fast_ms": 48, "cfilter_on": 1,
            "center_dz": 0.04, "reach": 0.97, "gate_mode": 1, "oct_diag": 0.70,
            "trig_full": 0.82, "trig_dead": 0.05,
        },
    },
    "Generic XInput Pad": {
        "note": "Safe universal defaults for any Windows XInput controller. Run Calibration to dial in.",
        "settings": {
            "filter_on": 1, "window_ms": 100, "intent": 0.68, "fast_ms": 55, "cfilter_on": 1,
            "center_dz": 0.05, "reach": 0.96, "gate_mode": 1, "oct_diag": 0.70,
            "trig_full": 0.85, "trig_dead": 0.05,
        },
    },
}

# Known USB Vendor ID / Product ID mappings -> (Display Name, Preset Key)
KNOWN_VID_PID = {
    (0x2DC8, 0x310A): ("8BitDo Ultimate 2C", "8BitDo Ultimate 2C"),
    (0x2DC8, 0x310B): ("8BitDo Ultimate 2C Wireless", "8BitDo Ultimate 2C"),
    (0x2DC8, 0x3016): ("8BitDo Ultimate Wireless", "8BitDo Ultimate 2C"),
    (0x2DC8, 0x301B): ("8BitDo Ultimate 2.4G", "8BitDo Ultimate 2C"),
    (0x045E, 0x0B12): ("Xbox Series X|S Controller", "Xbox Series / One"),
    (0x045E, 0x0B13): ("Xbox Series X|S (Bluetooth)", "Xbox Series / One"),
    (0x045E, 0x02EA): ("Xbox One S Controller", "Xbox Series / One"),
    (0x045E, 0x02FD): ("Xbox One S (Bluetooth)", "Xbox Series / One"),
    (0x045E, 0x02FF): ("Xbox One Controller", "Xbox Series / One"),
    (0x045E, 0x028E): ("Xbox 360 Controller", "Xbox Series / One"),
    (0x054C, 0x0CE6): ("Sony DualSense", "DualSense / DS4 (via XInput bridge)"),
    (0x054C, 0x0DF2): ("Sony DualSense Edge", "DualSense / DS4 (via XInput bridge)"),
    (0x054C, 0x09CC): ("Sony DualShock 4", "DualSense / DS4 (via XInput bridge)"),
    (0x054C, 0x05C4): ("Sony DualShock 4", "DualSense / DS4 (via XInput bridge)"),
}

KNOWN_VENDORS = {
    0x2DC8: ("8BitDo Controller", "8BitDo Ultimate 2C"),
    0x045E: ("Xbox Controller", "Xbox Series / One"),
    0x3537: ("GameSir Controller", "Hall-Effect Pad (GameSir / Gulikit / Flydigi)"),
    0x2F24: ("Gulikit Controller", "Hall-Effect Pad (GameSir / Gulikit / Flydigi)"),
    0x04B4: ("Flydigi Controller", "Hall-Effect Pad (GameSir / Gulikit / Flydigi)"),
    0x054C: ("PlayStation Controller", "DualSense / DS4 (via XInput bridge)"),
    0x0E6F: ("PDP Xbox Controller", "Xbox Series / One"),
    0x20D6: ("PowerA Controller", "Generic XInput Pad"),
    0x0F0D: ("HORI Controller", "Generic XInput Pad"),
}

# ViGEm virtual Xbox 360 pad VID/PID (045E:028E) is ignored when flagged or matched against virtual devices.
VIRTUAL_HINTS = ("vigem", "vjoy", "virtual")


def identify_vid_pid(vid, pid):
    """Map a USB VID/PID pair to (friendly_name, preset_key)."""
    if (vid, pid) in KNOWN_VID_PID:
        return KNOWN_VID_PID[(vid, pid)]
    if vid in KNOWN_VENDORS:
        return KNOWN_VENDORS[vid]
    return (f"XInput Controller ({vid:04X}:{pid:04X})", "Generic XInput Pad")


def detect_connected_controllers():
    """Return list of connected physical HID gamepads via Windows Raw Input (<5 ms)."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes

    class RAWINPUTDEVICELIST(ctypes.Structure):
        _fields_ = [("hDevice", wintypes.HANDLE), ("dwType", wintypes.DWORD)]

    class RID_DEVICE_INFO_HID(ctypes.Structure):
        _fields_ = [
            ("dwVendorId", wintypes.DWORD),
            ("dwProductId", wintypes.DWORD),
            ("dwVersionNumber", wintypes.DWORD),
            ("usUsagePage", ctypes.c_ushort),
            ("usUsage", ctypes.c_ushort),
        ]

    class RID_DEVICE_INFO_UNION(ctypes.Union):
        _fields_ = [("hid", RID_DEVICE_INFO_HID), ("_pad", ctypes.c_ubyte * 32)]

    class RID_DEVICE_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("dwType", wintypes.DWORD),
            ("u", RID_DEVICE_INFO_UNION),
        ]

    RIM_TYPEHID = 2
    RIDI_DEVICENAME = 0x20000007
    RIDI_DEVICEINFO = 0x2000000B

    u32 = ctypes.windll.user32
    count = wintypes.UINT(0)
    if u32.GetRawInputDeviceList(None, ctypes.byref(count), ctypes.sizeof(RAWINPUTDEVICELIST)) != 0 or count.value == 0:
        return []
    arr = (RAWINPUTDEVICELIST * count.value)()
    if u32.GetRawInputDeviceList(arr, ctypes.byref(count), ctypes.sizeof(RAWINPUTDEVICELIST)) == 0xFFFFFFFF:
        return []

    found = []
    seen = set()
    for dev in arr:
        if dev.dwType != RIM_TYPEHID:
            continue
        info = RID_DEVICE_INFO(cbSize=ctypes.sizeof(RID_DEVICE_INFO))
        sz = wintypes.UINT(ctypes.sizeof(RID_DEVICE_INFO))
        if u32.GetRawInputDeviceInfoW(dev.hDevice, RIDI_DEVICEINFO, ctypes.byref(info), ctypes.byref(sz)) == 0xFFFFFFFF:
            continue
        hid = info.u.hid
        # UsagePage 0x01 (Generic Desktop), Usage 0x05 (Gamepad) or 0x04 (Joystick)
        if hid.usUsagePage != 0x01 or hid.usUsage not in (0x04, 0x05):
            continue
        nlen = wintypes.UINT(0)
        u32.GetRawInputDeviceInfoW(dev.hDevice, RIDI_DEVICENAME, None, ctypes.byref(nlen))
        path = ""
        if nlen.value > 0:
            buf = ctypes.create_unicode_buffer(nlen.value)
            u32.GetRawInputDeviceInfoW(dev.hDevice, RIDI_DEVICENAME, buf, ctypes.byref(nlen))
            path = buf.value
        low = path.lower()
        if any(h in low for h in VIRTUAL_HINTS) or "ig_00" in low and (hid.dwVendorId, hid.dwProductId) == (0x045E, 0x028E):
            # Skip ViGEmBus emulated X360 device if path hints virtual
            if any(h in low for h in VIRTUAL_HINTS):
                continue
        key = (int(hid.dwVendorId), int(hid.dwProductId))
        if key in seen:
            continue
        seen.add(key)
        name, preset = identify_vid_pid(key[0], key[1])
        found.append({
            "vid": key[0],
            "pid": key[1],
            "name": name,
            "preset": preset,
            "path": path,
        })
    return found


def double_input_status(vslot, hidhide_ok):
    """Return (level, headline, detail) explaining double-input safety for Dolphin."""
    if vslot < 0:
        return (
            "warn",
            "Virtual controller not active",
            "Install ViGEmBus so Melee Tuner can output a dedicated virtual XInput pad to Slippi Dolphin.",
        )
    if hidhide_ok:
        return (
            "ok",
            "HidHide detected",
            f"Port 1 in Dolphin should use XInput/{vslot}/Gamepad. If you use HidHide, hide your physical pad from Slippi Dolphin and keep Melee Tuner allowed.",
        )
    return (
        "info",
        "Check Dolphin port assignment",
        f"In Slippi Dolphin, set Port 1 to XInput/{vslot}/Gamepad and leave other ports unassigned so your real controller does not send duplicate inputs. Optional: install HidHide to hide the physical pad completely.",
    )
