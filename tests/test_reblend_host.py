"""Stdlib Phase 3 discovery and exact-result tests."""

import json
import tempfile
import unittest
from pathlib import Path

from devsuite.reblend_host.discovery import REQUIRED_FILES, find_reblend, validate_reblend
from devsuite.reblend_host.results import current_fingerprint, format_run_date, latest_result, list_results
from devsuite.templates import create_project_from_template


def make_tree(root, version="0.2.0"):
    root = Path(root)
    for name in REQUIRED_FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f'__version__ = "{version}"\n' if name.endswith("__init__.py") else "{}\n",
            encoding="utf-8",
        )
    return root


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_explicit_is_authoritative(self):
        good = make_tree(self.root / "good")
        install, error = find_reblend(environ={"DEVSUITE_REBLEND_DIR": str(good)}, home=self.root)
        self.assertIsNone(error)
        self.assertEqual(install.root, good.resolve())
        self.assertEqual(install.version, "0.2.0")
        install, error = find_reblend(environ={"DEVSUITE_REBLEND_DIR": str(self.root / "missing")}, home=self.root)
        self.assertIsNone(install)
        self.assertIn("not found", error)

    def test_missing_old_and_broken_are_distinct(self):
        self.assertIn("not found", validate_reblend(self.root / "x")[1])
        old = self.root / "old" / "light_engine"
        old.mkdir(parents=True)
        self.assertIn("too old", validate_reblend(self.root / "old")[1])
        broken = make_tree(self.root / "broken")
        (broken / "light_engine" / "viewport.py").unlink()
        self.assertIn("incomplete", validate_reblend(broken)[1])

    def test_remembered_installed_desktop_and_symlink(self):
        remembered = make_tree(self.root / "remembered")
        install, _ = find_reblend(remembered=remembered, environ={}, home=self.root / "home1")
        self.assertEqual(install.source, "chosen folder")

        home = self.root / "home2"
        installed = make_tree(home / ".local/share/reblend")
        install, _ = find_reblend(remembered=self.root / "stale", environ={}, home=home)
        self.assertEqual(install.root, installed.resolve())

        home = self.root / "home3"
        target = make_tree(self.root / "Reblend Copy")
        (target / "run.sh").write_text("#!/bin/sh\n")
        apps = home / ".local/share/applications"
        apps.mkdir(parents=True)
        (apps / "reblend.desktop").write_text(
            f'[Desktop Entry]\nExec=bash "{target}/run.sh" %U\n', encoding="utf-8"
        )
        install, _ = find_reblend(environ={}, home=home)
        self.assertEqual(install.root, target.resolve())

        home = self.root / "home4"
        target = make_tree(self.root / "linked")
        (target / "reblend").write_text("#!/bin/sh\n")
        bindir = home / ".local/bin"
        bindir.mkdir(parents=True)
        (bindir / "reblend").symlink_to(target / "reblend")
        install, _ = find_reblend(environ={}, home=home)
        self.assertEqual(install.root, target.resolve())


class ResultsTest(unittest.TestCase):
    def test_run_date_is_plain_local_time(self):
        shown = format_run_date("2026-12-14T23:20:42+00:00")
        self.assertNotIn("T", shown)
        self.assertNotIn("+00:00", shown)
        self.assertRegex(shown, r"^2026-12-\d\d \d{1,2}:\d\d [AP]M$")
        self.assertEqual(format_run_date("not a date"), "not a date")

    def test_fingerprint_changes_and_damaged_records_are_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, error = create_project_from_template(
                "surprise", Path(tmp) / "s", name="Surprise", targets=["reblend"]
            )
            self.assertIsNone(error)
            first = current_fingerprint(project)
            self.assertEqual(len(first), 64)
            renders = project.root / "renders"
            good = renders / "reblend-test-2026-12-14-120000"
            good.mkdir(parents=True)
            (good / "result.json").write_text(json.dumps({
                "status": "passed", "summary": "ok", "date": "2026-12-14",
                "pack_fingerprint": first, "checks": [{"id": name, "label": name, "status": "passed", "detail": "ok"} for name in ("loads","register","empty","tavern","undo","uninstall","scan","performance")],
            }))
            damaged = renders / "reblend-test-2026-12-14-130000"
            damaged.mkdir()
            (damaged / "result.json").write_text("not json")
            self.assertEqual(len(list_results(project.root)), 1)
            self.assertEqual(latest_result(project.root, first)["status"], "passed")
            addon = project.root / "src/reblend/addon.py"
            addon.write_text(addon.read_text() + "\n# changed\n")
            changed = current_fingerprint(project)
            self.assertNotEqual(first, changed)
            self.assertIsNone(latest_result(project.root, changed))


if __name__ == "__main__":
    unittest.main()
