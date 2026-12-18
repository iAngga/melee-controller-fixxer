"""Write the app icon as an .ico for the release build (used by the GitHub workflow)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from tools.build_exe import ico_file, make_icon  # noqa: E402

with open(sys.argv[1], "wb") as f:
    f.write(ico_file(make_icon()))
