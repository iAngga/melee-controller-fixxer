"""Share profiles as a file (.mtprofile) or a short text code (MT1:...)."""
import base64
import json
import zlib

PREFIX = "MT1:"


def pack(name, settings, remap):
    return {"format": "melee-tuner-profile", "version": 1, "name": name,
            "settings": dict(settings), "remap": list(remap)}


def to_code(profile):
    raw = json.dumps(profile, separators=(",", ":")).encode()
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode()


def from_code(code):
    code = code.strip()
    if not code.startswith(PREFIX):
        raise ValueError("Not a Melee Tuner share code (should start with MT1:)")
    data = json.loads(zlib.decompress(base64.urlsafe_b64decode(code[len(PREFIX):].encode())))
    return validate(data)


def validate(data):
    if data.get("format") != "melee-tuner-profile" or not isinstance(data.get("settings"), dict):
        raise ValueError("Not a Melee Tuner profile")
    data["settings"] = {k: float(v) for k, v in data["settings"].items()
                        if isinstance(v, (int, float))}
    data["remap"] = [int(v) for v in data.get("remap", [])]
    return data


def save_file(path, profile):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f, indent=2)


def load_file(path):
    with open(path, encoding="utf-8") as f:
        return validate(json.load(f))
