"""Hardware Instrument design system tokens, QSS, and Melee glossary (Unslop Graphite ramp).

Design direction (derived from Melee Tuner):
- Character: exact, tactile, calm
- World: CRT tournament bench, dual-channel stick oscilloscope, matte Jet Black GameCube hardware
- Neutral ramp: Graphite (#0f0f10 -> #141415 -> #19191b -> #232325), 8% hairlines, 3 text roles
- Single chrome accent: Instrument Cyan (#38d3e0); off-white primary actions on dark
- Hardware colors reserved exclusively for the live controller instrument & semantic statuses
"""

# --- Neutral Graphite Ramp (Unslop tokens) ---
DEEP = "#0f0f10"          # sidebar, recessed scope / list well
BG = "#141415"            # window canvas
PANEL = "#141415"         # scroll pane / page canvas (kept unified with BG for calm depth)
CARD = "#19191b"          # raised card surface
RAISED = "#232325"        # interactive buttons, inputs, active sidebar row
HOVER = "#2c2c30"         # hover surface step
PRESSED = "#1c1c1f"       # pressed surface step
LINE = "#2a2a2e"          # quiet hairline border (~8% white over CARD)
LINE_STRONG = "#3a3a40"   # focused / hover hairline

# --- Three Text Roles ---
FG = "#ededed"            # primary text
FG_SEC = "#a1a1a6"        # secondary text (descriptions, labels)
DIM = "#7e7e86"           # muted text (meta, captions, unit hints; >=4.5:1 on #141415)

# --- Restrained Single Chrome Accent + Off-White Primary ---
ACCENT = "#38d3e0"        # instrument cyan: selection rail, active filtered vector, slider fill
ACCENT_DIM = "#218a94"    # subtle focus / border tint
PRIMARY_BG = "#ededed"    # off-white primary button on dark graphite
PRIMARY_HOVER = "#ffffff"
PRIMARY_FG = "#141415"

# --- Semantic & Hardware Instrument Colors (purposeful only) ---
OUT = "#38d3e0"           # filtered stick output (matches ACCENT)
RAW = "#e8843c"           # raw unfiltered stick input (warm amber-orange)
OK = "#4cc38a"            # connected / legal / hit
WARN = "#e5484d"          # disconnected / illegal / miss
GOLD = "#e0b441"          # C-stick / notch / caution

# GameCube hardware faceplate accents (used only inside PadView / Overlay)
GC_BODY = "#1f2024"
GC_RIM = "#34363e"
GC_WELL = "#111215"
GC_A = "#2ea86b"
GC_B = "#d9484f"
GC_XY = "#8c919c"
GC_Z = "#5965b8"

DZ_MELEE = 0.2875         # 23/80 Melee per-axis deadzone

