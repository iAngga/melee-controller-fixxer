"""Melee Controller Tuner - GUI.

Jalankan:  python melee_controller_gui.py
Engine input jalan di proses terpisah, GUI hanya menampilkan dan mengatur setting.
"""
import json
import math
import multiprocessing as mp
import os
import sys
import queue
import subprocess
import time
import tkinter as tk
from tkinter import ttk

from .engine import SETTINGS, SKEYS, SI, HIST, BAT_TYPES, engine_main
from .gate import GATE_NAMES, gate_radius, notches_from, NOTCH_PRESETS
from . import dolphin
from .remap_macro import BITS, BIT_NAMES, LT_FULL, RT_FULL, MACRO_SH, MACRO_WD, REMAP_LEN, GC_FACE, default_remap

# a release build (PyInstaller) keeps data/ next to the exe
ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
LOGDIR = os.path.join(DATA, "logs")
EXPORTS = os.path.join(ROOT, "exports")
PROFILE = os.path.join(DATA, "profile.json")
LOGFILE = os.path.join(LOGDIR, "tuner.log")
for _d in (DATA, LOGDIR, EXPORTS):
    os.makedirs(_d, exist_ok=True)

BG, PANEL, FG, DIM = "#0f1117", "#181b24", "#e8eaf0", "#8a90a2"
CARD, LINE, ACCENT = "#20242f", "#2a2f3d", "#7c6cff"
FONT, MONO = "Segoe UI", "Consolas"
RAW, OUT = "#ff8a3d", "#36d6e7"        # before = oranye, after = cyan
WARN, OK = "#e5484d", "#46c37b"
GATE = {"tilt": "#3a3f50", "dash": "#4b5167"}

BTN = {"A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000, "START": 0x0010,
       "LB": 0x0100, "RB": 0x0200, "UP": 0x0001, "DOWN": 0x0002, "LEFT": 0x0004, "RIGHT": 0x0008}


def toast(title, text):
    """Notifikasi Windows (tetap muncul di atas Dolphin). Teks lewat env, bukan disusun ke script."""
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
          "ContentType = WindowsRuntime] > $null;"
          "$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
          "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
          "$n=$t.GetElementsByTagName('text');"
          "$n.Item(0).AppendChild($t.CreateTextNode($env:T_TITLE)) > $null;"
          "$n.Item(1).AppendChild($t.CreateTextNode($env:T_TEXT)) > $null;"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
          "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($t))")
    env = dict(os.environ, T_TITLE=title, T_TEXT=text)
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], env=env,
                         creationflags=0x08000000)
    except Exception:
        pass


