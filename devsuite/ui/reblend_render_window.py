"""The live Reblend render window (DOSSIER.md §6.4, §8.2)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from devsuite.measure.measurements import record
from devsuite.ui.reblend_common import (
    attach_host,
    choose_reblend,
    detach_and_close_host,
    make_host,
    project_problem,
)
from devsuite.ui.style import CHAT_STYLESHEET


class ReblendRenderWindow(QWidget):
    """A playground copy in the real Reblend window."""

    def __init__(self, project=None, settings=None, host=None,
                 install=None, parent=None):
        super().__init__(parent)
        self._project = None
        self._settings = settings or QSettings(
            "Broke n Bored", "Reblend Add-on Dev Suite"
        )
        self._host = host
        self._install = install or (host.install if host else None)
        self._choices = []
        self._choice = None
        self._original_scene = None
        self._before_state = None
        self._after_state = None
        self._mode = "after"
        self._pack_error = None
        self.setStyleSheet(CHAT_STYLESHEET)
        self.resize(1100, 680)
        self.setMinimumSize(900, 600)
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._refresh_measurements)
        self._timer.start()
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
        self._title = QLabel("Reblend render")
        self._title.setStyleSheet("font-weight: bold; font-size: 13pt;")
        root.addWidget(self._title)

        row = QHBoxLayout()
        self._scene_combo = QComboBox()
        self._scene_combo.setPlaceholderText("Choose a test scene")
        self._scene_combo.setMinimumWidth(220)
        row.addWidget(self._scene_combo)
        self._load_button = QPushButton("Load scene and add-on")
        self._load_button.setObjectName("PrimaryButton")
        self._load_button.clicked.connect(self.load_selected_scene)
        row.addWidget(self._load_button)
        self._reload_button = QPushButton("Reload add-on")
        self._reload_button.clicked.connect(self.reload_addon)
        row.addWidget(self._reload_button)
        self._reset_button = QPushButton("Reset scene")
        self._reset_button.clicked.connect(self.reset_scene)
        row.addWidget(self._reset_button)
        self._wheel_button = QPushButton("Open material wheel")
        self._wheel_button.clicked.connect(self.open_wheel)
        row.addWidget(self._wheel_button)
        row.addStretch(1)
        root.addLayout(row)

        row = QHBoxLayout()
        self._before_button = QPushButton("Show before")
        self._before_button.clicked.connect(lambda: self.show_before_after("before"))
        row.addWidget(self._before_button)
        self._after_button = QPushButton("Show after")
        self._after_button.clicked.connect(lambda: self.show_before_after("after"))
        row.addWidget(self._after_button)
        self._capture_button = QPushButton("Capture PNG")
        self._capture_button.clicked.connect(self.capture)
        row.addWidget(self._capture_button)
        self._choose_button = QPushButton("Choose Reblend folder")
        self._choose_button.clicked.connect(self._choose_folder)
        row.addWidget(self._choose_button)
        self._measurements = QLabel("Measurements appear after Reblend draws.")
        self._measurements.setObjectName("MutedLabel")
        row.addWidget(self._measurements, 1)
        root.addLayout(row)

        self._status = QLabel()
        self._status.setWordWrap(True)
        root.addWidget(self._status)
        self._host_layout = QVBoxLayout()
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self._placeholder = QLabel(
            "Choose a test scene, then load it. Nothing is chosen for you."
        )
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setWordWrap(True)
        self._host_layout.addWidget(self._placeholder, 1)
        root.addLayout(self._host_layout, 1)

    def set_project(self, project):
        if self._host is not None:
            self._host.clear_pack()
        self._project = project
        self._choice = None
        self._original_scene = None
        self._before_state = None
        self._after_state = None
        self._mode = "after"
        self._pack_error = None
        problem = project_problem(project)
        if problem:
            self._title.setText("Reblend render")
            self.setWindowTitle("Reblend render - Reblend Add-on Dev Suite")
            self._status.setText(problem)
            self._scene_combo.clear()
            self._scene_combo.setCurrentIndex(-1)
        else:
            self._title.setText(f"{project.name} - no scene loaded")
            self.setWindowTitle(
                f"{project.name} - Reblend render - Reblend Add-on Dev Suite"
            )
            error = self._ensure_host()
            self._status.setText(
                error or "Choose a test scene, then tap Load scene and add-on."
            )
            self._refresh_scenes()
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

    def _refresh_scenes(self):
        self._scene_combo.clear()
        self._choices = (
            self._host.scene_choices(self._project) if self._host else []
        )
        for choice in self._choices:
            self._scene_combo.addItem(choice.label, choice.key)
        self._scene_combo.setCurrentIndex(-1)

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

    def load_selected_scene(self):
        index = self._scene_combo.currentIndex()
        if index < 0:
            self._status.setText("Choose a test scene first. Nothing is chosen for you.")
            return False
        return self.load_scene(self._choices[index])

    def load_scene(self, choice):
        problem = project_problem(self._project)
        if problem:
            self._status.setText(problem)
            return False
        error = self._ensure_host()
        if error:
            self._status.setText(error)
            return False
        self._choice = choice
        self._host.clear_pack()
        self._host.set_scene(self._host.scene_mod.new_scene("Empty scene"))
        _fingerprint, self._pack_error = self._host.load_project(self._project)
        try:
            scene = self._host.make_scene(choice)
        except Exception as exc:
            self._status.setText(f"That test scene could not be read. {exc}")
            return False
        self._original_scene = self._host.scene_mod.scene_copy(scene)
        self._host.set_scene(scene, base_path=choice.base_path)
        self._before_state = self._host.state()
        self._after_state = self._host.state()
        self._mode = "after"
        self._title.setText(
            f"{self._project.name} + {choice.label} + playground copy"
        )
        self._status.setText(
            self._pack_error
            or "Add-on loaded through Reblend. This is a playground copy."
        )
        self._refresh_buttons()
        self._refresh_measurements()
        return self._pack_error is None

    def reload_addon(self):
        if self._host is None or self._choice is None:
            self._status.setText("Load a scene and add-on first.")
            return False
        if self._mode != "after":
            self._status.setText("Show after before reloading the add-on.")
            return False
        _fingerprint, error = self._host.load_project(
            self._project, preserve_scene=True
        )
        self._pack_error = error
        if error:
            self._status.setText(error)
            return False
        self._after_state = self._host.state()
        self._status.setText(
            "Add-on reloaded from current source. Scene, camera, selection, and frame stayed put."
        )
        self._refresh_buttons()
        return True

    def reset_scene(self):
        if self._host is None or self._original_scene is None:
            return False
        if self._mode == "before" and self._host.current_pack_id:
            error = self._host.reload_current_record()
            if error:
                self._status.setText(error)
                return False
        self._host.set_scene(
            self._original_scene, base_path=self._choice.base_path
        )
        self._before_state = self._host.state()
        self._after_state = self._host.state()
        self._mode = "after"
        self._status.setText("Playground scene reset. The real scene was never changed.")
        self._refresh_buttons()
        return True

    def show_before_after(self, mode):
        if self._host is None or self._choice is None or mode == self._mode:
            return False
        camera = self._host.camera()
        if mode == "before":
            self._after_state = self._host.state()
            self._host.unload_current()
            self._host.restore_state(self._before_state, camera=camera)
            self._status.setText(
                "Before: add-on disabled, original playground scene, same camera."
            )
        else:
            self._before_state = self._host.state()
            if self._host.current_pack_id:
                error = self._host.reload_current_record()
                if error:
                    self._status.setText(error)
                    return False
            self._host.restore_state(self._after_state, camera=camera)
            self._status.setText(
                "After: add-on enabled with its scene changes, same camera."
            )
        self._mode = mode
        self._refresh_buttons()
        return True

    def open_wheel(self):
        if self._host is None or self._choice is None:
            self._status.setText("Load a scene and add-on first.")
            return
        self._host.open_wheel()

    def capture(self):
        if self._host is None or self._choice is None:
            self._status.setText("Load a scene first.")
            return None
        renders = Path(self._project.root) / "renders"
        renders.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
        safe = self._choice.key.replace(":", "-").replace("/", "-")
        path = renders / f"reblend-{stamp}-{safe}-{self._mode}.png"
        suffix = 2
        while path.exists():
            path = renders / f"reblend-{stamp}-{safe}-{self._mode}-{suffix}.png"
            suffix += 1
        error = self._host.capture(path)
        if error:
            self._status.setText(error)
            return None
        values = self._host.measurements()
        if values["fps"] is not None:
            record("Reblend frame rate", values["fps"], "frames per second")
        record("Reblend triangles", values["triangles"], "triangles")
        self._status.setText(f"Capture saved to renders/{path.name}.")
        return path

    def _refresh_measurements(self):
        if self._host is None:
            return
        values = self._host.measurements()
        text = f"{values['objects']} objects, {values['triangles']:,} triangles"
        if values["fps"] is not None:
            text += f", {values['fps']:.1f} fps, {values['frame_ms']:.1f} ms"
        else:
            text += f", frame rate measuring ({values['samples']} samples)"
        self._measurements.setText(text + " on this PC.")

    def _refresh_buttons(self):
        valid = project_problem(self._project) is None and self._host is not None
        loaded = valid and self._choice is not None
        self._scene_combo.setEnabled(valid)
        self._load_button.setEnabled(valid)
        self._reload_button.setEnabled(loaded and self._mode == "after")
        self._reset_button.setEnabled(loaded)
        self._wheel_button.setEnabled(loaded and self._mode == "after")
        self._before_button.setEnabled(loaded and self._mode != "before")
        self._after_button.setEnabled(loaded and self._mode != "after")
        self._capture_button.setEnabled(loaded)

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()
        if self._project is not None and self._host is None:
            self.set_project(self._project)

    def closeEvent(self, event):
        self._timer.stop()
        self._close_host()
        super().closeEvent(event)
