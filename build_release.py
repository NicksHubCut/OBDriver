"""Erzeugt dist/OBDriver-<version>.zip (zum Weitergeben/Entpacken). Nur Standardbibliothek."""
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
version = re.search(r'VERSION = "([^"]+)"', open(os.path.join(ROOT, "obdriver", "app.py")).read()).group(1)
os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
out = os.path.join(ROOT, "dist", f"OBDriver-{version}.zip")
skip_dirs = {"data", "dist", "__pycache__", ".git"}
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for f in files:
            if f.endswith(".pyc"):
                continue
            p = os.path.join(base, f)
            rel = os.path.relpath(p, ROOT)
            info = zipfile.ZipInfo.from_file(p, os.path.join("OBDriver", rel))
            with open(p, "rb") as fh:
                z.writestr(info, fh.read(), zipfile.ZIP_DEFLATED)  # Ausführrechte bleiben erhalten
print(out)
