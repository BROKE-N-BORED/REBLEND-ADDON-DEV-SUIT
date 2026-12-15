"""Phase 3 Qt states, integration, and gated real-PKL test."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    raise unittest.SkipTest("PySide6 is not installed")

from devsuite.help.entries import ENTRIES
from devsuite.projects.project import create_project
from devsuite.reblend_host.results import current_fingerprint
from devsuite.templates import create_project_from_template
from devsuite.ui.chat_window import ChatWindow
from devsuite.ui.pack_window import PackWindow
from devsuite.ui.reblend_render_window import ReblendRenderWindow
from devsuite.ui.test_runs_window import TestRunsWindow


class FakeClient:
    def chat(self, model, messages, timeout=None):
        return None, "not used"


class ReblendWindowsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = os.environ.get("DEVSUITE_REBLEND_DIR")
        self.settings = QSettings(str(self.root / "settings.ini"), QSettings.IniFormat)
        self.project, error = create_project_from_template(
            "surprise", self.root / "s", name="Surprise", targets=["reblend"]
        )
        self.assertIsNone(error)
        self.windows = []

    def tearDown(self):
        for window in reversed(self.windows):
            window.close()
        QTest.qWait(30)
        if self.saved is None:
            os.environ.pop("DEVSUITE_REBLEND_DIR", None)
        else:
            os.environ["DEVSUITE_REBLEND_DIR"] = self.saved
        self.tmp.cleanup()

    def track(self, window):
        self.windows.append(window)
        return window

    def wait(self, predicate, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if predicate():
                return True
            QTest.qWait(20)
        return predicate()

    def plant(self, status="passed", stamp="2026-12-14-120000"):
        folder = self.project.root / "renders" / f"reblend-test-{stamp}"
        folder.mkdir(parents=True)
        (folder / "result.json").write_text(json.dumps({
            "status": status,
            "summary": "Exact failure." if status == "failed" else "Passed.",
            "date": "2026-12-14T12:00:00-05:00",
            "pack_fingerprint": current_fingerprint(self.project),
            "checks": [{"id": name, "label": name, "status": status if name == "loads" else ("passed" if status == "passed" else "not_run"), "detail": "detail"} for name in ("loads","register","empty","tavern","undo","uninstall","scan","performance")],
            "captures": [], "log": "log.txt",
        }))
        (folder / "log.txt").write_text("log\n")
        return folder.name

    def test_plain_states_and_nothing_selected(self):
        os.environ["DEVSUITE_REBLEND_DIR"] = str(self.root / "missing")
        render = self.track(ReblendRenderWindow(settings=self.settings))
        self.assertIn("No project", render._status.text())
        render.set_project(self.project)
        self.assertIn("not found", render._status.text())
        self.assertEqual(render._scene_combo.currentIndex(), -1)
        self.assertTrue(render._choose_button.isEnabled())
        other, _ = create_project(self.root / "b", name="B", targets=["blender"])
        render.set_project(other)
        self.assertIn("does not target", render._status.text())
        runs = self.track(TestRunsWindow(settings=self.settings))
        self.assertEqual(runs._runs.currentRow(), -1)

    def test_menu_palette_help_and_ask_chat_input(self):
        chat = self.track(ChatWindow(client=FakeClient(), project=self.project))
        self.assertEqual(chat._reblend_render_action.text(), "Reblend render window")
        labels = [item[0] for item in chat._palette_commands()]
        self.assertIn("Run Reblend tests", labels)
        self.assertIn("Open Test runs window", labels)
        titles = [entry["title"] for entry in ENTRIES]
        self.assertIn("The Reblend render window", titles)
        self.assertIn("The Test runs window", titles)
        chat.receive_test_failure("Fix it\nFailed check: loads\nTraceback detail")
        self.assertIn("Failed check: loads", chat._input.text())
        self.assertIn("Traceback detail", chat._input.text())

    def test_exact_pass_proves_pack_and_shelf(self):
        run_id = self.plant("passed")
        window = self.track(PackWindow(project=self.project, settings=self.settings, shelf_path=self.root / "shelf.json"))
        window.show()
        self.assertIn("exact current pack", window._report_text)
        QTest.mouseClick(window._build_reblend_button, Qt.LeftButton)
        self.assertTrue(self.wait(lambda: ".rblpack" in window._status_label.text()))
        record = json.loads((self.project.packs_dir / "build.json").read_text())
        self.assertTrue(record["proven"])
        self.assertEqual(record["test_run_id"], run_id)
        shelf = json.loads((self.root / "shelf.json").read_text())
        self.assertEqual(shelf[-1]["test_run_id"], run_id)

    def test_changed_source_and_red_exact_default_safe(self):
        self.plant("passed")
        addon = self.project.root / "src/reblend/addon.py"
        addon.write_text(addon.read_text() + "\n# changed\n")
        window = self.track(PackWindow(project=self.project, settings=self.settings, shelf_path=self.root / "shelf.json"))
        self.assertIn("source changed", window._report_text)
        self.plant("failed", "2026-12-14-130000")
        with mock.patch("devsuite.ui.pack_window.QMessageBox.question", return_value=QMessageBox.No) as question:
            window._on_build_clicked("reblend")
        self.assertTrue(question.called)
        self.assertEqual(question.call_args.args[-1], QMessageBox.No)
        self.assertIn("Build stopped", window._status_label.text())

    @unittest.skipUnless(os.environ.get("DEVSUITE_REBLEND_DIR"), "real PKL not supplied")
    @unittest.skipIf(os.environ.get("QT_QPA_PLATFORM") == "offscreen", "real GL needs xcb")
    def test_real_pkl_surprise_and_harness(self):
        render = self.track(ReblendRenderWindow(project=self.project, settings=self.settings))
        render.show(); QTest.qWait(200)
        self.assertEqual(render._scene_combo.currentIndex(), -1)
        render._scene_combo.setCurrentIndex(0)
        self.assertTrue(render.load_selected_scene())
        host = render.host
        obj = host.window.scene["objects"][0]
        host.window._select(obj["id"])
        original = host.scene_mod.scene_copy(host.window.scene)
        render.open_wheel(); QTest.qWait(100)
        host.loaded_pack().wheel_buttons["Surprise"].click()
        self.assertNotEqual(host.window.scene, original)
        self.assertEqual(len(host.window._undo_stack), 1)
        host.window.undo()
        self.assertEqual(host.window.scene, original)
        capture = render.capture()
        self.assertTrue(capture.is_file() and capture.stat().st_size)

        runs = self.track(TestRunsWindow(project=self.project, settings=self.settings, ask_chat=lambda text: None))
        runs.show(); QTest.qWait(200)
        self.assertTrue(runs.run_all())
        self.assertTrue(self.wait(lambda: runs._runner is None and runs._current is not None, 30))
        self.assertEqual(runs._current["status"], "passed", runs._current)
        self.assertEqual([c["status"] for c in runs._current["checks"]].count("failed"), 0)


if __name__ == "__main__":
    unittest.main()
