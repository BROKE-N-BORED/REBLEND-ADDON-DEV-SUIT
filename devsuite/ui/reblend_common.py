"""Shared click-only Reblend discovery for the Phase 3 windows."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from devsuite.reblend_host.discovery import find_reblend, validate_reblend
from devsuite.reblend_host.host import ReblendHost, ReblendHostError

SETTINGS_KEY = "reblend/folder"


def make_host(settings, install=None):
    """Return ``(host, error)`` for an installed or chosen Reblend."""
    if install is None:
        remembered = settings.value(SETTINGS_KEY, "") if settings else ""
        install, error = find_reblend(remembered=remembered or None)
        if error:
            return None, error
    try:
        return ReblendHost(install), None
    except ReblendHostError as exc:
        return None, str(exc)


def choose_reblend(parent, settings):
    """Ask for a folder by clicking. Returns ``(install, error)``."""
    folder = QFileDialog.getExistingDirectory(
        parent, "Choose Reblend folder", str(Path.home())
    )
    if not folder:
        return None, None
    install, error = validate_reblend(folder, "chosen folder")
    if install is not None and settings is not None:
        settings.setValue(SETTINGS_KEY, str(install.root))
        settings.sync()
    return install, error


def project_problem(project):
    if project is None:
        return "No project open. Open a Reblend project in chat first."
    if "reblend" not in project.targets:
        return "This project does not target Reblend."
    return None


def attach_host(layout, placeholder, host):
    """Attach one host once, replacing the placeholder visually."""
    placeholder.hide()
    if layout.indexOf(host.window) < 0:
        layout.addWidget(host.window, 1)
    host.window.show()


def detach_and_close_host(layout, placeholder, host):
    """Remove a terminal Reblend window before closing its host."""
    if host is None:
        return
    window = host.window
    layout.removeWidget(window)
    window.hide()
    window.setParent(None)
    host.close()
    window.deleteLater()
    placeholder.show()