# --- Plain-English + Melee-Precise Tooltips (Progressive Disclosure) ---
GLOSSARY = {
    "filter_on": "Blocks stick spring snapback after fast releases so your character stops turning around accidentally (e.g. reverse lasers or flicking back to neutral).",
    "window_ms": "How long (in milliseconds) after a fast release opposite-side rebounds are blocked. Typical Hall-effect pads need 90–120 ms.",
    "intent": "Opposite-side stick deflection above this value passes through immediately as an intentional dashback or flick (0.70 = 56/80 Melee units).",
    "fast_ms": "A release from full tilt to center faster than this time (ms) arms the snapback filter. Slower thumb movements are never filtered.",
    "cfilter_on": "Applies the same snapback filter to the C-stick so flicked aerials and smashes do not rebound into the opposite direction.",
    "center_dz": "Small radial deadzone around physical center to eliminate resting stick drift before Melee's 23u (0.2875) per-axis deadzone.",
    "snap_deg": "Snaps near-horizontal or near-vertical inputs cleanly onto the cardinal axis. Community 2024 ruleset limit is 6 units (~4.3 deg).",
    "csnap_deg": "Snaps C-stick inputs onto pure up/down/left/right cardinals for consistent aerials and smash attacks.",
    "reach": "Scales your physical stick's weakest outer edge up to full 1.00 (80/80 Melee units) so dashes, walks, and recoveries reach maximum values.",
    "trig_full": "Analog pull distance where L/R snaps to a full digital press (shield / airdodge / tech). Lower = faster digital trigger.",
    "trig_dead": "Ignores tiny accidental finger rest on L/R triggers before light shield begins.",
    "rumble": "Forwards GameCube rumble signals from Slippi Dolphin back to your physical XInput controller.",
    "gate_mode": "Reshapes a circular thumbstick into a GameCube octagon (diagonal corner at 56u, 56u = 0.70) or square gate.",
    "oct_diag": "X and Y coordinate at the 45-degree corner of the virtual GameCube octagon (OEM GameCube standard is 0.70 = 56/80 units).",
    "notch_on": "Angle-only virtual notches near the rim (distance unchanged). Captures nearby angles to hit exact Melee coordinates.",
    "notch_diag": "Adds 45-degree diagonal notches on the octagon corners.",
    "notch_wd": "Max-length wavedash notch: places Y just past Melee's 23u deadzone (default 25u = 0.3125, ~16.8 deg) so wavedashes never go flat.",
    "wd_y": "Exact Y height in Melee units (/80) for max-length wavedash. Must exceed 23u (0.2875) to clear the vertical deadzone.",
    "notch_md": "Min-length (steep) wavedash notch: places X just outside the 23u horizontal deadzone (default 25u) for tiny in-place wavedashes.",
    "md_x": "Exact X width in Melee units (/80) for shortest wavedash.",
    "notch_sd": "UCF / vanilla shield drop notch: targets Y = -54u (-0.675), right in the middle of the -53u to -55u vanilla shield drop window.",
    "sd_y": "Exact downward Y depth for shield drop (54u = 0.675 is the UCF center value; deeper than 55u risks spotdodge on vanilla).",
    "notch_ff": "Low recovery (Firefox / Firebird) notch near horizontal for recovering from deep offstage.",
    "ff_ang": "Angle in degrees above horizontal for the low Firefox recovery notch.",
    "notch_ffs": "Steep vertical Firefox notch: places X at 25u just past the 23u deadzone (~70 deg) for steep recoveries without going straight up.",
    "ffs_x": "X coordinate (/80) for steep Firefox recovery. Smaller values give a steeper recovery angle.",
    "notch_cust": "Adds a symmetric custom notch angle in all four quadrants (e.g. 30.47 deg B0XX angle).",
    "notch_ang": "Angle in degrees from horizontal for the custom notch.",
    "notch_snap": "How close (in degrees) your stick must be near the rim before snapping into a notch.",
    "hotkeys": "Hold Back/Select and press face buttons or D-pad to switch profiles or toggle features without leaving Slippi. Inputs are hidden from the game while Back is held.",
    "laser_on": "Casual/unranked only (banned in tournaments): caps |X| below 0.60 (48u) for 50 ms around B so Fox/Falco shoots lasers instead of accidental side Bs.",
    "laser_side": "Hold the stick fully sideways for this long (ms) before pressing B to intentionally fire side B while Laser assist is on.",
    "ls_btn": "Dedicates one physical button to send a fixed light-shield analog trigger value (useful for light shielding and tech-safe L-canceling).",
    "ls_level": "Fixed analog trigger level sent by the light-shield button. Lower values produce a larger, weaker shield.",
    "macro_on": "Software macros (banned in tournaments and ranked). Keep disabled for legal play.",
    "jumpsquat": "Character jumpsquat duration in frames (Fox/Sheik 3, Marth/Falcon 4, Falco/Puff/Peach 5). Used by trainers and character profiles.",
}

