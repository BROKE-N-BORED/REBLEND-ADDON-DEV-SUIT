"""Find a PKL-capable Reblend without guessing (DOSSIER.md §8.2).

The evidence-backed routes, in order, are an explicit
``DEVSUITE_REBLEND_DIR`` for development and tests, a folder Joshua
chose in the GUI and the suite remembered, Reblend's installed
``~/.local/share/reblend`` folder, the target named by its app-menu
launcher, and its ``~/.local/bin/reblend`` link.  A candidate counts
only when the real window, pack loader, pack API, scene, viewport,
and tavern example are all present.  This module never imports or
changes the candidate.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

ENV_VAR = "DEVSUITE_REBLEND_DIR"

REQUIRED_FILES = (
    "light_engine/__init__.py",
    "light_engine/window.py",
    "light_engine/packs.py",
    "light_engine/pack_api.py",
    "light_engine/scene.py",
    "light_engine/viewport.py",
    "examples/tavern-tabletop.json",
)


@dataclass(frozen=True)
class ReblendInstall:
    """One validated Reblend tree and how the suite found it."""

    root: Path
    source: str
    version: str = ""

    @property
    def tavern_scene(self) -> Path:
        return self.root / "examples" / "tavern-tabletop.json"


def validate_reblend(path, source="chosen folder"):
    """Validate one candidate.

    Returns ``(install, error)``.  Missing, old, and damaged trees
    are different plain-words states; none of them raises.
    """
    try:
        root = Path(path).expanduser().resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None, "That Reblend folder could not be read."
    if not root.is_dir():
        return None, (
            "Reblend was not found there. Choose the folder that "
            "holds Reblend."
        )
    engine = root / "light_engine"
    if not engine.is_dir():
        return None, (
            "That folder does not hold Reblend. Choose the folder "
            "with light_engine inside it."
        )
    if not (engine / "packs.py").is_file() or not (
        engine / "pack_api.py"
    ).is_file():
        return None, (
            "That Reblend is too old for add-on testing. It does not "
            "have the shipped pack loader yet."
        )
    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        return None, (
            "That Reblend folder is incomplete. Missing: "
            + ", ".join(missing)
            + ". Reinstall Reblend or choose another folder."
        )
    return ReblendInstall(root, source, _read_version(root)), None


def find_reblend(remembered=None, environ=None, home=None):
    """Find Reblend through the evidence-backed routes.

    An explicit environment folder is authoritative: if it is bad,
    the suite says so instead of silently testing another Reblend.
    A stale remembered folder does not hide a valid installed copy.
    Returns ``(install, error)`` and never raises.
    """
    env = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    explicit = env.get(ENV_VAR) if hasattr(env, "get") else None
    if explicit:
        return validate_reblend(explicit, "development folder")

    candidates = []
    if remembered:
        candidates.append((remembered, "chosen folder"))
    candidates.append((home / ".local" / "share" / "reblend", "installed Reblend"))
    desktop = _desktop_candidate(
        home / ".local" / "share" / "applications" / "reblend.desktop"
    )
    if desktop is not None:
        candidates.append((desktop, "Reblend app-menu launcher"))
    link = home / ".local" / "bin" / "reblend"
    try:
        if link.exists() or link.is_symlink():
            candidates.append((link.resolve().parent, "Reblend launcher link"))
    except OSError:
        pass

    seen = set()
    first_error = None
    for path, source in candidates:
        try:
            key = str(Path(path).expanduser().resolve())
        except (OSError, RuntimeError, TypeError, ValueError):
            continue
        if key in seen:
            continue
        seen.add(key)
        install, error = validate_reblend(path, source)
        if install is not None:
            return install, None
        # Keep the most useful diagnosis from a folder that exists.
        if first_error is None and Path(path).expanduser().exists():
            first_error = error
    return None, first_error or (
        "Reblend is not installed where the suite can find it. "
        "Choose the Reblend folder to continue."
    )


def _read_version(root: Path) -> str:
    try:
        text = (root / "light_engine" / "__init__.py").read_text(
            encoding="utf-8"
        )
    except OSError:
        return ""
    match = re.search(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", text, re.M)
    return match.group(1) if match else ""


def _desktop_candidate(path: Path):
    """The Reblend root named by a desktop launcher's Exec line."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if not line.startswith("Exec="):
            continue
        try:
            parts = shlex.split(line[5:].strip())
        except ValueError:
            return None
        for part in parts:
            if part.startswith("%") or "=" in part and not part.startswith("/"):
                continue
            candidate = Path(part).expanduser()
            if candidate.name in {"run.sh", "main.py", "reblend"}:
                return candidate.resolve().parent
            if candidate.is_dir():
                return candidate
        return None
    return None
