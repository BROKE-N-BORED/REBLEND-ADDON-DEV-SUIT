"""The standard Reblend checks (DOSSIER.md §8.4).

The runner is a small step machine.  Qt and OpenGL work stays on the
GUI thread, and the Test Runs window advances one named step at a
time with a timer, so status is visible and Cancel works between
steps.  A single pack callback or paint cannot be interrupted safely
mid-call; the window says that plainly instead of faking instant
cancellation.
"""

from __future__ import annotations

import json
import tempfile
import time
import traceback
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

from devsuite.packing.manifest import validate_manifest_data
from devsuite.packing.secrets_scan import scan_pack
from devsuite.reblend_host.host import SceneChoice
from devsuite.reblend_host.results import RUN_PREFIX, build_current_pack

CHECK_LABELS = (
    ("loads", "Loads without errors"),
    ("register", "Registers and unregisters cleanly"),
    ("empty", "Does not crash on the empty scene"),
    ("tavern", "Does not crash on the tavern scene"),
    ("undo", "Undo restores the scene exactly"),
    ("uninstall", "Uninstall leaves nothing behind"),
    ("scan", "Pack scan"),
    ("performance", "Performance on this PC"),
)


def _check(check_id, status, detail, technical=""):
    label = dict(CHECK_LABELS)[check_id]
    return {
        "id": check_id,
        "label": label,
        "status": status,
        "detail": detail,
        "technical": technical,
    }


