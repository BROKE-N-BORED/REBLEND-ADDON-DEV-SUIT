"""Tests for devsuite.blender_drive.results — reading Blender test
run records back from a project's renders/ folder.

The Blender test runner writes one folder per run into
``<project>/renders/``, named ``blender-test-<stamp>``, each holding
a ``result.json``. The pack window asks this module for the newest
run — overall, or for one add-on file — to decide whether a build
is proven and what the pre-pack report says.

The rules under test:

* No renders folder (or no project at all) reads as None, and
  reading never raises.
* The newest run wins; run folders sort by name, newest first.
* A damaged record is skipped, so an older good run still counts.
* Filtering by add-on name only returns runs that tested that
  exact file: a run on another add-on is not this add-on's proof.
"""

import json
import tempfile
import unittest
from pathlib import Path

from devsuite.blender_drive.results import latest_result


def write_run(renders, stamp, **fields):
    """Write one run record, in the runner's real shape (§9.4)."""
    folder = renders / f"blender-test-{stamp}"
    folder.mkdir(parents=True)
    record = {
        "status": "passed",
        "summary": "All 5 checks passed in Blender.",
        "checks": [],
        "renders": [],
        "log": "",
        "elapsed_seconds": 1.0,
        "addon_zip": "/somewhere/surprise-1.0.0-blender.zip",
        "blender_exe": "fake",
        "date": "2026-11-19",
    }
    record.update(fields)
    (folder / "result.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
    return folder


class LatestResultTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_no_renders_folder_returns_none(self):
        self.assertIsNone(latest_result(self.root))

    def test_missing_project_returns_none_and_never_raises(self):
        self.assertIsNone(latest_result(self.root / "no-such-project"))

    def test_empty_renders_folder_returns_none(self):
        (self.root / "renders").mkdir()
        self.assertIsNone(latest_result(self.root))

    def test_single_passed_record_is_returned_with_its_fields(self):
        renders = self.root / "renders"
        write_run(renders, "2026-11-19-120000")
        result = latest_result(self.root)
        self.assertIsNotNone(result)
        self.assertEqual(
            result["run_id"], "blender-test-2026-11-19-120000"
        )
        self.assertEqual(result["status"], "passed")
        self.assertEqual(
            result["summary"], "All 5 checks passed in Blender."
        )
        self.assertEqual(result["date"], "2026-11-19")
        # The record holds a full path; the result carries the name.
        self.assertEqual(
            result["addon_zip"], "surprise-1.0.0-blender.zip"
        )
        self.assertEqual(
            result["record_path"],
            str(renders / "blender-test-2026-11-19-120000"
                / "result.json"),
        )

    def test_newest_of_two_runs_wins(self):
        renders = self.root / "renders"
        write_run(
            renders, "2026-11-18-090000", status="failed",
            summary="1 of 5 checks failed in Blender: loads clean.",
            date="2026-11-18",
        )
        write_run(renders, "2026-11-19-120000", status="passed")
        result = latest_result(self.root)
        self.assertEqual(
            result["run_id"], "blender-test-2026-11-19-120000"
        )
        self.assertEqual(result["status"], "passed")

    def test_damaged_record_is_skipped_for_an_older_good_one(self):
        renders = self.root / "renders"
        write_run(renders, "2026-11-18-090000", date="2026-11-18")
        bad = renders / "blender-test-2026-11-19-120000"
        bad.mkdir(parents=True)
        (bad / "result.json").write_text(
            "{not json", encoding="utf-8"
        )
        result = latest_result(self.root)
        self.assertIsNotNone(result)
        self.assertEqual(
            result["run_id"], "blender-test-2026-11-18-090000"
        )

    def test_run_folder_without_a_record_is_skipped(self):
        renders = self.root / "renders"
        write_run(renders, "2026-11-18-090000", date="2026-11-18")
        (renders / "blender-test-2026-11-19-120000").mkdir(
            parents=True
        )
        result = latest_result(self.root)
        self.assertEqual(
            result["run_id"], "blender-test-2026-11-18-090000"
        )

    def test_addon_name_filtering(self):
        renders = self.root / "renders"
        write_run(
            renders, "2026-11-19-120000",
            addon_zip="/elsewhere/other-2.0.0-blender.zip",
        )
        # A run for another add-on is not returned for this one.
        self.assertIsNone(
            latest_result(self.root, "surprise-1.0.0-blender.zip")
        )
        result = latest_result(self.root, "other-2.0.0-blender.zip")
        self.assertIsNotNone(result)
        self.assertEqual(result["addon_zip"], "other-2.0.0-blender.zip")
        # Unfiltered, the same run is simply the newest.
        self.assertEqual(
            latest_result(self.root)["run_id"],
            "blender-test-2026-11-19-120000",
        )


if __name__ == "__main__":
    unittest.main()
