"""The app's own modules, by name, for the packaged builds (2.33.2 gate, W1-1).

A module the app reaches only by name is one PyInstaller's scanner cannot
see, so both specs name every module of the app as a hidden import. They used
to ask PyInstaller's collect_submodules("app") for the names. That imports
the package to walk it, and a spec runs from its own folder with the
repository off the import path, so the collection came back empty and said
nothing: the Windows build shipped without the Pennsylvania register, which
was loaded by name alone.

The names now come from the source files themselves, which needs no import
and cannot come back empty without stopping the build. The same list ships
in the bundle as app/BUILD_MODULES, and the bundle's smoke test asks for
every name on it (app/build_info.py, desktop_launcher.py).

Stdlib only: a spec imports this before anything is installed for it.
"""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE = "app"
FILE_NAME = "BUILD_MODULES"


def names(root) -> list[str]:
    """Every module under <root>/app, sorted: ``app``, ``app.main``, ..."""
    root = Path(root)
    found = []
    for dirpath, dirnames, filenames in os.walk(root / PACKAGE):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            parts = list(
                Path(dirpath, filename).relative_to(root).with_suffix("").parts
            )
            if parts[-1] == "__init__":
                parts.pop()
            found.append(".".join(parts))
    found = sorted(set(found))
    if f"{PACKAGE}.main" not in found:
        raise SystemExit(
            f"No {PACKAGE}.main under {root}: the build was pointed at the wrong "
            "folder, and the bundle would leave out every module the app loads "
            "by name."
        )
    return found


def write(modules, out_dir) -> str:
    """Write the list the spec bundles as app/BUILD_MODULES; returns its path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / FILE_NAME
    out.write_text("\n".join(modules) + "\n", encoding="utf-8", newline="\n")
    return str(out)