class ReblendTestRunner:
    """One saved run against one exact built pack."""

    def __init__(self, host, project, run_folder=None):
        self.host = host
        self.project = project
        self.started = datetime.now().astimezone()
        self.run_folder = Path(run_folder) if run_folder else self._new_folder()
        self.run_folder.mkdir(parents=True, exist_ok=False)
        self.checks = {}
        self.log = []
        self.captures = []
        self.measurements = {}
        self.pack_path = None
        self.fingerprint = None
        self.build_error = None
        self.load_error = None
        self.baseline = None
        self.cancelled = False
        self.finished = False
        self.result = None
        self._step_index = 0
        self._steps = [
            ("Building the exact pack", self._step_build),
            ("Loading it through Reblend", self._step_loads),
            ("Checking registration", self._step_register),
            ("Checking the empty scene", self._step_empty),
            ("Checking the tavern scene", self._step_tavern),
            ("Checking undo", self._step_undo),
            ("Scanning the pack", self._step_scan),
            ("Measuring this PC", self._step_performance),
            ("Checking uninstall", self._step_uninstall),
            ("Saving the run", self._step_save),
        ]
        self._modal_timer = QTimer()
        self._modal_timer.setInterval(50)
        self._modal_timer.timeout.connect(self._close_test_modal)

    @property
    def total_steps(self):
        return len(self._steps)

    @property
    def completed_steps(self):
        return self._step_index

    def _new_folder(self):
        renders = Path(self.project.root) / "renders"
        renders.mkdir(parents=True, exist_ok=True)
        stamp = self.started.strftime("%Y-%m-%d-%H%M%S")
        folder = renders / f"{RUN_PREFIX}{stamp}"
        suffix = 2
        while folder.exists():
            folder = renders / f"{RUN_PREFIX}{stamp}-{suffix}"
            suffix += 1
        return folder

    def cancel(self):
        self.cancelled = True

    def next_step(self):
        """Run one step. Returns (label, finished)."""
        if self.finished:
            return "Done", True
        if self.cancelled and self._step_index < len(self._steps) - 1:
            self._step_index = len(self._steps) - 1
        label, step = self._steps[self._step_index]
        self._log(label)
        self._modal_timer.start()
        try:
            step()
        except Exception as exc:
            technical = traceback.format_exc()
            self._log(technical)
            # Attribute an unexpected step failure to the nearest
            # unfinished standard check, in plain words.
            for check_id, _label in CHECK_LABELS:
                if check_id not in self.checks:
                    self.checks[check_id] = _check(
                        check_id, "failed",
                        f"This check stopped: {type(exc).__name__}: {exc}",
                        technical,
                    )
                    break
            if step is self._step_save:
                raise
        finally:
            self._modal_timer.stop()
        self._step_index += 1
        self.finished = self._step_index >= len(self._steps)
        return label, self.finished

    def run_all(self):
        while not self.finished:
            self.next_step()
        return self.result

    def _log(self, text):
        self.log.append(str(text))

    def _close_test_modal(self):
        widget = QApplication.activeModalWidget()
        if widget is None:
            return
        self._log("Closed a dialog opened by a pack control during testing.")
        if isinstance(widget, QDialog):
            widget.reject()
        else:
            widget.close()

    # -- steps --------------------------------------------------------

    def _step_build(self):
        self.host.clear_pack()
        self.baseline = self.host.registry_snapshot()
        build_dir = self.host.builds_dir / uuid.uuid4().hex
        self.pack_path, self.fingerprint, _warnings, self.build_error = (
            build_current_pack(self.project, build_dir)
        )
        if self.build_error:
            self._log(self.build_error)
        else:
            self._log(f"Pack fingerprint: {self.fingerprint}")

    def _step_loads(self):
        if self.build_error:
            self.load_error = self.build_error
            self.checks["loads"] = _check("loads", "failed", self.build_error)
            return
        # Load before the tavern so pack styles exist before scene
        # normalization can resolve material style names.
        self.host.set_scene(self.host.scene_mod.new_scene("Empty scene"))
        _fingerprint, self.load_error = self.host.load_built_pack(
            self.pack_path, self.project.id, self.fingerprint
        )
        if self.load_error:
            self.checks["loads"] = _check("loads", "failed", self.load_error)
            return
        pack = self.host.loaded_pack()
        warnings = list(getattr(pack, "warnings", []))
        detail = "The real PKL loader loaded the exact built pack."
        if warnings:
            detail += " " + " ".join(warnings)
        self.checks["loads"] = _check("loads", "passed", detail)

    def _unavailable(self, check_id):
        self.checks[check_id] = _check(
            check_id, "not_run",
            "Not run because the add-on did not load.",
        )

    def _step_register(self):
        if self.load_error:
            return self._unavailable("register")
        pack = self.host.loaded_pack()
        registered = self._registered_summary(pack)
        self.host.unload_current()
        after = self.host.registry_snapshot()
        clean, detail = self._registry_clean(after)
        error = self.host.reload_current_record()
        if error:
            self.load_error = error
            self.checks["register"] = _check(
                "register", "failed",
                f"It unloaded, but could not load again. {error}",
            )
        elif not clean:
            self.checks["register"] = _check("register", "failed", detail)
        else:
            self.checks["register"] = _check(
                "register", "passed",
                f"Registered {registered}. Unload left the registries and controls clean, then it loaded again.",
            )

    def _registered_summary(self, pack):
        if pack is None:
            return "nothing"
        parts = []
        for label, value in (
            ("wheel buttons", pack.wheel_buttons),
            ("wheel slices", pack.wheel_slices),
            ("menu items", pack.menu_actions),
            ("inspector sections", pack.sections),
            ("brushes", pack.brushes),
            ("simulations", pack.simulations),
            ("overlays", pack.overlays),
            ("styles", pack.styles),
            ("families", pack.families),
        ):
            if value:
                parts.append(f"{len(value)} {label}")
        return ", ".join(parts) or "no controls or registries"

    def _registry_clean(self, after):
        if self.baseline is None:
            return False, "The starting registry state was not recorded."
        changed = []
        for key in self.baseline:
            if after.get(key) != self.baseline[key]:
                changed.append(key.replace("_", " "))
        if changed:
            return False, "Unload left traces in: " + ", ".join(changed) + "."
        return True, "Clean."

    def _exercise_actions(self):
        """Run real controls and simulations; return (names, errors)."""
        pack = self.host.loaded_pack()
        if pack is None:
            return [], ["The add-on is not loaded."]
        names = []
        errors = []
        for kind, label, callback in self.host.pack_actions():
            before = len(pack.errors)
            callback()
            names.append(f"{kind} {label}")
            errors.extend(pack.errors[before:])
        if pack.simulations:
            before = len(pack.errors)
            names.extend(f"simulation {name}" for name in list(pack.simulations))
            self.host.manager.step_simulations(1)
            errors.extend(pack.errors[before:])
        return names, errors

    def _capture(self, name):
        path = self.run_folder / name
        error = self.host.capture(path)
        if error:
            self._log(error)
            return error
        self.captures.append(name)
        return None

    def _step_empty(self):
        if self.load_error:
            return self._unavailable("empty")
        self.host.set_scene(self.host.make_scene(SceneChoice("empty", "Empty scene")))
        names, errors = self._exercise_actions()
        capture_error = self._capture("empty.png")
        if errors or capture_error:
            self.checks["empty"] = _check(
                "empty", "failed",
                " ".join(errors + ([capture_error] if capture_error else [])),
            )
        else:
            detail = (
                "Ran " + ", ".join(names) + " with no objects and no selection."
                if names else
                "The empty scene rendered. This pack has no controls to run."
            )
            self.checks["empty"] = _check("empty", "passed", detail)

    def _tavern_choice(self):
        return self.host.scene_choices(self.project)[0]

    def _select_tavern_object(self):
        objects = self.host.window.scene.get("objects", [])
        obj = next((item for item in objects if item.get("kind") != "emitter"), None)
        if obj is not None:
            self.host.window._select(obj["id"])
        return obj

    def _step_tavern(self):
        if self.load_error:
            return self._unavailable("tavern")
        choice = self._tavern_choice()
        self.host.set_scene(self.host.make_scene(choice), base_path=choice.base_path)
        selected = self._select_tavern_object()
        names, errors = self._exercise_actions()
        capture_error = self._capture("tavern.png")
        if errors or capture_error:
            self.checks["tavern"] = _check(
                "tavern", "failed",
                " ".join(errors + ([capture_error] if capture_error else [])),
            )
        else:
            setup = f"Selected {selected['name']} as test setup. " if selected else ""
            detail = setup + (
                "Ran " + ", ".join(names) + "."
                if names else "The tavern rendered. This pack has no controls to run."
            )
            self.checks["tavern"] = _check("tavern", "passed", detail)

    def _step_undo(self):
        if self.load_error:
            return self._unavailable("undo")
        choice = self._tavern_choice()
        self.host.set_scene(self.host.make_scene(choice), base_path=choice.base_path)
        self._select_tavern_object()
        pack = self.host.loaded_pack()
        original = self.host.scene_mod.scene_copy(self.host.window.scene)
        for kind, label, callback in self.host.pack_actions():
            before_errors = len(pack.errors)
            before_undo = len(self.host.window._undo_stack)
            callback()
            errors = pack.errors[before_errors:]
            if errors:
                self.checks["undo"] = _check(
                    "undo", "failed",
                    f"The {kind} {label} reported: " + " ".join(errors),
                )
                return
            if self.host.window.scene == original:
                continue
            steps = len(self.host.window._undo_stack) - before_undo
            if steps != 1:
                self.checks["undo"] = _check(
                    "undo", "failed",
                    f"The {kind} {label} changed the scene in {steps} undo steps, not one.",
                )
                return
            self.host.window.undo()
            if self.host.window.scene == original:
                self.checks["undo"] = _check(
                    "undo", "passed",
                    f"The {kind} {label} made one undo step, and undo restored the tavern exactly.",
                )
            else:
                self.checks["undo"] = _check(
                    "undo", "failed",
                    f"Undo after the {kind} {label} did not restore the tavern exactly.",
                )
            return
        self.checks["undo"] = _check(
            "undo", "not_applicable",
            "No real pack control changed the tavern scene, so there was no pack edit to undo. Simulations run outside undo in PKL.",
        )

    def _step_scan(self):
        if self.pack_path is None:
            self.checks["scan"] = _check(
                "scan", "failed",
                self.build_error or "The pack could not be built for scanning.",
            )
            return
        try:
            with zipfile.ZipFile(self.pack_path) as archive:
                names = set(archive.namelist())
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                with tempfile.TemporaryDirectory(prefix="devsuite-scan-") as tmp:
                    archive.extractall(tmp)
                    findings = scan_pack(Path(tmp))
        except Exception as exc:
            self.checks["scan"] = _check(
                "scan", "failed", f"The built pack could not be scanned. {exc}"
            )
            return
        ok, errors = validate_manifest_data(manifest)
        contributions = manifest.get("contributions", {})
        declared = sum(len(value) for value in contributions.values() if isinstance(value, list))
        problems = list(errors)
        if findings:
            problems.append(
                "Secret-looking content in "
                + ", ".join(f"{item['file']} line {item['line']}" for item in findings)
                + "."
            )
        if not ok or problems:
            self.checks["scan"] = _check("scan", "failed", " ".join(problems))
            return
        icon = manifest.get("icon")
        has_icon = bool(icon and icon in names) or "icon.png" in names
        detail = (
            f"Manifest valid, {declared} contribution(s) declared, "
            "and no secrets found."
        )
        if has_icon:
            self.checks["scan"] = _check("scan", "passed", detail + " Icon present.")
        else:
            self.checks["scan"] = _check(
                "scan", "warning",
                detail + " No pack icon yet. The v1 format makes the icon optional, so this is a warning, not a failed pack.",
            )

    def _step_performance(self):
        if self.load_error:
            return self._unavailable("performance")
        choice = self._tavern_choice()
        self.host.set_scene(self.host.make_scene(choice), base_path=choice.base_path)
        self._select_tavern_object()
        started = time.perf_counter()
        # Real framebuffer paints. Reblend skips the first paint after
        # a scene change and needs ten samples for its rolling average.
        for _ in range(14):
            image = self.host.viewport.grabFramebuffer()
            if image.isNull():
                break
        elapsed = time.perf_counter() - started
        self.measurements = self.host.measurements()
        self.measurements["paint_seconds"] = elapsed
        fps = self.measurements.get("fps")
        frame_ms = self.measurements.get("frame_ms")
        if fps is None or frame_ms is None:
            self.checks["performance"] = _check(
                "performance", "warning",
                f"Measured {self.measurements['objects']} objects and {self.measurements['triangles']:,} triangles, but Reblend did not produce enough frame samples for a frame rate.",
            )
        else:
            self.checks["performance"] = _check(
                "performance", "passed",
                f"This PC: {fps:.1f} frames per second, {frame_ms:.1f} ms per frame, {self.measurements['objects']} objects, {self.measurements['triangles']:,} triangles. No threshold was invented.",
            )

    def _step_uninstall(self):
        if self.load_error:
            return self._unavailable("uninstall")
        self.host.uninstall_current()
        record = self.host.manager.store.record_for(self.project.id)
        leftovers = [
            path.name for path in self.host.packs_dir.iterdir()
            if not path.name.startswith(".")
        ] if self.host.packs_dir.is_dir() else []
        clean, detail = self._registry_clean(self.host.registry_snapshot())
        if record is not None or leftovers or not clean:
            parts = []
            if record is not None or leftovers:
                parts.append("Scratch store still holds: " + ", ".join(leftovers or [self.project.id]) + ".")
            if not clean:
                parts.append(detail)
            self.checks["uninstall"] = _check("uninstall", "failed", " ".join(parts))
        else:
            self.checks["uninstall"] = _check(
                "uninstall", "passed",
                "The scratch store, registries, and pack controls are clean.",
            )

    def _step_save(self):
        for check_id, _label in CHECK_LABELS:
            if check_id not in self.checks:
                self.checks[check_id] = _check(
                    check_id, "not_run",
                    "Not run because the test was cancelled." if self.cancelled
                    else "Not run.",
                )
        checks = [self.checks[check_id] for check_id, _label in CHECK_LABELS]
        failed = [item for item in checks if item["status"] == "failed"]
        warnings = [item for item in checks if item["status"] == "warning"]
        if self.cancelled:
            status = "cancelled"
            summary = "The Reblend test was cancelled between checks."
        elif failed:
            status = "failed"
            summary = failed[0]["detail"]
        else:
            status = "passed"
            summary = "The Reblend checks passed"
            if warnings:
                summary += f" with {len(warnings)} warning(s)"
            summary += "."
        self.result = {
            "run_id": self.run_folder.name,
            "date": self.started.isoformat(timespec="seconds"),
            "status": status,
            "summary": summary,
            "project_id": self.project.id,
            "project_name": self.project.name,
            "project_version": self.project.version,
            "pack_name": self.pack_path.name if self.pack_path else None,
            "pack_fingerprint": self.fingerprint,
            "reblend": {
                "root": str(self.host.install.root),
                "version": self.host.version,
                "source": self.host.install.source,
            },
            "checks": checks,
            "measurements": self.measurements,
            "captures": list(self.captures),
            "log": "log.txt",
        }
        (self.run_folder / "log.txt").write_text(
            "\n".join(self.log) + "\n", encoding="utf-8"
        )
        temporary = self.run_folder / "result.json.tmp"
        temporary.write_text(
            json.dumps(self.result, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.run_folder / "result.json")
        self.result["folder"] = str(self.run_folder)
        self.result["record_path"] = str(self.run_folder / "result.json")
