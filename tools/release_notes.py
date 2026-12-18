"""Print the CHANGELOG.md section of one version (for the GitHub release text)."""
import re
import sys

tag = sys.argv[1].lstrip("v")
text = open("CHANGELOG.md", encoding="utf-8").read()
m = re.search(rf"^## \[?v?{re.escape(tag)}\]?.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
print(m.group(1).strip() if m else f"Release {sys.argv[1]}")