class App:
    def __init__(self, root):
        self.root = root
        root.title("Melee Controller Tuner - 8BitDo")
        root.configure(bg=BG)
        root.geometry("1280x820")
        root.minsize(900, 600)
        try:
            root.state("zoomed")
        except tk.TclError:
            pass

        self.settings = mp.Array("d", [SETTINGS[k][0] for k in SKEYS], lock=False)
        self.state = mp.Array("d", len(SI), lock=False)
        self.hist = mp.Array("f", HIST * 4, lock=False)
        self.hidx = mp.Value("i", 0, lock=False)
        self.remap = mp.Array("i", default_remap(), lock=False)
        self.events = mp.Queue(200)
        self.stop = mp.Event()
        self.proc = None
        self.vars = {}
        self.session_log = []
        self.change_pending = None
        self.load_profile(silent=True)

        self.build()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.start()
        self.loop()

    # ---------- UI ----------
    def build(self):
        st = ttk.Style()
        st.theme_use("clam")
        st.configure(".", background=PANEL, foreground=FG, fieldbackground=CARD,
                     font=(FONT, 10), bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL)
        st.configure("TLabel", background=PANEL, foreground=FG)
        for w in ("TCheckbutton", "TRadiobutton"):
            st.configure(w, background=CARD, foreground=FG, indicatorbackground=BG,
                         indicatorforeground=ACCENT, focuscolor=CARD, padding=(2, 3))
            st.map(w, background=[("active", CARD)], indicatorbackground=[("selected", ACCENT)],
                   foreground=[("active", "white")])
        st.configure("Horizontal.TScale", background=ACCENT, troughcolor=BG, borderwidth=0,
                     sliderthickness=14, gripcount=0, lightcolor=ACCENT, darkcolor=ACCENT)
        st.map("Horizontal.TScale", background=[("active", "#9d91ff")])
        st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
        st.configure("TNotebook.Tab", background=BG, foreground=DIM, padding=(16, 8),
                     font=(FONT, 10, "bold"), borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", "white")])
        st.configure("Vertical.TScrollbar", background=CARD, troughcolor=PANEL, arrowcolor=DIM,
                     borderwidth=0, relief="flat")
        st.configure("TCombobox", fieldbackground=BG, background=LINE, foreground="white", arrowcolor="white",
                     selectbackground=BG, selectforeground="white", padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", "white")],
               selectbackground=[("readonly", BG)], selectforeground=[("readonly", "white")],
               background=[("active", "#363c4e"), ("readonly", LINE)])
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.font", (FONT, 10))
        self.root.option_add("*TCombobox*Listbox.background", CARD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.undo_stack = []
        self.root.bind_all("<Control-z>", lambda e: self.undo())
        self.root.bind_all("<Control-Z>", lambda e: self.undo())

        self.banner = tk.Label(self.root, text="", bg=WARN, fg="white", font=("Segoe UI", 12, "bold"))

        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(top, text="◆ MELEE TUNER", bg=BG, fg=ACCENT, font=(FONT, 13, "bold")).pack(side="left", padx=(0, 14))
        self.btn_run = self.mkbtn(top, "■  Stop", self.toggle, "danger")
        self.btn_run.pack(side="left")
        self.status = tk.Label(top, text="", bg=BG, fg=FG, font=(FONT, 10))
        self.status.pack(side="left", padx=12)
        tk.Label(top, text="● before (raw)", bg=BG, fg=RAW, font=("Segoe UI", 10, "bold")).pack(side="right", padx=6)
        tk.Label(top, text="● after (filter)", bg=BG, fg=OUT, font=("Segoe UI", 10, "bold")).pack(side="right", padx=6)
        self.top = top

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=PANEL, width=400)
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)

        self.pad = tk.Canvas(left, height=400, bg=PANEL, highlightthickness=0)
        self.pad.pack(fill="x")
        self.graph = tk.Canvas(left, height=240, bg=PANEL, highlightthickness=0)
        self.graph.pack(fill="x", pady=(12, 0))

        logf = tk.Frame(left, bg=PANEL)
        logf.pack(fill="both", expand=True, pady=(12, 0))
        self.stats = tk.Label(logf, text="", bg=PANEL, fg=FG, anchor="w", font=(FONT, 11, "bold"))
        self.stats.pack(fill="x", padx=14, pady=(10, 6))
        self.log = tk.Listbox(logf, bg=BG, fg=FG, height=6, font=(MONO, 10), activestyle="none",
                              highlightthickness=0, borderwidth=0, selectbackground=CARD)
        self.log.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        nb = ttk.Notebook(right)
        nb.pack(fill="both", expand=True)
        twrap = tk.Frame(nb, bg=PANEL)
        sc_cv = tk.Canvas(twrap, bg=PANEL, highlightthickness=0)
        sb = ttk.Scrollbar(twrap, orient="vertical", command=sc_cv.yview)
        sc_cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        sc_cv.pack(side="left", fill="both", expand=True)
        tset = tk.Frame(sc_cv, bg=PANEL)
        win = sc_cv.create_window(0, 0, window=tset, anchor="nw")
        tset.bind("<Configure>", lambda e: sc_cv.configure(scrollregion=sc_cv.bbox("all")))
        sc_cv.bind("<Configure>", lambda e: sc_cv.itemconfigure(win, width=e.width))
        sc_cv.bind_all("<MouseWheel>", lambda e: sc_cv.yview_scroll(int(-e.delta / 120), "units"))
        trem = tk.Frame(nb, bg=PANEL)
        tlat = tk.Frame(nb, bg=PANEL)
        nb.add(twrap, text="Settings")
        nb.add(trem, text="Remap / Macro")
        nb.add(tlat, text="Latency")
        tdol = tk.Frame(nb, bg=PANEL)
        nb.add(tdol, text="Dolphin")
        self.build_dolphin(tdol)
        self.build_remap(trem)
        self.build_latency(tlat)
        # setting
        hdr = tk.Frame(tset, bg=PANEL)
        hdr.pack(fill="x", padx=12, pady=(12, 2))
        tk.Label(hdr, text="Settings", bg=PANEL, fg="white", font=(FONT, 14, "bold")).pack(side="left")
        self.btn_undo = self.mkbtn(hdr, "↶  Undo", self.undo, "ghost")
        self.btn_undo.pack(side="right")
        tk.Label(tset, text="Applied live · Ctrl+Z undo · double-click a slider to reset it",
                 bg=PANEL, fg=DIM, font=(FONT, 9)).pack(anchor="w", padx=12, pady=(0, 6))
        groups = [("Snapback filter", ["filter_on", "window_ms", "intent", "fast_ms", "cfilter_on"]),
                  ("Stick shaping", ["center_dz", "snap_deg", "csnap_deg", "reach"]),
                  ("Gate", ["gate_mode", "oct_diag"]),
                  ("Notches", ["notch_on", "_presets", "notch_snap", "notch_diag", "notch_wd", "wd_y",
                               "notch_md", "md_x", "notch_sd", "sd_y", "notch_ff", "ff_ang", "notch_ffs", "ffs_x", "notch_cust", "notch_ang"]),
                  ("Triggers & rumble", ["trig_full", "trig_dead", "rumble"]),
                  ("Macros", ["macro_on", "jumpsquat"])]
        for title, keys in groups:
            card = tk.Frame(tset, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill="x", padx=12, pady=6)
            th = tk.Frame(card, bg=CARD)
            th.pack(fill="x", padx=12, pady=(10, 4))
            tk.Frame(th, bg=ACCENT, width=3, height=14).pack(side="left", padx=(0, 8))
            tk.Label(th, text=title.upper(), bg=CARD, fg=ACCENT, font=(FONT, 9, "bold")).pack(side="left")
            for k in keys:
                self.build_setting(card, k)
            tk.Frame(card, bg=CARD, height=8).pack()

        card = tk.Frame(tset, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", padx=12, pady=6)
        th = tk.Frame(card, bg=CARD)
        th.pack(fill="x", padx=12, pady=(10, 4))
        tk.Frame(th, bg=ACCENT, width=3, height=14).pack(side="left", padx=(0, 8))
        tk.Label(th, text="EXPORT REPORT", bg=CARD, fg=ACCENT, font=(FONT, 9, "bold")).pack(side="left")
        self.exp = {}
        for key, label, on in (("log", "Full event log (this session)", 1),
                               ("changes", "Setting change history", 1),
                               ("settings", "Current settings + remap", 1),
                               ("latency", "Latency & filter stats", 1),
                               ("alltime", "Include older sessions (whole log file)", 0)):
            v = tk.IntVar(value=on)
            ttk.Checkbutton(card, text=label, variable=v).pack(anchor="w", padx=12, pady=1)
            self.exp[key] = v
        self.mkbtn(card, "⇪  Export report", self.export_report, "primary").pack(fill="x", padx=12, pady=(6, 12))

        bf = tk.Frame(tset, bg=PANEL)
        bf.pack(fill="x", padx=12, pady=10)
        self.mkbtn(bf, "💾  Save", self.save_profile, "primary").pack(side="left", fill="x", expand=True)
        self.mkbtn(bf, "Load", lambda: self.load_profile(apply_ui=True)).pack(side="left", fill="x", expand=True, padx=6)
        self.mkbtn(bf, "Defaults", self.reset_default).pack(side="left", fill="x", expand=True)
        tk.Label(tset, text="Tip: in Slippi Dolphin select the virtual controller\n(XInput/N in the status bar), Dead Zone 0%.",
                 bg=PANEL, fg=DIM, justify="left", font=(FONT, 9)).pack(anchor="w", padx=12, pady=(0, 12))

    def build_setting(self, card, k):
        if k == "_presets":
            tk.Label(card, text="Presets (click to apply, then fine-tune below)", bg=CARD, fg=DIM,
                     font=(FONT, 8)).pack(anchor="w", padx=12, pady=(6, 2))
            names = list(NOTCH_PRESETS) + ["Off"]
            for r0 in range(0, len(names), 3):
                row = tk.Frame(card, bg=CARD)
                row.pack(fill="x", padx=12, pady=2)
                for nm in names[r0:r0 + 3]:
                    b = self.mkbtn(row, nm, lambda nm=nm: self.apply_notch_preset(nm), "chip")
                    b.pack(side="left", fill="x", expand=True, padx=(0, 4))
            return
        d, lo, hi, label = SETTINGS[k]
        i = SKEYS.index(k)
        if k == "gate_mode":
            v = tk.IntVar(value=int(self.settings[i]))
            seg = tk.Frame(card, bg=CARD)
            seg.pack(fill="x", padx=12, pady=(4, 6))
            self.gate_btns = []
            for gi, gn in enumerate(GATE_NAMES):
                b = tk.Label(seg, text=gn.replace("GameCube ", "GC "), font=(FONT, 9, "bold"), cursor="hand2",
                             padx=6, pady=6)
                b.pack(side="left", fill="x", expand=True, padx=(0 if gi == 0 else 4, 0))
                b.bind("<Button-1>", lambda e, gi=gi, v=v: (self.push_undo(), v.set(gi), self.set(k, gi), self.paint_gate()))
                self.gate_btns.append(b)
            self.vars[k] = v
            self.paint_gate()
            return
        if lo == 0 and hi == 1 and isinstance(d, int):
            v = tk.IntVar(value=int(self.settings[i]))
            ttk.Checkbutton(card, text=label, variable=v,
                            command=lambda: self.on_toggle(k, v)).pack(anchor="w", padx=12, pady=1)
        else:
            v = tk.DoubleVar(value=self.settings[i])
            row = tk.Frame(card, bg=CARD)
            row.pack(fill="x", padx=12, pady=(6, 0))
            tk.Label(row, text=label, bg=CARD, fg=FG, font=(FONT, 9)).pack(side="left")
            val = tk.Label(row, text="", bg=BG, fg=OUT, font=(MONO, 9, "bold"), padx=6)
            val.pack(side="right")
            sc = ttk.Scale(card, from_=lo, to=hi, variable=v,
                           command=lambda _=None: self.set(k, v.get(), val))
            sc.pack(fill="x", padx=12, pady=(2, 0))
            sc.bind("<ButtonPress-1>", lambda e: self.push_undo(), add="+")
            sc.bind("<Double-Button-1>", lambda e: self.after_reset(k, v, val), add="+")
            self.vals = getattr(self, "vals", {})
            self.vals[k] = val
            self.set(k, v.get(), val)
        self.vars[k] = v

    def apply_notch_preset(self, name):
        self.push_undo()
        if name == "Off":
            self.set("notch_on", 0)
        else:
            d, wd, sd, ff, cu, ang, md, ffs = NOTCH_PRESETS[name]
            for k, v in (("notch_on", 1), ("notch_diag", d), ("notch_wd", wd), ("notch_sd", sd),
                         ("notch_ff", ff), ("notch_cust", cu), ("notch_md", md),
                         ("notch_ffs", ffs)):
                self.set(k, v)
            if ang is not None:
                self.set("notch_ang", ang)
        self.sync_ui()
        self.add_log("change", f"Notch preset: {name}")

    def mkbtn(self, parent, text, cmd, kind="normal"):
        pal = {"chip": (BG, LINE, FG), "normal": (LINE, "#363c4e", FG), "primary": (ACCENT, "#9387ff", "white"),
               "danger": ("#3a1f25", "#552a33", "#ff8b8f"), "ghost": (CARD, LINE, FG)}[kind]
        b = tk.Label(parent, text=text, bg=pal[0], fg=pal[2], font=(FONT, 10, "bold"),
                     padx=14, pady=7, cursor="hand2")
        b.bind("<Enter>", lambda e: b.config(bg=pal[1]))
        b.bind("<Leave>", lambda e: b.config(bg=pal[0]))
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def paint_gate(self):
        cur = int(self.vars["gate_mode"].get())
        for gi, b in enumerate(self.gate_btns):
            b.config(bg=ACCENT if gi == cur else BG, fg="white" if gi == cur else DIM)

    # ---------- export ----------
    def export_report(self):
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        fn = os.path.join(EXPORTS, "report_" + time.strftime("%Y-%m-%d_%H-%M-%S") + ".txt")
        on = {k: v.get() for k, v in self.exp.items()}
        if on["alltime"] and os.path.exists(LOGFILE):
            with open(LOGFILE, encoding="utf-8") as f:
                lines = f.read().splitlines()
        else:
            lines = list(self.session_log)
        out = [f"Melee Controller Tuner report", f"Generated: {now}", ""]
        if on["settings"]:
            out += ["== Current settings =="]
            out += [f"  {SETTINGS[k][3]:<45} {self.settings[i]:g}   (default {SETTINGS[k][0]:g})"
                    for i, k in enumerate(SKEYS)]
            out += [f"  remap: {list(self.remap)}", ""]
        if on["latency"]:
            s = self.state
            out += ["== Latency & filter stats ==",
                    f"  engine processing  : {s[SI['lat_proc']]:.0f} us",
                    f"  virtual round-trip : {s[SI['lat_vig']]:.0f} us (max {s[SI['lat_vig_max']]:.0f})",
                    f"  controller interval: {s[SI['ctl_int']]:.2f} ms (min {s[SI['ctl_int_min']]:.2f})",
                    f"  engine loop        : {int(s[SI['loop_hz']])} Hz",
                    f"  snapbacks blocked  : {int(s[SI['blocked']])}, leaked: {int(s[SI['leaks']])}", ""]
        if on["changes"]:
            out += ["== Setting changes =="] + ["  " + l for l in lines if "[change]" in l or "Undo" in l
                                               or "reset" in l.lower()] + [""]
        if on["log"]:
            out += ["== Event log =="] + ["  " + l for l in lines if "[change]" not in l] + [""]
        with open(fn, "w", encoding="utf-8") as f:
            f.write("\n".join(out))
        self.add_log("ok", f"Report exported: exports/{os.path.basename(fn)}")
        try:
            os.startfile(EXPORTS)
        except OSError:
            pass

    # ---------- undo ----------
    def snapshot(self):
        return tuple(self.settings[i] for i in range(len(SKEYS)))

    def push_undo(self):
        snap = self.snapshot()
        if not self.undo_stack or self.undo_stack[-1] != snap:
            self.undo_stack.append(snap)
            del self.undo_stack[:-100]

    def on_toggle(self, k, v):
        new = v.get()
        self.settings[SKEYS.index(k)] = 1 - new   # simpan state lama dulu
        self.push_undo()
        self.set(k, new)

    def after_reset(self, k, v, val):
        # dobel-klik: kembalikan slider ke default (setelah event klik bawaan selesai)
        def go():
            self.set(k, SETTINGS[k][0], val)
            v.set(self.settings[SKEYS.index(k)])
            self.add_log("info", f"{SETTINGS[k][3]} reset to default ({SETTINGS[k][0]:g}).")
        self.root.after(1, go)
        return "break"

    def undo(self):
        cur = self.snapshot()
        while self.undo_stack and self.undo_stack[-1] == cur:
            self.undo_stack.pop()
        if not self.undo_stack:
            self.add_log("info", "Nothing to undo.")
            return
        snap = self.undo_stack.pop()
        changed = [SETTINGS[k][3] for i, k in enumerate(SKEYS) if snap[i] != cur[i]]
        for i, v in enumerate(snap):
            self.settings[i] = v
        self.sync_ui()
        self.add_log("info", "Undo: " + ", ".join(changed))

    def build_remap(self, f):
        tk.Label(f, text="Button remap (output <- physical)", bg=PANEL, fg="white",
                 font=(FONT, 14, "bold")).pack(anchor="w", padx=10, pady=(10, 4))
        choices = ["(none)"] + list(BITS)
        self.combos = {}

        def row(slot, label):
            r = tk.Frame(f, bg=PANEL)
            r.pack(fill="x", padx=10, pady=1)
            tk.Label(r, text=label, bg=PANEL, fg=DIM, width=20, anchor="w", font=("Segoe UI", 9)).pack(side="left")
            cb = ttk.Combobox(r, values=choices, state="readonly", width=14)
            cb.pack(side="right")
            cb.bind("<<ComboboxSelected>>", lambda e, slot=slot, cb=cb: self.set_remap(slot, cb.get()))
            self.combos[slot] = cb

        for name, bit in {**BITS, **GC_FACE}.items():   # A/B/X/Y = GameCube buttons
            row(bit, f"{name}")
        row(LT_FULL, "L full press (shield)")
        row(RT_FULL, "R full press (shield)")
        tk.Label(f, text="Macros  (BANNED in tournament & ranked)", bg=PANEL, fg=WARN,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(10, 2))
        row(MACRO_SH, "Short hop")
        row(MACRO_WD, "Wavedash (aim with stick)")
        tk.Label(f, text="Turn on 'Enable macros' and set jumpsquat\nin Settings. Jumpsquat: Fox 3, Falco 5,\n"
                 "Marth 4, Sheik 3, Puff 5, Peach 5, Falcon 4.", bg=PANEL, fg=DIM, justify="left",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=10, pady=4)
        self.mkbtn(f, "Reset remap", self.reset_remap).pack(anchor="w", padx=10, pady=6)
        self.sync_remap()

    def set_remap(self, slot, name):
        self.remap[slot] = BITS.get(name, -1)

    def reset_remap(self):
        for i, v in enumerate(default_remap()):
            self.remap[i] = v
        self.sync_remap()

    def sync_remap(self):
        for slot, cb in self.combos.items():
            b = int(self.remap[slot])
            cb.set(BIT_NAMES.get(b, "(none)"))

    def build_dolphin(self, f):
        tk.Label(f, text="Apply to Slippi Dolphin", bg=PANEL, fg="white",
                 font=(FONT, 14, "bold")).pack(anchor="w", padx=12, pady=(12, 2))
        tk.Label(f, text="Writes the ideal pad config into Dolphin's GCPadNew.ini.\n"
                 "Remap and macros stay in this app; Dolphin gets the\nvirtual pad with a standard layout.",
                 bg=PANEL, fg=DIM, justify="left", font=(FONT, 9)).pack(anchor="w", padx=12, pady=(0, 6))
        card = tk.Frame(f, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", padx=12, pady=6)
        self.dol_cfgs = dolphin.found_configs()
        r = tk.Frame(card, bg=CARD); r.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(r, text="Target", bg=CARD, fg=FG, font=(FONT, 9)).pack(side="left")
        self.dol_target = ttk.Combobox(r, state="readonly", width=24,
                                       values=[n for n, _ in self.dol_cfgs] or ["(Dolphin config not found)"])
        self.dol_target.current(0)
        self.dol_target.pack(side="right")
        r = tk.Frame(card, bg=CARD); r.pack(fill="x", padx=12, pady=4)
        tk.Label(r, text="Port", bg=CARD, fg=FG, font=(FONT, 9)).pack(side="left")
        self.dol_port = ttk.Combobox(r, state="readonly", width=4, values=["1", "2", "3", "4"])
        self.dol_port.current(0)
        self.dol_port.pack(side="right")
        self.dol_vars = {}
        for key, label, lo, hi, d in (("radius", "Main stick radius", 50, 100, dolphin.IDEAL_RADIUS),
                                      ("c_radius", "C-stick radius", 50, 100, dolphin.IDEAL_RADIUS),
                                      ("trig", "Trigger digital threshold", 50, 100, 95)):
            row = tk.Frame(card, bg=CARD); row.pack(fill="x", padx=12, pady=(6, 0))
            tk.Label(row, text=label, bg=CARD, fg=FG, font=(FONT, 9)).pack(side="left")
            val = tk.Label(row, text=str(d), bg=BG, fg=OUT, font=(MONO, 9, "bold"), padx=6)
            val.pack(side="right")
            v = tk.DoubleVar(value=d)
            ttk.Scale(card, from_=lo, to=hi, variable=v,
                      command=lambda _=None, v=v, val=val: val.config(text=str(round(v.get())))).pack(fill="x", padx=12)
            self.dol_vars[key] = v
        self.dol_std = tk.IntVar(value=1)
        self.dol_walk = tk.IntVar(value=1)
        ttk.Checkbutton(card, text="Standard button mapping", variable=self.dol_std).pack(anchor="w", padx=12, pady=(8, 1))
        ttk.Checkbutton(card, text="LB = walk modifier (50% stick)", variable=self.dol_walk).pack(anchor="w", padx=12, pady=1)
        tk.Label(card, text="Dead zone is always set to 0 (this app handles it).\n"
                 "Radius 63 = this app's 1.0 equals Melee's full 80 units.",
                 bg=CARD, fg=DIM, justify="left", font=(FONT, 8)).pack(anchor="w", padx=12, pady=(6, 4))
        bf = tk.Frame(card, bg=CARD); bf.pack(fill="x", padx=12, pady=(4, 12))
        self.mkbtn(bf, "⚙  Apply to Dolphin", self.apply_dolphin, "primary").pack(side="left", fill="x", expand=True)
        self.mkbtn(bf, "↶  Restore", self.restore_dolphin).pack(side="left", padx=(6, 0))
        self.dol_status = tk.Label(f, text="Close Slippi Dolphin before applying.", bg=PANEL, fg=DIM,
                                   justify="left", wraplength=360, font=(FONT, 9))
        self.dol_status.pack(anchor="w", padx=12, pady=6)
        self.dol_backup = None

    def _dol_path(self):
        i = self.dol_target.current()
        return self.dol_cfgs[i][1] if self.dol_cfgs and i >= 0 else None

    def apply_dolphin(self):
        path = self._dol_path()
        if not path:
            self.dol_status.config(text="No Dolphin config found.", fg=WARN)
            return
        if dolphin.dolphin_running():
            self.dol_status.config(text="Slippi Dolphin is running. Close it first, otherwise it can "
                                   "overwrite the config when it exits.", fg=WARN)
            return
        vslot = int(self.state[SI["vslot"]])
        v = {k: round(x.get()) for k, x in self.dol_vars.items()}
        vals = dolphin.ideal_values(vslot, v["radius"], v["c_radius"], v["trig"],
                                    bool(self.dol_walk.get()), bool(self.dol_std.get()))
        try:
            self.dol_backup = dolphin.apply(path, self.dol_port.get(), vals, os.path.join(DATA, "backups"))
        except OSError as e:
            self.dol_status.config(text=f"Failed: {e}", fg=WARN)
            return
        msg = (f"Applied to port {self.dol_port.get()}: XInput/{vslot}, radius {v['radius']}/{v['c_radius']}, "
               f"dead zone 0, trigger {v['trig']}%.")
        self.dol_status.config(text=msg + "\nBackup: data/backups/" + os.path.basename(self.dol_backup or "-"), fg=OK)
        self.add_log("change", "Dolphin config " + msg)

    def restore_dolphin(self):
        path = self._dol_path()
        bdir = os.path.join(DATA, "backups")
        backups = sorted(f for f in os.listdir(bdir) if f.startswith("GCPadNew_")) if os.path.isdir(bdir) else []
        if not path or not backups:
            self.dol_status.config(text="No backup to restore.", fg=WARN)
            return
        if dolphin.dolphin_running():
            self.dol_status.config(text="Close Slippi Dolphin first.", fg=WARN)
            return
        dolphin.restore(path, os.path.join(bdir, backups[-1]))
        self.dol_status.config(text=f"Restored {backups[-1]}.", fg=OK)
        self.add_log("change", f"Dolphin config restored from {backups[-1]}")

    def build_latency(self, f):
        tk.Label(f, text="Latency test (live)", bg=PANEL, fg="white",
                 font=(FONT, 14, "bold")).pack(anchor="w", padx=10, pady=(10, 4))
        self.lat = tk.Label(f, text="", bg=PANEL, fg=FG, justify="left", anchor="w", font=(MONO, 11))
        self.lat.pack(fill="x", padx=10)
        tk.Label(f, text="Keep moving the stick (spin it) so the\ncontroller report interval is measured.\n\n"
                 "- Engine processing: read -> filter -> send.\n"
                 "- Virtual round-trip: until Windows/Dolphin\n  can read the new value on virtual XInput.\n"
                 "- Controller interval: time between reports\n  from the controller (wired usually ~1-4ms,\n"
                 "  dongle/bluetooth can be higher).\n\n"
                 "Unplug the dongle, use the cable and\ncompare the numbers.", bg=PANEL, fg=DIM,
                 justify="left", font=("Segoe UI", 9)).pack(anchor="w", padx=10, pady=8)

    def update_latency(self):
        s = self.state
        ci = s[SI["ctl_int"]]
        self.lat.config(text=(
            f"Engine processing : {s[SI['lat_proc']]:7.0f} us\n"
            f"Virtual round-trip: {s[SI['lat_vig']]:7.0f} us (max {s[SI['lat_vig_max']]:.0f})\n"
            f"Controller interval: {ci:6.2f} ms (min {s[SI['ctl_int_min']]:.2f})\n"
            f"  = ~{(1000 / ci if ci else 0):.0f} Hz update\n"
            f"Engine loop        : {int(s[SI['loop_hz']])} Hz\n"
            f"Total added delay  : ~{(s[SI['lat_vig']] / 1000):.2f} ms"))

    def set(self, k, v, lbl=None):
        lo, hi = SETTINGS[k][1], SETTINGS[k][2]
        v = max(lo, min(hi, float(v)))
        if k in ("wd_y", "sd_y", "md_x"):
            v = round(v * 80) / 80          # grid unit Melee (1/80)
        elif k == "gate_mode" or (hi > 2 and k != "notch_ang"):
            v = round(v)
        else:
            v = round(v, 2)
        self.settings[SKEYS.index(k)] = v
        if lbl is not None:
            lbl.config(text=self.fmt(k, v))

    @staticmethod
    def fmt(k, v):
        return f"{v:g}  ({round(v * 80)}u)" if k in ("wd_y", "sd_y", "md_x") else f"{v:g}"

    # ---------- profil ----------
    def save_profile(self):
        data = {k: self.settings[i] for i, k in enumerate(SKEYS)}
        data["remap"] = list(self.remap)
        with open(PROFILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        self.add_log("info", f"Profile saved to {os.path.basename(PROFILE)}")

    def load_profile(self, silent=False, apply_ui=False):
        if not os.path.exists(PROFILE):
            if not silent:
                self.add_log("warn", "No saved profile yet.")
            return
        with open(PROFILE, encoding="utf-8") as f:
            data = json.load(f)
        if apply_ui:
            self.push_undo()
        for i, k in enumerate(SKEYS):
            if k in data:
                self.settings[i] = float(data[k])
        if len(data.get("remap", [])) == REMAP_LEN:
            for i, v in enumerate(data["remap"]):
                self.remap[i] = int(v)
        if apply_ui:
            self.sync_ui()
            self.sync_remap()
            self.add_log("info", "Profile loaded.")

    def reset_default(self):
        self.push_undo()
        for i, k in enumerate(SKEYS):
            self.settings[i] = SETTINGS[k][0]
        self.sync_ui()
        self.add_log("info", "Settings reset to defaults.")

    def sync_ui(self):
        for i, k in enumerate(SKEYS):
            v = self.vars[k]
            v.set(int(self.settings[i]) if isinstance(v, tk.IntVar) else self.settings[i])
            if k in getattr(self, "vals", {}):
                self.vals[k].config(text=self.fmt(k, self.settings[i]))
        if hasattr(self, "gate_btns"):
            self.paint_gate()

    # ---------- engine ----------
    def start(self):
        if self.proc and self.proc.is_alive():
            return
        self.stop.clear()
        self.proc = mp.Process(target=engine_main, daemon=True,
                               args=(self.settings, self.state, self.hist, self.hidx, self.events, self.stop, self.remap))
        self.proc.start()
        self.btn_run.config(text="■  Stop", bg="#3a1f25", fg="#ff8b8f")
        self.add_log("info", "Engine started.")

    def toggle(self):
        if self.proc and self.proc.is_alive():
            self.stop.set()
            self.proc.join(2)
            self.btn_run.config(text="▶  Start", bg=ACCENT, fg="white")
            self.add_log("info", "Engine stopped. Virtual controller released.")
        else:
            self.start()

    def on_close(self):
        self.save_profile()
        self.stop.set()
        if self.proc:
            self.proc.join(2)
        self.root.destroy()

    def add_log(self, kind, text):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"{ts} [{kind}] {text}"
        self.session_log.append(line)
        self.log.insert(0, f"{ts}  {text}")
        try:
            with open(LOGFILE, "a", encoding="utf-8") as lf:
                lf.write(line + "\n")
        except OSError:
            pass
        color = {"warn": WARN, "error": WARN, "leak": RAW, "ok": OK, "change": ACCENT}.get(kind, FG)
        self.log.itemconfig(0, fg=color)
        if self.log.size() > 300:
            self.log.delete(300, "end")
        if kind in ("warn", "error"):
            self.show_banner(text)
            toast("Melee Controller Tuner", text)
        elif kind == "ok":
            self.hide_banner()
            toast("Melee Controller Tuner", text)

    def show_banner(self, text):
        self.banner.config(text="⚠  " + text)
        self.banner.pack(fill="x", before=self.top)

    def hide_banner(self):
        self.banner.pack_forget()

    # ---------- gambar ----------
    def draw_stick(self, c, cx, cy, r, raw, out, label, gate_tilt=True):
        c.create_text(cx, cy - r - 16, text=label, fill=DIM, font=("Segoe UI", 9))
        # gate sesuai mode (oktagon GC / lingkaran / kotak)
        gm = int(round(self.settings[SKEYS.index("gate_mode")]))
        gd = self.settings[SKEYS.index("oct_diag")]
        pts = []
        for i in range(72):
            th = math.radians(i * 5)
            gr = gate_radius(th, gm, gd)
            pts += [cx + r * gr * math.cos(th), cy - r * gr * math.sin(th)]
        c.create_polygon(pts, outline="#565c70", fill="#12141a", width=2)
        if gate_tilt and self.settings[SKEYS.index("notch_on")] >= 0.5:
            ns = notches_from(lambda key: self.settings[SKEYS.index(key)])
            for n, _ty in ns:
                th = math.radians(n)
                gr = gate_radius(th, gm, gd)
                c.create_line(cx + r * 0.7 * math.cos(th), cy - r * 0.7 * math.sin(th),
                              cx + r * gr * math.cos(th), cy - r * gr * math.sin(th), fill="#d6b13a", width=2)
        if gate_tilt:  # zona Melee: tilt 0.2875, dash/smash 0.8
            for v, col, txt in ((0.2875, GATE["tilt"], "tilt"), (0.8, GATE["dash"], "dash/smash")):
                c.create_oval(cx - r * v, cy - r * v, cx + r * v, cy + r * v, outline=col, dash=(3, 3))
                c.create_text(cx + r * v * 0.71 + 4, cy - r * v * 0.71 - 4, text=txt, fill=col,
                              font=("Segoe UI", 7), anchor="sw")
        c.create_line(cx - r, cy, cx + r, cy, fill="#262a35")
        c.create_line(cx, cy - r, cx, cy + r, fill="#262a35")
        rx, ry = cx + raw[0] * r, cy - raw[1] * r
        ox, oy = cx + out[0] * r, cy - out[1] * r
        c.create_line(cx, cy, rx, ry, fill=RAW, width=1)
        c.create_oval(rx - 9, ry - 9, rx + 9, ry + 9, outline=RAW, width=2)
        c.create_oval(ox - 6, oy - 6, ox + 6, oy + 6, fill=OUT, outline="")
        c.create_text(cx, cy + r + 14, fill=DIM, font=("Consolas", 8),
                      text=f"raw {raw[0]:+.2f},{raw[1]:+.2f}  out {out[0]:+.2f},{out[1]:+.2f}")

    def draw_pad(self):
        c = self.pad
        c.delete("all")
        W = max(c.winfo_width(), 400)
        H = max(c.winfo_height(), 200)
        k = min(W / 760, H / 380)
        s = self.state
        cx = 380
        # badan controller
        c.create_oval(cx - 330, 60, cx - 90, 360, fill="#262a35", outline="")
        c.create_oval(cx + 90, 60, cx + 330, 360, fill="#262a35", outline="")
        c.create_rectangle(cx - 220, 60, cx + 220, 250, fill="#262a35", outline="")
        # trigger L/R: bar raw vs out
        for side, rk, ok_, x0 in (("L", "rlt", "olt", cx - 300), ("R", "rrt", "ort", cx + 150)):
            c.create_text(x0 - 12, 30, text=side, fill=FG, font=("Segoe UI", 10, "bold"))
            c.create_rectangle(x0, 22, x0 + 150, 30, outline="#3a3f50")
            c.create_rectangle(x0, 22, x0 + 150 * s[SI[rk]], 30, fill=RAW, outline="")
            c.create_rectangle(x0, 33, x0 + 150, 41, outline="#3a3f50")
            c.create_rectangle(x0, 33, x0 + 150 * s[SI[ok_]], 41, fill=OUT, outline="")
            full = self.settings[SKEYS.index("trig_full")]
            c.create_line(x0 + 150 * full, 18, x0 + 150 * full, 45, fill=WARN)
        b = int(s[SI["buttons"]])
        # tombol
        for name, dx, dy, col in (("A", 225, 150, "#2fb36d"), ("B", 180, 190, "#d9534f"),
                                  ("X", 270, 115, "#7b8199"), ("Y", 225, 80, "#7b8199")):
            on = b & BTN[name]
            x, y = cx + dx, 60 + dy
            c.create_oval(x - 18, y - 18, x + 18, y + 18, fill=col if on else "#1a1d25", outline=col, width=2)
            c.create_text(x, y, text=name, fill="white", font=("Segoe UI", 10, "bold"))
        for name, x in (("LB", cx - 220), ("RB", cx + 190)):
            on = b & BTN[name]
            c.create_rectangle(x, 50, x + 40, 62, fill=OUT if on else "#1a1d25", outline="#3a3f50")
            c.create_text(x + 20, 56, text="Z" if name == "RB" else name, fill=FG, font=("Segoe UI", 7))
        on = b & BTN["START"]
        c.create_oval(cx - 10, 120, cx + 10, 140, fill=FG if on else "#1a1d25", outline=DIM)
        # sticks
        self.draw_stick(c, cx - 210, 175, 80, (s[SI["rlx"]], s[SI["rly"]]), (s[SI["olx"]], s[SI["oly"]]), "Main stick")
        self.draw_stick(c, cx + 90, 285, 55, (s[SI["rrx"]], s[SI["rry"]]), (s[SI["orx"]], s[SI["ory"]]), "C-stick",
                        gate_tilt=False)
        # d-pad
        for name, dx, dy in (("UP", 0, -14), ("DOWN", 0, 14), ("LEFT", -14, 0), ("RIGHT", 14, 0)):
            x, y = cx - 90 + dx, 285 + dy
            c.create_rectangle(x - 7, y - 7, x + 7, y + 7, fill=OUT if b & BTN[name] else "#1a1d25", outline=DIM)
        c.scale("all", 0, 0, k, k)
        c.move("all", (W - 760 * k) / 2, 0)

    def draw_graph(self):
        c = self.graph
        c.delete("all")
        W = max(c.winfo_width(), 400)
        H = max(c.winfo_height(), 200)
        i0 = self.hidx.value
        h = self.hist[:]
        half = (H - 30) / 2
        for row, (ri, oi, name) in enumerate(((0, 1, "Main stick X (left/right)"), (2, 3, "Main stick Y (up/down)"))):
            top = 20 + row * (half + 10)
            mid = top + half / 2
            c.create_text(8, top - 2, text=name + "  -  2 seconds", fill=DIM, anchor="w",
                          font=("Segoe UI", 9))
            for v, col in ((0.2875, GATE["tilt"]), (-0.2875, GATE["tilt"]), (0.8, GATE["dash"]), (-0.8, GATE["dash"])):
                y = mid - v * half / 2
                c.create_line(0, y, W, y, fill=col, dash=(2, 4))
            c.create_line(0, mid, W, mid, fill="#2b2f3b")
            for idx, col, wid in ((ri, RAW, 2), (oi, OUT, 2)):
                pts = []
                n = HIST
                step = max(1, n // W)
                for j in range(0, n, step):
                    k = (i0 + j) % n
                    pts += [j * W / n, mid - h[k * 4 + idx] * half / 2]
                c.create_line(pts, fill=col, width=wid)

    def loop(self):
        try:
            while True:
                kind, text = self.events.get_nowait()
                self.add_log(kind, text)
        except queue.Empty:
            pass
        s = self.state
        alive = self.proc is not None and self.proc.is_alive()
        if alive and s[SI["running"]]:
            conn = "CONNECTED" if s[SI["connected"]] else "DISCONNECTED"
            mode = BAT_TYPES.get(int(s[SI["bat_type"]]), "?")
            lvl = ["empty", "low", "medium", "full"][int(s[SI["bat_level"]]) % 4] if mode == "battery" else "-"
            self.status.config(
                fg=OK if s[SI["connected"]] else WARN,
                text=f"{conn}  |  physical XInput/{int(s[SI['slot']])}  ->  virtual XInput/{int(s[SI['vslot']])}"
                     f"  |  mode: {mode}  |  battery: {lvl}  |  stick reports: {int(s[SI['in_hz']])}/s"
                     f"  |  engine: {int(s[SI['loop_hz']])} Hz")
        else:
            self.status.config(fg=DIM, text="Engine stopped")
        b, l = int(s[SI["blocked"]]), int(s[SI["leaks"]])
        rate = f"{100 * l / b:.1f}%" if b else "-"
        self.stats.config(text=f"Snapbacks blocked: {b}    Leaked: {l}  ({rate})")
        self.draw_pad()
        self.draw_graph()
        self.update_latency()
        self.track_changes()
        self.root.after(33, self.loop)

    def track_changes(self):
        """Catat perubahan setting ke log, digabung per gerakan slider (jeda 0.6 detik)."""
        cur = self.snapshot()
        if not hasattr(self, "logged_snap"):
            self.logged_snap = cur
            return
        if cur != self.logged_snap:
            if self.change_pending != cur:
                self.change_pending, self.change_t = cur, time.time()
            elif time.time() - self.change_t > 0.6:
                for i, k in enumerate(SKEYS):
                    if cur[i] != self.logged_snap[i]:
                        self.add_log("change", f"{SETTINGS[k][3]}: {self.logged_snap[i]:g} -> {cur[i]:g}")
                self.logged_snap, self.change_pending = cur, None


def main(start_hidden=False):
    mp.freeze_support()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
