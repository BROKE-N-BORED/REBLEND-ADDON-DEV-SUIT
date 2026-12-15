"""Exact Reblend pack fingerprints and saved test runs.

A Reblend run proves only the pack contents it tested.  The
fingerprint hashes the real emitter's zip entry names and bytes, not
zip timestamps or the project version, so editing source, assets, a
contribution, or the manifest inputs makes a different fingerprint.
Runs are plain folders under the project's ``renders/`` folder.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from devsuite.packing.builder import build_pack

RUN_PREFIX = "reblend-test-"
EXPECTED_CHECK_IDS = ("loads", "register", "empty", "tavern", "undo", "uninstall", "scan", "performance")


def format_run_date(value) -> str:
    """A saved ISO date in plain local time, or the original text."""
    try:
        moment = datetime.fromisoformat(str(value)).astimezone()
    except (TypeError, ValueError):
        return str(value or "")
    return moment.strftime("%Y-%m-%d %-I:%M %p")


def pack_fingerprint(pack_path) -> str | None:
    """SHA-256 of a pack's sorted entry names and contents."""
    digest = hashlib.sha256()
    try:
        with zipfile.ZipFile(pack_path) as archive:
            for name in sorted(archive.namelist()):
                if name.endswith("/"):
                    continue
                data = archive.read(name)
                encoded = name.encode("utf-8")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                digest.update(len(data).to_bytes(8, "big"))
                digest.update(data)
    except (OSError, ValueError, zipfile.BadZipFile, KeyError):
        return None
    return digest.hexdigest()


def build_current_pack(project, out_dir):
    """Build the current project through the real Reblend emitter.

    Returns ``(pack_path, fingerprint, warnings, error)``.
    """
    contributions = getattr(project, "contributions", None) or {}
    path, warnings, error = build_pack(
        project, out_dir, contributions=contributions
    )
    if path is None:
        return None, None, warnings, error
    fingerprint = pack_fingerprint(path)
    if fingerprint is None:
        return None, None, warnings, (
            "The pack was built, but its contents could not be "
            "checked. Build it again before testing."
        )
    return path, fingerprint, warnings, None


def current_fingerprint(project) -> str | None:
    """Fingerprint the pack the current source would build, or None."""
    try:
        with tempfile.TemporaryDirectory(prefix="devsuite-fingerprint-") as tmp:
            _path, fingerprint, _warnings, error = build_current_pack(
                project, Path(tmp)
            )
            return None if error else fingerprint
    except Exception:
        return None


def list_results(project_root) -> list[dict]:
    """Readable Reblend runs, newest first. Damaged runs are skipped."""
    renders = Path(project_root) / "renders"
    if not renders.is_dir():
        return []
    try:
        folders = sorted(
            (
                path
                for path in renders.iterdir()
                if path.is_dir() and path.name.startswith(RUN_PREFIX)
            ),
            key=lambda path: path.name,
            reverse=True,
        )
    except OSError:
        return []
    results = []
    for folder in folders:
        record = _read_record(folder)
        if record is not None:
            results.append(record)
    return results


def latest_result(project_root, fingerprint=None) -> dict | None:
    """Newest run, optionally only for one exact pack fingerprint."""
    for record in list_results(project_root):
        if fingerprint is None or record.get("pack_fingerprint") == fingerprint:
            return record
    return None


def _read_record(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("checks"), list):
        return None
    if data.get("status") not in {"passed", "failed", "cancelled"}:
        return None
    if not isinstance(data.get("date"), str) or not isinstance(data.get("summary"), str):
        return None
    checks = data["checks"]
    if [item.get("id") if isinstance(item, dict) else None for item in checks] != list(EXPECTED_CHECK_IDS):
        return None
    if any(item.get("status") not in {"passed", "failed", "warning", "not_applicable", "not_run"} for item in checks):
        return None
    if data["status"] == "passed" and any(item["status"] in {"failed", "not_run"} for item in checks):
        return None
    data = dict(data)
    data["run_id"] = folder.name
    data["record_path"] = str(folder / "result.json")
    data["folder"] = str(folder)
    return data
