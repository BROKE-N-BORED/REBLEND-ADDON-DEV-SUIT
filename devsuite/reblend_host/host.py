"""Host the real, window-bound Reblend PKL in the suite.

Each host imports the installed ``light_engine`` under a unique
package name.  That avoids ``sys.path`` collisions and gives the
render and test windows separate copies of Reblend's process-global
style, knob, and help registries.  The hosted ``MainWindow`` gets no
settings, no scene path, a scratch pack store, and no automatic
update check.  File and Help actions are removed because the suite
owns the playground; Edit, Packs, the viewport, inspector, timeline,
and wheel stay real.
"""

from __future__ import annotations

import copy
import importlib
import importlib.util
import itertools
import json
import os
import shutil
import sys
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QOpenGLContext
from PySide6.QtWidgets import QMenu

from devsuite.reblend_host.results import build_current_pack

_PACKAGE_COUNTER = itertools.count(1)


class ReblendHostError(Exception):
    """A plain-words host failure."""


@dataclass(frozen=True)
class SceneChoice:
    key: str
    label: str
    path: Path | None = None
    base_path: Path | None = None


@contextmanager
def _temporary_environment(values):
    old = {name: os.environ.get(name) for name in values}
    os.environ.update({name: str(value) for name, value in values.items()})
    try:
        yield
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _load_engine(root: Path):
    """Import one isolated copy of light_engine from ``root``."""
    name = f"_devsuite_reblend_{next(_PACKAGE_COUNTER)}_{uuid.uuid4().hex[:8]}"
    package_dir = root / "light_engine"
    spec = importlib.util.spec_from_file_location(
        name,
        package_dir / "__init__.py",
        submodule_search_locations=[str(package_dir)],
    )
    if spec is None or spec.loader is None:
        raise ReblendHostError("Reblend could not be opened from that folder.")
    package = importlib.util.module_from_spec(spec)
    sys.modules[name] = package
    try:
        spec.loader.exec_module(package)
        modules = {"package": package}
        for short in (
            "window", "scene", "packs", "pack_api", "viewport",
            "textures", "inspector_data",
        ):
            modules[short] = importlib.import_module(f"{name}.{short}")
        return name, modules
    except Exception as exc:
        for key in [key for key in sys.modules if key == name or key.startswith(name + ".")]:
            sys.modules.pop(key, None)
        raise ReblendHostError(
            "Reblend was found, but it could not start inside the "
            f"suite. {type(exc).__name__}: {exc}"
        ) from exc


