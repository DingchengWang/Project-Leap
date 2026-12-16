"""Production restart pill with synthetic controller state and isolated settings.

Default offscreen checks do not claim AppKit stacking acceptance. Set
LEAP_RESTART_NATIVE=1 with QT_QPA_PLATFORM=cocoa for the coordinated native pass.
"""
from __future__ import annotations

import json
import ctypes
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, Property, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from leap_desktop.controller import Controller
from leap_desktop.paths import AppPaths
from test_fluorescence_import_ui import OffscreenImportHarness
from tools.refinement_ui_probe import QtUiHarness
import shiboken6


class CountdownController(Controller):
    def show_countdown(self, value, token="synthetic-update-1"):
        next_token = token if value else ""
        if self._restart_display_token != next_token:
            self._restart_deadline = None
        self._restart_countdown = value
        self._restart_display_token = next_token
        self.changed.emit()


class MotionAppearance(QObject):
    changed = Signal()
    dark = Property(bool, lambda self: self._dark, notify=changed)
    reducedMotion = Property(bool, lambda self: self._reduced, notify=changed)
    accent = Property(QColor, lambda self: QColor("#007aff"), constant=True)

    def __init__(self):
        super().__init__()
        self._dark = self._reduced = False

    def set_state(self, *, dark=False, reduced=False):
        self._dark, self._reduced = dark, reduced
        self.changed.emit()


class RestartPillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leap-restart-pill-", dir="/private/tmp")
        self.addCleanup(temporary.cleanup)
        self.paths = AppPaths(Path(temporary.name) / "data", config_dir=Path(temporary.name) / "config")
        self.enterContext(patch.object(Controller, "_initial_status", return_value=None))
        self.backend = CountdownController(self.paths)
        self.backend._timer.stop()
        self.backend._refresh_modules()
        self.backend.setPage("settings")
        output = os.environ.get("LEAP_RESTART_UI_EVIDENCE_DIR")
        self.output = Path(output) / self.id().split(".")[-1] if output else None
        if os.environ.get("LEAP_RESTART_NATIVE") == "1":
            self.ui = QtUiHarness(self.backend, output=self.output)
        else:
            appearance = MotionAppearance()
            with patch("test_fluorescence_import_ui.AppearanceFixture", return_value=appearance):
                self.ui = OffscreenImportHarness(self.backend, output=self.output)
        self.window = self.ui.window
        self.pill = self.window.findChild(QObject, "restartCountdownWindow")
        self.assertIsNotNone(self.pill)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.backend.show_countdown(0)
        self.ui.settle(20)
        # Release the explicitly retained transient-window wrapper before its
        # QML engine; PySide otherwise revisits its parent graph at final GC.
        shiboken6.delete(self.pill)
        self.pill = None
        self.ui.dispose()
        shiboken6.delete(self.backend)

    def motion(self, *, dark=False, reduced=False):
        appearance = self.ui.appearance
        if isinstance(appearance, MotionAppearance):
            appearance.set_state(dark=dark, reduced=reduced)
        else:
            appearance._dispatch(json.dumps({"dark": dark, "accent": list(appearance.accent.getRgbF()),
                                             "reducedMotion": reduced}).encode(), None)
        self.ui.settle(20)

    def capture(self, name):
        if not self.output:
            return
        self.output.mkdir(parents=True, exist_ok=True)
        for suffix, window in (("workspace", self.window), ("pill", self.pill)):
            self.assertTrue(window.grabWindow().save(str(self.output / f"{name}-{suffix}.png")))
        (self.output / f"{name}.json").write_text(json.dumps({
            "platform": self.app.platformName(), "message": self.pill.property("message"),
            "pill_geometry": [self.pill.x(), self.pill.y(), self.pill.width(), self.pill.height()],
            "window_geometry": [self.window.x(), self.window.y(), self.window.width(), self.window.height()],
            "native": os.environ.get("LEAP_RESTART_NATIVE") == "1"}, ensure_ascii=False, indent=2))

    def test_three_languages_fixed_geometry_and_only_digit_changes(self):
        expected = {"en": "Restarting in %s…", "es": "Reiniciando en %s…", "zh": "将在 %s 秒后重启…"}
        for width, height in ((1210, 820), (900, 620)):
            self.window.setWidth(width); self.window.setHeight(height)
            for language, template in expected.items():
                self.backend.show_countdown(0); self.ui.settle(20)
                self.backend.setLanguage(language); self.ui.settle(20)
                for dark in (False, True):
                    self.motion(dark=dark)
                    geometry = []
                    positions = []
                    for number in (3, 2, 1):
                        self.backend.show_countdown(number); self.ui.settle(180)
                        self.assertTrue(self.pill.isVisible())
                        self.assertEqual(self.pill.property("message"), template % number)
                        geometry.append((self.pill.width(), self.pill.height(), self.pill.x(), self.pill.y()))
                        prefix = self.pill.findChild(QObject, "restartCountdownPrefix")
                        suffix = self.pill.findChild(QObject, "restartCountdownSuffix")
                        positions.append((prefix.x(), prefix.y(), suffix.x(), suffix.y()))
                        self.assertEqual(self.pill.findChild(QObject, "restartCountdownDigit").property("text"), str(number))
                        self.capture(f"{language}-{'dark' if dark else 'light'}-{width}-{number}")
                    self.assertEqual(len(set(geometry)), 1)
                    self.assertEqual(len(set(positions)), 1)
                    self.assertEqual(self.pill.width(), 256)
                    self.assertEqual(self.pill.height(), 42)
                    self.assertAlmostEqual(self.pill.x() + self.pill.width() / 2,
                                           self.window.x() + self.window.width() / 2, delta=1)
        self.assertFalse(self.ui.warnings, self.ui.warnings)

    def test_first_painted_frame_acknowledges_each_token_once(self):
        self.backend.show_countdown(3)
        self.ui.wait_until(lambda: self.backend._restart_deadline is not None)
        first_deadline = self.backend._restart_deadline
        self.assertEqual(self.pill.property("presentedToken"), "synthetic-update-1")
        for number in (2, 1):
            self.backend.show_countdown(number); self.ui.settle(180)
        self.assertEqual(self.backend._restart_deadline, first_deadline)
        self.backend.show_countdown(3, "synthetic-update-2")
        self.ui.wait_until(lambda: self.backend._restart_deadline is not None)
        self.assertGreater(self.backend._restart_deadline, first_deadline)
        self.assertEqual(self.pill.property("presentedToken"), "synthetic-update-2")
        self.backend.show_countdown(0); self.ui.settle()
        self.assertFalse(self.pill.isVisible())
        self.assertFalse(self.ui.warnings, self.ui.warnings)

    def test_hidden_and_minimized_window_restore_before_first_frame_ack(self):
        for index, hide in enumerate((self.window.hide, self.window.showMinimized)):
            self.backend.show_countdown(0); self.ui.settle(20)
            hide(); self.ui.settle(30)
            self.backend.show_countdown(3, f"restored-update-{index}")
            self.assertIsNone(self.backend._restart_deadline)
            self.ui.wait_until(lambda: self.backend._restart_deadline is not None)
            self.assertTrue(self.window.isVisible())
            self.assertNotEqual(self.window.visibility(), self.window.Visibility.Minimized)
            self.assertTrue(self.pill.isVisible())

    def test_reduced_motion_keeps_static_digits_and_input_is_nonmodal(self):
        self.motion(reduced=True)
        self.backend.show_countdown(3); self.ui.settle(30)
        transition = self.pill.findChild(QObject, "restartCountdownDigitTransition")
        digit = self.pill.findChild(QObject, "restartCountdownDigit")
        for value in (2, 1):
            self.backend.show_countdown(value); self.ui.settle(20)
            self.assertFalse(transition.property("running"))
            self.assertEqual(digit.property("opacity"), 1)
            self.assertEqual(digit.property("text"), str(value))
        self.assertEqual(self.pill.modality(), Qt.WindowModality.NonModal)
        self.assertTrue(self.pill.flags() & Qt.WindowType.WindowDoesNotAcceptFocus)
        self.assertTrue(self.pill.flags() & Qt.WindowType.WindowTransparentForInput)
        self.assertIs(self.pill.transientParent(), self.window)
        self.assertFalse(self.window.findChild(QObject, "workspaceLayout").property("enabled"))
        for name in ("quitShortcut", "openImageShortcut", "analysisPageShortcut", "jobsPageShortcut",
                     "maintenancePageShortcut", "settingsPageShortcut"):
            self.assertFalse(self.window.findChild(QObject, name).property("enabled"), name)
        self.window.close(); self.ui.settle(30)
        self.assertTrue(self.window.isVisible())
        self.backend.show_countdown(0); self.ui.settle(30)
        self.assertTrue(self.window.findChild(QObject, "workspaceLayout").property("enabled"))
        self.assertTrue(self.window.findChild(QObject, "quitShortcut").property("enabled"))
        self.assertFalse(self.ui.warnings, self.ui.warnings)

    @unittest.skipUnless(os.environ.get("LEAP_RESTART_NATIVE") == "1", "AppKit window ordering requires the native pass")
    def test_native_pill_sits_above_embedded_views_without_taking_focus(self):
        self.backend.setPage("analysis"); self.ui.settle()
        self.window.requestActivate()
        self.ui.wait_until(self.window.isActive)
        self.backend.show_countdown(3); self.ui.settle(180)
        self.assertIsNot(self.app.focusWindow(), self.pill)
        # QWindow.winId is the NSView handle used by the existing AppKit probe.
        # Check public NSWindow levels on the GUI thread, including embedded views.
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        pointer = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        integer = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        boolean = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        def level(window):
            native_window = pointer(int(window.winId()), objc.sel_registerName(b"window"))
            self.assertTrue(native_window)
            return integer(native_window, objc.sel_registerName(b"level"))
        pill_level = level(self.pill)
        pill_native = pointer(int(self.pill.winId()), objc.sel_registerName(b"window"))
        self.assertFalse(boolean(pill_native, objc.sel_registerName(b"isKeyWindow")))
        for underlying in (self.window, self.ui.native_style.navigationWindow, self.ui.native_style.ageWindow):
            self.assertGreater(pill_level, level(underlying))
        previous_page = self.backend.page
        self.ui.native_probe.press(self.ui.native_style.navigationWindow, "page:jobs")
        self.ui.settle()
        self.assertEqual(self.backend.page, previous_page)
        self.capture("native-analysis-window-order")
        self.assertFalse(self.ui.warnings, self.ui.warnings)


if __name__ == "__main__":
    unittest.main()