QSS = f"""
* {{
    font-family: 'Segoe UI', sans-serif;
    font-size: 10pt;
    color: {FG};
}}
QMainWindow, QWidget#root {{
    background: {BG};
}}
QDialog {{
    background: {BG};
}}
QWidget#panel, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {BG};
}}
QWidget#header {{
    background: {DEEP};
    border-bottom: 1px solid {LINE};
}}
QFrame#card {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 12px;
}}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QRadioButton {{
    background: transparent;
}}
QFrame#stat {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 12px;
}}
QFrame#stat QLabel {{
    background: transparent;
}}
QFrame#readiness {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 12px;
}}
QFrame#readiness QLabel {{
    background: transparent;
}}
QFrame#step_tile {{
    background: {DEEP};
    border: 1px solid {LINE};
    border-radius: 8px;
}}
QFrame#step_tile QLabel {{
    background: transparent;
}}
QFrame#live_shell {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 12px;
}}
QFrame#live_shell QLabel {{
    background: transparent;
}}
QFrame#mode_wrap {{
    background: {BG};
    border: 1px solid {LINE};
    border-radius: 8px;
}}
QLabel#h1 {{
    font-size: 16pt;
    font-weight: 600;
    color: {FG};
}}
QLabel#h2 {{
    font-size: 10pt;
    font-weight: 600;
    color: {FG};
}}
QLabel#section_cap {{
    font-size: 9pt;
    font-weight: 500;
    color: {FG_SEC};
}}
QLabel#dim {{
    color: {FG_SEC};
    font-size: 9pt;
}}
QLabel#muted {{
    color: {DIM};
    font-size: 8.5pt;
}}
QLabel#val {{
    background: {DEEP};
    color: {FG};
    border: 1px solid {LINE};
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 9pt;
    font-weight: 500;
    border-radius: 6px;
    padding: 2px 8px;
}}
QLabel#keycap {{
    background: {RAISED};
    color: {FG_SEC};
    border: 1px solid {LINE_STRONG};
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 8.5pt;
    border-radius: 4px;
    padding: 1px 6px;
}}
QLabel#brand {{
    color: {FG};
    font-size: 12pt;
    font-weight: 600;
}}
QLabel#big {{
    font-size: 16pt;
    font-weight: 600;
    color: {FG};
    font-family: 'Segoe UI', sans-serif;
}}
QLabel#mono_big {{
    font-size: 16pt;
    font-weight: 600;
    color: {FG};
    font-family: 'Cascadia Mono', 'Consolas', monospace;
}}
QLabel#banner {{
    background: #2a1719;
    color: #f7b8bb;
    border: 1px solid #59262a;
    font-weight: 500;
    padding: 8px 12px;
    border-radius: 8px;
}}
QLabel#banner_info {{
    background: #172326;
    color: #b7ebef;
    border: 1px solid #26484e;
    font-weight: 500;
    padding: 8px 12px;
    border-radius: 8px;
}}
QTabBar::scroller {{
    width: 24px;
}}
QTabBar QToolButton {{
    background: {RAISED};
    border: 1px solid {LINE};
    border-radius: 4px;
    color: {FG_SEC};
}}
QPushButton {{
    background: {RAISED};
    color: {FG};
    border: 1px solid {LINE};
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 500;
    min-height: 20px;
}}
QPushButton:hover {{
    background: {HOVER};
    border-color: {LINE_STRONG};
}}
QPushButton:pressed {{
    background: {PRESSED};
}}
QPushButton:disabled {{
    background: {DEEP};
    color: {DIM};
    border-color: {LINE};
}}
QPushButton#primary {{
    background: {PRIMARY_BG};
    color: {PRIMARY_FG};
    border: 1px solid {PRIMARY_BG};
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background: {PRIMARY_HOVER};
    border-color: {PRIMARY_HOVER};
}}
QPushButton#primary:pressed {{
    background: #d4d4d8;
}}
QPushButton#primary:disabled {{
    background: {RAISED};
    color: {DIM};
    border-color: {LINE};
}}
QPushButton#danger {{
    background: #271618;
    color: #f2a2a6;
    border: 1px solid #4a2328;
}}
QPushButton#danger:hover {{
    background: #361c20;
    border-color: #6b2e35;
}}
QPushButton#chip {{
    background: {DEEP};
    color: {FG_SEC};
    padding: 4px 10px;
    font-size: 9pt;
    border: 1px solid {LINE};
    border-radius: 6px;
}}
QPushButton#chip:hover {{
    color: {FG};
    border-color: {LINE_STRONG};
    background: {RAISED};
}}
QPushButton#chip:checked {{
    background: {RAISED};
    color: {FG};
    border-color: {ACCENT};
}}
QPushButton#seg {{
    background: {DEEP};
    color: {FG_SEC};
    border: 1px solid {LINE};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 9.5pt;
}}
QPushButton#seg:hover {{
    background: {RAISED};
    color: {FG};
}}
QPushButton#seg:checked {{
    background: #1b272a;
    color: {FG};
    border: 1.5px solid {ACCENT};
    font-weight: 600;
}}
QPushButton#mode {{
    background: transparent;
    color: {DIM};
    border: none;
    border-radius: 6px;
    padding: 4px 12px;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#mode:hover {{
    color: {FG};
}}
QPushButton#mode:checked {{
    background: {RAISED};
    color: {FG};
    font-weight: 600;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {DEEP};
    border: 1px solid {LINE};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {FG};
    border: 1px solid {DEEP};
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{
    background: #ffffff;
    border-color: {ACCENT};
}}
QSlider::handle:horizontal:disabled {{
    background: {DIM};
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
}}
QCheckBox::indicator {{
    border: 1.5px solid {LINE_STRONG};
    border-radius: 4px;
    background: {DEEP};
}}
QCheckBox::indicator:hover {{
    border-color: {FG_SEC};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}
QRadioButton::indicator {{
    border: 1.5px solid {LINE_STRONG};
    border-radius: 8px;
    background: {DEEP};
}}
QRadioButton::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}
QComboBox {{
    background: {DEEP};
    color: {FG};
    border: 1px solid {LINE};
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 20px;
}}
QComboBox:hover {{
    border-color: {LINE_STRONG};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: {CARD};
    color: {FG};
    border: 1px solid {LINE_STRONG};
    selection-background-color: {RAISED};
    selection-color: {FG};
    outline: none;
}}
QTabWidget::pane {{
    border: none;
    background: {BG};
}}
QTabBar {{
    background: {BG};
}}
QTabBar::tab {{
    background: transparent;
    color: {DIM};
    padding: 8px 14px;
    font-weight: 500;
    border-bottom: 2px solid transparent;
    margin-right: 4px;
}}
QTabBar::tab:selected {{
    color: {FG};
    border-bottom: 2px solid {ACCENT};
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {FG};
}}
QListWidget {{
    background: {DEEP};
    border: 1px solid {LINE};
    border-radius: 8px;
    padding: 4px;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 9pt;
    outline: none;
}}
QListWidget::item {{
    padding: 4px 6px;
    border-radius: 4px;
}}
QListWidget::item:selected {{
    background: {RAISED};
    color: {FG};
}}
QListWidget#nav {{
    background: {DEEP};
    border: none;
    border-right: 1px solid {LINE};
    border-radius: 0px;
    padding: 12px 8px;
    font-family: 'Segoe UI', sans-serif;
    font-size: 10pt;
    font-weight: 500;
    outline: none;
}}
QListWidget#nav::item {{
    height: 36px;
    padding: 0px 10px;
    border-radius: 8px;
    color: {FG_SEC};
    margin: 2px 0px;
    border-left: 2px solid transparent;
}}
QListWidget#nav::item:hover {{
    background: {CARD};
    color: {FG};
}}
QListWidget#nav::item:selected {{
    background: {RAISED};
    color: {FG};
    border-left: 2px solid {ACCENT};
    font-weight: 600;
}}
QTableWidget {{
    background: {DEEP};
    border: 1px solid {LINE};
    border-radius: 8px;
    gridline-color: {LINE};
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 9pt;
    outline: none;
}}
QTableWidget::item {{
    padding: 4px 8px;
}}
QTableWidget::item:selected {{
    background: {RAISED};
    color: {FG};
}}
QHeaderView::section {{
    background: {CARD};
    color: {FG_SEC};
    border: none;
    border-bottom: 1px solid {LINE};
    padding: 6px 8px;
    font-family: 'Segoe UI', sans-serif;
    font-weight: 500;
    font-size: 9pt;
}}
QProgressBar {{
    background: {DEEP};
    border: 1px solid {LINE};
    border-radius: 4px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 3px;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 0;
}}
QScrollBar::handle:vertical {{
    background: {LINE_STRONG};
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{
    background: {DIM};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
}}
QScrollBar::handle:horizontal {{
    background: {LINE_STRONG};
    border-radius: 4px;
    min-width: 32px;
}}
QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    height: 0;
    width: 0;
}}
QMenu {{
    background: {CARD};
    border: 1px solid {LINE_STRONG};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 14px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background: {RAISED};
}}
QToolTip {{
    background: {RAISED};
    color: {FG};
    border: 1px solid {LINE_STRONG};
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 9pt;
}}
"""
