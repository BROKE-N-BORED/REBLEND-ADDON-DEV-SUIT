"""Saved Reblend test runs (DOSSIER.md §6.7, §8.4)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from devsuite.measure.measurements import record
from devsuite.reblend_host.harness import ReblendTestRunner
from devsuite.reblend_host.results import format_run_date, list_results
from devsuite.ui.reblend_common import (
    attach_host,
    choose_reblend,
    detach_and_close_host,
    make_host,
    project_problem,
)
from devsuite.ui.style import CHAT_STYLESHEET

_MARKS = {
    "passed": "PASS",
    "failed": "FAIL",
    "warning": "WARNING",
    "not_applicable": "NOT APPLICABLE",
    "not_run": "NOT RUN",
}


class TestRunsWindow(QWidget):
    """Run all standard checks and compare saved runs."""

    def __init__(self, project=None, settings=None, host=None,
                 install=None, ask_chat=None, parent=None):
        super().__init__(parent)
        self._project = None
        self._settings = settings or QSettings(
            "Broke n Bored", "Reblend Add-on Dev Suite"
        )
        self._host = host
        self._install = install or (host.install if host else None)
        self._ask_chat = ask_chat
        self._runner = None
        self._run_started = 0.0
        self._results = []
        self._current = None
        self.setStyleSheet(CHAT_STYLESHEET)
        self.resize(1100, 680)
        self.setMinimumSize(950, 600)
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(10)
        self._timer.timeout.connect(self._advance)
        if self._host is not None:
            self._attach_host()
        self.set_project(project)

    @property
    def host(self):
        return self._host

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)
        self._title = QLabel("Test runs")
        self._title.setStyleSheet("font-weight: bold; font-size: 13pt;")
        root.addWidget(self._title)
        row = QHBoxLayout()
        self._run_button = QPushButton("Run all")
        self._run_button.setObjectName("PrimaryButton")
        self._run_button.clicked.connect(self.run_all)
        row.addWidget(self._run_button)
        self._cancel_button = QPushButton("Cancel after this check")
        self._cancel_button.clicked.connect(self.cancel)
        row.addWidget(self._cancel_button)
        self._choose_button = QPushButton("Choose Reblend folder")
        self._choose_button.clicked.connect(self._choose_folder)
        row.addWidget(self._choose_button)
        self._progress = QProgressBar()
        self._progress.setRange(0, 10)
        self._progress.setValue(0)
        row.addWidget(self._progress, 1)
        root.addLayout(row)
        self._status = QLabel()
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        layout = QVBoxLayout(left)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.addWidget(QLabel("Saved runs, newest first"))
        self._runs = QListWidget()
        self._runs.setMaximumHeight(105)
        self._runs.currentRowChanged.connect(self._on_run_chosen)
        layout.addWidget(self._runs)
        layout.addWidget(QLabel("Checklist"))
        self._checks = QListWidget()
        self._checks.setWordWrap(True)
        layout.addWidget(self._checks, 1)
        self._comparison = QLabel("Pick a saved run to compare it with the last one.")
        self._comparison.setWordWrap(True)
        layout.addWidget(self._comparison)
        buttons = QHBoxLayout()
        self._detail_button = QPushButton("Technical detail")
        self._detail_button.clicked.connect(self._toggle_detail)
        buttons.addWidget(self._detail_button)
        self._ask_button = QPushButton("Ask chat to fix it")
        self._ask_button.clicked.connect(self.ask_chat_to_fix)
        buttons.addWidget(self._ask_button)
        layout.addLayout(buttons)
        self._detail = QTextEdit()
        self._detail.setReadOnly(True)
        self._detail.hide()
        layout.addWidget(self._detail, 1)
        self._capture = QLabel("Captures appear here after a run.")
        self._capture.setAlignment(Qt.AlignCenter)
        self._capture.setWordWrap(True)
        self._capture.setMinimumHeight(110)
        layout.addWidget(self._capture)
        splitter.addWidget(left)

        self._host_box = QWidget()
        self._host_layout = QVBoxLayout(self._host_box)
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self._placeholder = QLabel("The real Reblend playground appears here.")
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._host_layout.addWidget(self._placeholder, 1)
        splitter.addWidget(self._host_box)
        splitter.setSizes([360, 720])
        root.addWidget(splitter, 1)

    def set_project(self, project):
        if self._runner is not None and not self._runner.finished:
            self._runner.cancel()
            self._timer.stop()
            self._runner.next_step()
            self._runner = None
        if self._host is not None:
            self._host.clear_pack()
        self._project = project
        self._current = None
        problem = project_problem(project)
        if problem:
            self._title.setText("Test runs")
            self.setWindowTitle("Test runs - Reblend Add-on Dev Suite")
            self._status.setText(problem)
            self._results = []
        else:
            self._title.setText(f"{project.name} - Reblend test runs")
            self.setWindowTitle(
                f"{project.name} - Test runs - Reblend Add-on Dev Suite"
            )
            error = self._ensure_host()
            self._status.setText(
                error or "Run all tests the exact current pack in a scratch Reblend store."
            )
            self._results = list_results(project.root)
        self._refresh_runs()
        self._show_result(None)
        self._refresh_buttons()

    def _ensure_host(self):
        if self._host is not None:
            return None
        self._host, error = make_host(self._settings, self._install)
        if self._host is not None:
            self._install = self._host.install
            self._attach_host()
        return error

    def _attach_host(self):
        attach_host(self._host_layout, self._placeholder, self._host)

    def _close_host(self):
        detach_and_close_host(self._host_layout, self._placeholder, self._host)
        self._host = None

    def _choose_folder(self):
        install, error = choose_reblend(self, self._settings)
        if error:
            self._status.setText(error)
            return
        if install is None:
            return
        self._close_host()
        self._install = install
        self.set_project(self._project)

    def run_all(self):
        problem = project_problem(self._project)
        if problem:
            self._status.setText(problem)
            return False
        error = self._ensure_host()
        if error:
            self._status.setText(error)
            return False
        self._runner = ReblendTestRunner(self._host, self._project)
        self._run_started = time.perf_counter()
        self._progress.setRange(0, self._runner.total_steps)
        self._progress.setValue(0)
        self._checks.clear()
        self._status.setText(
            "Testing in Reblend. Cancel works between checks; one pack call or paint cannot be interrupted safely."
        )
        self._refresh_buttons()
        self._timer.start()
        return True

    def _advance(self):
        if self._runner is None:
            self._timer.stop()
            return
        label, finished = self._runner.next_step()
        self._progress.setValue(self._runner.completed_steps)
        self._status.setText(label + " done." if not finished else "Saving the run done.")
        self._show_checks(list(self._runner.checks.values()))
        if finished:
            self._timer.stop()
            result = self._runner.result
            self._runner = None
            elapsed = time.perf_counter() - self._run_started
            record("Last Reblend test", elapsed, "seconds")
            passed = sum(item["status"] == "passed" for item in result["checks"])
            record("Last Reblend checks", passed, f"of {len(result['checks'])} checks")
            fps = result.get("measurements", {}).get("fps")
            if fps is not None:
                record("Reblend frame rate", fps, "frames per second")
            self._results = list_results(self._project.root)
            self._refresh_runs(select=result["run_id"])
            self._status.setText(result["summary"])
            self._refresh_buttons()

    def cancel(self):
        if self._runner is not None:
            self._runner.cancel()
            self._status.setText("Cancelling after the current check.")

    def _refresh_runs(self, select=None):
        self._runs.blockSignals(True)
        self._runs.clear()
        selected = -1
        for index, result in enumerate(self._results):
            item = QListWidgetItem(
                f"{format_run_date(result.get('date', ''))} - {result.get('status', '')} - {result['run_id']}"
            )
            self._runs.addItem(item)
            if result["run_id"] == select:
                selected = index
        self._runs.setCurrentRow(selected)
        self._runs.blockSignals(False)
        if selected >= 0:
            self._on_run_chosen(selected)

    def _on_run_chosen(self, row):
        if row < 0 or row >= len(self._results):
            return
        self._show_result(self._results[row], row)

    def _show_checks(self, checks):
        self._checks.clear()
        for check in checks:
            mark = _MARKS.get(check.get("status"), str(check.get("status", "")).upper())
            item = QListWidgetItem(
                f"{mark} - {check.get('label', '')}\n{check.get('detail', '')}"
            )
            self._checks.addItem(item)

    def _show_result(self, result, row=None):
        self._current = result
        if result is None:
            self._checks.clear()
            self._comparison.setText("Pick a saved run to compare it with the last one.")
            self._detail.clear()
            self._capture.setText("Captures appear here after a run.")
            self._refresh_buttons()
            return
        self._show_checks(result.get("checks", []))
        older = None
        if row is not None and row + 1 < len(self._results):
            older = self._results[row + 1]
        self._comparison.setText(self._compare(result, older))
        folder = Path(result.get("folder", ""))
        log = ""
        try:
            log = (folder / result.get("log", "log.txt")).read_text(encoding="utf-8")
        except OSError:
            pass
        technical = "\n\n".join(
            item.get("technical", "") for item in result.get("checks", [])
            if item.get("technical")
        )
        self._detail.setPlainText(
            json.dumps(result, indent=2, sort_keys=True)
            + "\n\nLOG\n" + log
            + ("\n\nTECHNICAL\n" + technical if technical else "")
        )
        captures = result.get("captures", [])
        shown = None
        for name in ("tavern.png", "empty.png"):
            if name in captures and (folder / name).is_file():
                shown = folder / name
                break
        if shown is not None:
            pixmap = QPixmap(str(shown)).scaled(
                360, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self._capture.setPixmap(pixmap)
            self._capture.setToolTip("Captures: " + ", ".join(captures))
        else:
            self._capture.setPixmap(QPixmap())
            self._capture.setText("No capture in this run.")
        self._refresh_buttons()

    @staticmethod
    def _compare(result, older):
        if older is None:
            return "This is the oldest saved run, so there is no last run to compare."
        old = {item["id"]: item["status"] for item in older.get("checks", [])}
        changes = []
        for item in result.get("checks", []):
            if old.get(item["id"]) != item["status"]:
                changes.append(
                    f"{item['label']}: {old.get(item['id'], 'missing')} to {item['status']}"
                )
        if not changes:
            return f"Same check results as {older['run_id']}."
        return f"Compared with {older['run_id']}: " + "; ".join(changes) + "."

    def _toggle_detail(self):
        self._detail.setVisible(not self._detail.isVisible())

    def failure_context(self):
        if self._current is None:
            return ""
        failures = [
            item for item in self._current.get("checks", [])
            if item.get("status") == "failed"
        ]
        if not failures:
            return ""
        lines = [
            "Fix this Reblend add-on test failure.",
            f"Project: {self._current.get('project_name')} {self._current.get('project_version')}",
            f"Run: {self._current.get('run_id')} on {format_run_date(self._current.get('date'))}",
            f"Pack fingerprint: {self._current.get('pack_fingerprint')}",
            f"Reblend: {self._current.get('reblend')}",
            f"Summary: {self._current.get('summary')}",
        ]
        for item in failures:
            lines.append(f"Failed check: {item['label']}. {item['detail']}")
            if item.get("technical"):
                lines.append(item["technical"])
        lines.append("Full checklist: " + json.dumps(self._current.get("checks", [])))
        return "\n".join(lines)

    def ask_chat_to_fix(self):
        text = self.failure_context()
        if text and self._ask_chat is not None:
            self._ask_chat(text)
            self._status.setText("Failure carried into chat. It was not sent for you.")
            return True
        return False

    def _refresh_buttons(self):
        running = self._runner is not None
        valid = project_problem(self._project) is None and self._host is not None
        self._run_button.setEnabled(valid and not running)
        self._cancel_button.setEnabled(running)
        self._choose_button.setEnabled(not running)
        self._detail_button.setEnabled(self._current is not None)
        self._ask_button.setEnabled(bool(self.failure_context()) and self._ask_chat is not None)

    def showEvent(self, event):
        super().showEvent(event)
        if self._project is not None and self._host is None:
            self.set_project(self._project)

    def closeEvent(self, event):
        self._timer.stop()
        if self._runner is not None and not self._runner.finished:
            self._runner.cancel()
            self._runner.next_step()
            self._runner = None
        self._close_host()
        super().closeEvent(event)
