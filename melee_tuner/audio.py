"""Lightweight non-blocking audio cues synthesized in memory (zero external files or deps).

Plays short, soft tactile tones via Windows winsound.SND_MEMORY | SND_ASYNC so hotkeys,
profile switches, and tournament mode toggles give instant feedback while playing full-screen.
"""
import io
import math
import struct
import sys
import wave

_CACHE = {}
_SR = 22050


def _synth_wav(notes, volume=0.14):
    """Render a list of (freq_hz, duration_ms) tones with smooth attack/release into a PCM WAV buffer."""
    samples = bytearray()
    for freq, dur_ms in notes:
        n = max(1, int(_SR * dur_ms / 1000.0))
        fade = max(1, min(n // 4, int(_SR * 0.008)))
        for i in range(n):
            env = 1.0
            if i < fade:
                env = i / fade
            elif i >= n - fade:
                env = (n - 1 - i) / fade
            if freq <= 0:
                val = 0
            else:
                t = i / _SR
                # Fundamental + tiny 2nd harmonic for a clean instrument chime
                raw = 0.85 * math.sin(2 * math.pi * freq * t) + 0.15 * math.sin(4 * math.pi * freq * t)
                val = int(max(-1.0, min(1.0, raw * env * volume)) * 32767)
            samples += struct.pack("<h", val)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(_SR)
        wf.writeframes(samples)
    return buf.getvalue()


CUES = {
    "toggle_on": [(660, 42), (880, 55)],
    "toggle_off": [(520, 42), (390, 55)],
    "profile": [(587, 38), (0, 14), (880, 56)],
    "tourney": [(523, 40), (659, 40), (784, 65)],
    "lock": [(440, 32), (0, 12), (440, 32)],
    "ready": [(523, 45), (784, 70)],
}


def cue_bytes(name):
    """Return cached WAV bytes for a cue name (pure Python, safe on any OS for testing)."""
    if name not in _CACHE:
        spec = CUES.get(name, CUES["toggle_on"])
        _CACHE[name] = _synth_wav(spec)
    return _CACHE[name]


def play_cue(name, enabled=True):
    """Play a soft audio cue asynchronously on Windows. Never raises or blocks."""
    if not enabled or sys.platform != "win32":
        return False
    try:
        import winsound
        winsound.PlaySound(cue_bytes(name), winsound.SND_MEMORY | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return True
    except (OSError, RuntimeError):
        return False