class ReblendHost:
    """One real Reblend window, one scratch store, one current pack."""

    def __init__(self, install, scratch_root=None):
        self.install = install
        self._owns_scratch = scratch_root is None
        self.scratch_root = Path(
            scratch_root
            or tempfile.mkdtemp(prefix="devsuite-reblend-")
        )
        self.packs_dir = self.scratch_root / "packs"
        self.builds_dir = self.scratch_root / "builds"
        self.packs_dir.mkdir(parents=True, exist_ok=True)
        self.builds_dir.mkdir(parents=True, exist_ok=True)
        self.package_name, self.modules = _load_engine(install.root)
        self.scene_mod = self.modules["scene"]
        self._base_path = None
        self.current_pack_id = None
        self.current_fingerprint = None
        self.current_pack_path = None
        self._closed = False
        self._retired_textures = []
        try:
            with _temporary_environment({
                "REBLEND_PACKS_DIR": self.packs_dir,
                "LIGHT_ENGINE_QT_TESTS": "1",
            }):
                self.window = self.modules["window"].MainWindow(
                    scene=self.scene_mod.new_scene("Playground"),
                    scene_path=None,
                    settings=None,
                )
        except Exception as exc:
            self._remove_scratch()
            raise ReblendHostError(
                "Reblend was found, but its window could not start "
                f"inside the suite. {type(exc).__name__}: {exc}"
            ) from exc
        self.window.setWindowFlags(Qt.Widget)
        self.window.scene_path = None
        self._neutralize_menus()
        self.window.statusBar().showMessage(
            "Playground copy. Your real Reblend packs and scenes are not touched."
        )

    @property
    def manager(self):
        return self.window._pack_manager

    @property
    def viewport(self):
        return self.window._viewport

    @property
    def version(self):
        return getattr(self.modules["package"], "__version__", "") or self.install.version

    def _neutralize_menus(self):
        """Remove File, Help, and pack management; keep Edit and Packs."""
        menu_bar = self.window.menuBar()
        for action in list(menu_bar.actions()):
            menu = action.menu()
            if not isinstance(menu, QMenu):
                continue
            if menu.title() in {"File", "Help"}:
                for child in menu.actions():
                    child.setEnabled(False)
                menu_bar.removeAction(action)
                action.setEnabled(False)
            elif menu.title() == "Packs":
                for child in list(menu.actions()):
                    if child.text().startswith("Manage packs"):
                        child.setEnabled(False)
                        menu.removeAction(child)
        update = getattr(self.window, "_check_updates_action", None)
        if update is not None:
            update.setEnabled(False)

    # -- scenes -----------------------------------------------------

    def scene_choices(self, project=None) -> list[SceneChoice]:
        choices = [
            SceneChoice("tavern", "Tavern tabletop", self.install.tavern_scene,
                        self.install.tavern_scene.parent),
            SceneChoice("empty", "Empty scene"),
            SceneChoice("single", "Single object"),
            SceneChoice("heavy", "Heavy scene"),
        ]
        if project is not None:
            assets = Path(project.root) / "assets"
            if assets.is_dir():
                for path in sorted(assets.glob("*.json")):
                    try:
                        raw = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if isinstance(raw, dict) and isinstance(raw.get("objects"), list):
                        label = str(raw.get("name") or path.stem)
                        choices.append(SceneChoice(
                            f"project:{path.name}",
                            f"Project scene: {label}",
                            path,
                            assets,
                        ))
        return choices

    def make_scene(self, choice: SceneChoice):
        """Return a fresh playground scene for one explicit choice."""
        if choice.path is not None:
            return self.scene_mod.load_scene(str(choice.path))
        if choice.key == "empty":
            return self.scene_mod.new_scene("Empty scene")
        if choice.key == "single":
            scene = self.scene_mod.new_scene("Single object")
            scene["objects"].append(self.scene_mod.new_object(
                "sphere", name="Test sphere", position=[0.0, 0.0, 60.0]
            ))
            return scene
        if choice.key == "heavy":
            scene = self.scene_mod.new_scene("Heavy scene")
            shapes = ("box", "sphere", "cylinder", "cone")
            styles = ("wood_cathedral", "stone_granite",
                      "brick_stretcher", "metal_brushed")
            index = 0
            for row in range(10):
                for column in range(12):
                    material = {"style": styles[index % len(styles)]}
                    obj = self.scene_mod.new_object(
                        shapes[index % len(shapes)],
                        name=f"Heavy {index + 1}",
                        position=[(column - 5.5) * 90.0,
                                  (row - 4.5) * 90.0, 45.0],
                        material=material,
                    )
                    scene["objects"].append(obj)
                    index += 1
            return scene
        raise ReblendHostError("That test scene is not known.")

    def set_scene(self, scene, base_path=None, preserve_camera=False,
                  selected_id=None, frame=0, clear_history=True):
        camera = self.camera() if preserve_camera else None
        self.window._play_timer.stop()
        self.window._playing = False
        if hasattr(self.window, "_play_btn"):
            self.window._play_btn.setText("Play")
        self.window.scene = self.scene_mod.scene_copy(scene)
        self.window.scene_path = None
        self._base_path = Path(base_path) if base_path else None
        self.window.selected_id = None
        self.window._frame = 0
        self.window._live_edit_snapshot = None
        if clear_history:
            self.window._undo_stack.clear()
            self.window._redo_stack.clear()
        self.window._apply_scene_to_ui()
        # Meshes may resolve from the copied scene's asset folder, but
        # scene_path stays None so Reblend can never save over it.
        self.viewport._base_path = str(self._base_path) if self._base_path else None
        # _apply_scene_to_ui ran with scene_path None and may have
        # memoized mesh misses. Clear only those caches, then frame
        # and count again with the playground asset folder.
        self.viewport._mesh_assets = {}
        self.viewport._mesh_paths = {}
        self.viewport.frame()
        self.window._refresh_counts()
        end = self.window.scene["animation"]["end_frame"]
        if hasattr(self.window, "_end_spin"):
            self.window._end_spin.blockSignals(True)
            self.window._end_spin.setValue(end)
            self.window._end_spin.blockSignals(False)
        self.window.set_frame(frame)
        if camera is not None:
            self.set_camera(camera)
        if selected_id and self.scene_mod.find_object(self.window.scene, selected_id):
            self.window._select(selected_id)
        else:
            self.window._select(None)
        self.window.setWindowModified(False)
        self.viewport.update()

    def camera(self):
        vp = self.viewport
        return (tuple(vp.target), float(vp.distance),
                float(vp.azimuth), float(vp.elevation))

    def set_camera(self, camera):
        target, distance, azimuth, elevation = camera
        self.viewport.target = tuple(target)
        self.viewport.distance = float(distance)
        self.viewport.azimuth = float(azimuth)
        self.viewport.elevation = float(elevation)
        self.viewport.update()

    def state(self):
        return {
            "scene": self.scene_mod.scene_copy(self.window.scene),
            "base_path": self._base_path,
            "selected_id": self.window.selected_id,
            "frame": self.window._frame,
            "camera": self.camera(),
            "undo": copy.deepcopy(self.window._undo_stack),
            "redo": copy.deepcopy(self.window._redo_stack),
        }

    def restore_state(self, state, camera=None):
        self.set_scene(
            state["scene"], base_path=state.get("base_path"),
            preserve_camera=False, selected_id=state.get("selected_id"),
            frame=state.get("frame", 0), clear_history=False,
        )
        self.window._undo_stack = copy.deepcopy(state.get("undo", []))
        self.window._redo_stack = copy.deepcopy(state.get("redo", []))
        self.set_camera(camera or state["camera"])

    # -- pack lifecycle ---------------------------------------------

    def load_project(self, project, preserve_scene=False):
        """Build and load current source through the real PKL loader.

        Returns ``(fingerprint, error)``.  A failed reload restores
        the last good pack and the playground state.
        """
        build_dir = self.builds_dir / uuid.uuid4().hex
        path, fingerprint, _warnings, error = build_current_pack(project, build_dir)
        if error:
            return None, error
        return self.load_built_pack(
            path, project.id, fingerprint, preserve_scene=preserve_scene
        )

    def load_built_pack(self, path, pack_id, fingerprint,
                        preserve_scene=False):
        """Load one already-built pack, restoring the last good one."""
        state = self.state()
        old_id = self.current_pack_id
        old_path = self.current_pack_path
        old_fingerprint = self.current_fingerprint
        if old_id:
            self._uninstall_id(old_id)
        self.current_pack_id = None
        self.current_pack_path = None
        self.current_fingerprint = None
        error = self._install_and_load(path, pack_id)
        if error:
            self._uninstall_id(pack_id)
            if old_path is not None and Path(old_path).is_file():
                restore_error = self._install_and_load(old_path, old_id)
                if restore_error is None:
                    self.current_pack_id = old_id
                    self.current_pack_path = old_path
                    self.current_fingerprint = old_fingerprint
                    error += " The last working add-on is still loaded."
                else:
                    error += " The last working add-on could not be restored."
            self.restore_state(state)
            return fingerprint, error
        self.current_pack_id = pack_id
        self.current_pack_path = path
        self.current_fingerprint = fingerprint
        if preserve_scene:
            self.restore_state(state)
        return fingerprint, None

    def _install_and_load(self, path, pack_id):
        self._clear_texture_cache()
        try:
            record = self.manager.store.install_pack(path)
        except Exception as exc:
            return str(exc)
        if record is None:
            return "Reblend could not read the built pack."
        if not self.manager.load_pack(record):
            return self.manager.load_errors.get(
                pack_id, "Reblend could not load the add-on."
            )
        return None

    def unload_current(self):
        if self.current_pack_id:
            self.manager.unload_pack(self.current_pack_id)
            self._clear_texture_cache()

    def reload_current_record(self):
        if not self.current_pack_id:
            return "No add-on is loaded."
        record = self.manager.store.record_for(self.current_pack_id)
        if record is None:
            return "The scratch add-on is missing. Reload the add-on."
        self._clear_texture_cache()
        if self.manager.load_pack(record):
            return None
        return self.manager.load_errors.get(
            self.current_pack_id, "Reblend could not load the add-on."
        )

    def uninstall_current(self):
        if self.current_pack_id:
            self._uninstall_id(self.current_pack_id)
        self.current_pack_id = None
        self.current_pack_path = None
        self.current_fingerprint = None

    def _uninstall_id(self, pack_id):
        if not pack_id:
            return
        self.manager.unload_pack(pack_id)
        if self.manager.store.record_for(pack_id) is not None:
            self.manager.uninstall_pack(pack_id)
        self._clear_texture_cache()
        state = self.packs_dir / "pack-state.json"
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
            if not data.get("disabled"):
                state.unlink()
        except (OSError, ValueError, AttributeError):
            pass

    def clear_pack(self):
        self.manager.unload_all()
        # This is the suite scratch store only. Remove valid and
        # broken leftovers so a damaged pack cannot poison the next
        # project or the harness baseline.
        if self.packs_dir.is_dir():
            for child in list(self.packs_dir.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
        self._clear_texture_cache()
        self.current_pack_id = None
        self.current_pack_path = None
        self.current_fingerprint = None

    def loaded_pack(self):
        if not self.current_pack_id:
            return None
        return self.manager.loaded.get(self.current_pack_id)

    def _clear_texture_cache(self):
        """Drop baked GL textures so changed pack patterns are real."""
        viewport = self.viewport
        textures = getattr(viewport, "_textures", {})
        if not textures:
            return
        made_current = False
        try:
            if viewport.context() is not None:
                viewport.makeCurrent()
                made_current = True
        except Exception:
            pass
        if QOpenGLContext.currentContext() is viewport.context():
            for texture in list(textures.values()):
                try:
                    texture.destroy()
                except Exception:
                    pass
        else:
            # Do not destroy GL objects without their context. Keep
            # references until host close; the cache is still clear,
            # so changed patterns bake again.
            self._retired_textures.extend(textures.values())
        textures.clear()
        if made_current:
            try:
                viewport.doneCurrent()
            except Exception:
                pass

    # -- actions, capture, measurements -----------------------------

    def pack_actions(self):
        """Real controls as (kind, label, callable), in stable order."""
        pack = self.loaded_pack()
        if pack is None:
            return []
        actions = []
        for label, button in pack.wheel_buttons.items():
            actions.append(("wheel button", label, button.click))
        for action, (_page, label, _callback) in pack.wheel_slices.items():
            actions.append((
                "wheel slice", label,
                lambda action=action: self.manager.run_pack_slice(pack.id, action),
            ))
        for label, action in pack.menu_actions.items():
            actions.append(("menu item", label, action.trigger))
        return actions

    def open_wheel(self):
        self.window._open_wheel()
        if self.window._wheel is not None:
            self.window._wheel.set_page("style")
            self.window._sync_wheel()

    def capture(self, path) -> str | None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        shader_error = getattr(self.viewport, "_shader_error", None)
        if shader_error:
            return f"The Reblend viewport could not draw. {shader_error}"
        self.viewport.set_gizmo_suppressed(True)
        try:
            with self.viewport.full_quality():
                image = self.viewport.grabFramebuffer()
        finally:
            self.viewport.set_gizmo_suppressed(False)
        if image.isNull() or not image.save(str(path), "PNG"):
            return "The viewport capture could not be written."
        if not path.is_file() or path.stat().st_size == 0:
            return "The viewport capture was empty."
        return None

    def measurements(self):
        fps, frame_ms, samples = self.viewport.frame_stats()
        triangles = self.scene_mod.total_triangles(
            self.window.scene,
            mesh_counts=self.viewport.mesh_triangle_counts(),
        )
        return {
            "objects": len(self.window.scene.get("objects", [])),
            "triangles": int(triangles),
            "fps": fps,
            "frame_ms": frame_ms,
            "samples": samples,
            "quality": self.viewport.quality_mode,
        }

    def registry_snapshot(self):
        textures = self.modules["textures"]
        inspector = self.modules["inspector_data"]
        packs_menu = self.window._packs_menu
        return {
            "loaded": set(self.manager.loaded),
            "brushes": {key: set(value) for key, value in self.manager.brushes.items()},
            "families": set(self.manager.families),
            "styles": set(textures.STYLES),
            "patterns": set(textures._PATTERNS),
            "param_ui": set(inspector.PARAM_UI),
            "help": set(inspector.FIELD_HELP),
            "overlays": list(self.viewport._overlay_callbacks),
            "pack_menu": [action.text() for action in packs_menu.actions()] if packs_menu else [],
            "sections": list(getattr(self.window, "_sections", {})),
        }

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.window._play_timer.stop()
            self.manager.unload_all()
            self.window.close()
        finally:
            self._remove_scratch()

    def _remove_scratch(self):
        if self._owns_scratch:
            shutil.rmtree(self.scratch_root, ignore_errors=True)
