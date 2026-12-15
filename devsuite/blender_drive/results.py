"""Read back Blender test run records (DOSSIER.md §9.4).

The Blender test window runs tests through ``runner.py``, which
writes one folder per run into the project's ``renders/`` folder,
named ``blender-test-<stamp>``, each holding a ``result.json`` run
record. This module reads those records back — the newest run,
overall or for one add-on file — so the pack window can say
honestly whether the add-on it is about to build was proved by a
test run, and a proven build can carry the run's id in its build
record and its shelf entry.

Run folders sort by name: the stamp format
(``blender-test-YYYY-MM-DD-HHMMSS``, with an optional suffix) makes
the newest folder the last one alphabetically, so no dates need
parsing and a suffixed repeat of a stamp still sorts after the
original.

Stdlib only, Qt-free, and it never raises: a project with no
renders folder, a run folder whose record is damaged, or a record
missing a field all read as "no result", never as a crash. A
damaged newest record is skipped, so an older good run still
counts.
"""

from __future__ import annotations

import json
from pathlib import Path

#: Run folders in a project's renders/ folder start with this.
_RUN_PREFIX = "blender-test-"


def latest_result(project_root, addon_name=None) -> dict | None:
    """The newest Blender test run record for a project.

    ``project_root`` is the project's folder. When ``addon_name``
    is given (a zip file name like ``surprise-1.0.0-blender.zip``),
    only runs that tested that exact add-on file count: a run on an
    older build, whose zip name carries the older version, is not
    a run on this build.

    Returns a dict with ``run_id`` (the run folder's name, which is
    the id build records and shelf entries carry), ``status``,
    ``summary``, ``date``, ``addon_zip`` (the tested file's name,
    never the full path the record holds), and ``record_path``.
    Returns None when no run matches. Never raises.
    """
    try:
        return _latest_result(project_root, addon_name)
    except Exception:
        # Reading records back must never crash the window that
        # asked: a strange path or a damaged folder is "no result".
        return None


def _latest_result(project_root, addon_name):
    renders = Path(project_root) / "renders"
    if not renders.is_dir():
        return None
    folders = sorted(
        (
            path for path in renders.iterdir()
            if path.is_dir() and path.name.startswith(_RUN_PREFIX)
        ),
        key=lambda path: path.name,
        reverse=True,
    )
    for folder in folders:
        record = _read_record(folder)
        if record is None:
            continue
        addon_zip = record.get("addon_zip")
        basename = (
            Path(str(addon_zip)).name if addon_zip else ""
        )
        if addon_name is not None and basename != addon_name:
            continue
        return {
            "run_id": folder.name,
            "status": record.get("status"),
            "summary": record.get("summary"),
            "date": record.get("date"),
            "addon_zip": basename,
            "record_path": str(folder / "result.json"),
        }
    return None


def _read_record(folder: Path) -> dict | None:
    """One run folder's record, or None when it cannot be read.

    A missing file, damaged JSON, or JSON that is not a record at
    all all read as None, so the caller moves on to the next older
    run instead of failing.
    """
    try:
        data = json.loads(
            (folder / "result.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
