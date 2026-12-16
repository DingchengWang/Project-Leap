"""Counting color controls with a real QML page and isolated controller state.

No model, source images, installed components, or native navigation bridge are
needed. Offscreen checks cover the transaction and UI contract; Cocoa acceptance
is separately required to verify the system color panel and its HEX entry.
"""
from __future__ import annotations

import ctypes
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import QObject, Property, QMetaObject, Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import shiboken6

from leap_desktop.controller import Controller
from leap_desktop.paths import AppPaths


class FixtureAppearance(QObject):
    dark = Property(bool, lambda self: False, constant=True)
    reducedMotion = Property(bool, lambda self: True, constant=True)
    accent = Property(QColor, lambda self: QColor("#007AFF"), constant=True)


class NativeColorPanel:
    """Use public AppKit control actions in the current test process only."""
    def __init__(self):
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        self.objc = objc
        self.send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        self.send_one = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        self.number = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        self.set_number = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", objc))
        self.at = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)(("objc_msgSend", objc))
        self.responds = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        self.utf8 = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        self.panel = self.send(objc.objc_getClass(b"NSColorPanel"), self.sel("sharedColorPanel"))
        self.original_mode = self.number(self.panel, self.sel("mode"))

    def sel(self, value):
        return self.objc.sel_registerName(value.encode())

    def text(self, view, property_name):
        selector = self.sel(property_name)
        if not self.responds(view, self.sel("respondsToSelector:"), selector):
            return ""
        value = self.send(view, selector)
        return self.utf8(value, self.sel("UTF8String")).decode() if value else ""

    def find(self, property_name, value):
        stack = [self.send(self.panel, self.sel("contentView"))]
        seen = set()
        while stack:
            view = stack.pop()
            if view in seen:
                continue
            seen.add(view)
            if self.text(view, property_name) == value:
                if self.responds(view, self.sel("respondsToSelector:"), self.sel("controlView")):
                    return self.send(view, self.sel("controlView")) or view
                return view
            for name in ("subviews", "accessibilityChildren"):
                if self.responds(view, self.sel("respondsToSelector:"), self.sel(name)):
                    children = self.send(view, self.sel(name))
                    stack.extend(self.at(children, self.sel("objectAtIndex:"), index)
                                 for index in range(self.number(children, self.sel("count"))))
        raise AssertionError("Native color control is missing: " + value)

    def enter_hex(self, value):
        # NSColorPanelModeRGB = 1, as declared by AppKit's NSColorPanel.h.
        self.set_number(self.panel, self.sel("setMode:"), 1)
        QApplication.processEvents()
        QTest.qWait(30)
        field = self.find("accessibilityIdentifier", "hex")
        make_string = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(
            ("objc_msgSend", self.objc))
        text = make_string(self.objc.objc_getClass(b"NSString"), self.sel("stringWithUTF8String:"), value.encode())
        self.send_one(field, self.sel("setStringValue:"), text)
        send_action = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(
            ("objc_msgSend", self.objc))
        if not send_action(field, self.sel("sendAction:to:"),
                           self.send(field, self.sel("action")), self.send(field, self.sel("target"))):
            raise AssertionError("Native HEX field rejected its editing action")

    def accept(self):
        cell = self.send(self.panel, self.sel("defaultButtonCell"))
        button = self.send(cell, self.sel("controlView"))
        if not button:
            raise AssertionError("Native color panel has no default button")
        self.send_one(button, self.sel("performClick:"), None)

    def restore_mode(self):
        self.set_number(self.panel, self.sel("setMode:"), self.original_mode)


class CountingColorUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="leap-color-ui-", dir="/private/tmp")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.paths = AppPaths(root / "data", config_dir=root / "config")
        with patch.object(Controller, "_initial_status", return_value=None):
            self.backend = Controller(self.paths)
            self.backend._timer.stop()
            self.backend._refresh_modules()
            self.backend._module_states["cell-counting"].update(installed=True, status="ready", message="")
            self.backend.selectModule("cell-counting")
            self.backend._image_info = {
                "path": str(root / "synthetic-source.tif"), "name": "Synthetic metadata only",
                "series_count": 1, "selected_series": 0, "time_count": 1, "selected_time": 0,
                "channel_count": 3, "channel_hints": ["DAPI", "eGFP", "Biocytin"],
                "channel_colors": ["", "", ""], "width": 64, "height": 64, "z_count": 1,
                "physical_size_um": {"x": .2, "y": .2}, "support_channel": 1,
                "support_marker": "eGFP", "display_channels": [1]}
            self.backend._channel_roles = ["DAPI", "eGFP", "Biocytin"]
            self.backend._series_index = self.backend._time_index = 0
            self.backend._status = "ready"
            self.appearance = FixtureAppearance()
            self.engine = QQmlApplicationEngine()
            self.warnings = []
            self.engine.warnings.connect(lambda values: self.warnings.extend(str(value) for value in values))
            self.engine.rootContext().setContextProperty("backend", self.backend)
            self.engine.rootContext().setContextProperty("appearance", self.appearance)
            self.backend.locale.install_on(self.app, self.engine)
            pages = (ROOT / "app/leap_desktop/qml/pages").as_uri()
            harness = root / "fixture.qml"
            harness.write_text('''
import QtQuick
import QtQuick.Controls
import "''' + pages + '''" as Pages
ApplicationWindow {
    id: window
    visible: true
    width: 1210; height: 1100
    QtObject {
        id: workspaceState
        readonly property bool editable: !backend.parametersLocked && !backend.maintenanceBusy
        readonly property bool hasImage: !!backend.imageInfo.path
        readonly property bool hasSourcePreview: false
        readonly property bool metadataReady: hasImage && backend.imageInfo.channel_count > 0
        readonly property bool needsSeriesSelection: false
        readonly property bool needsTimeSelection: false
        readonly property bool moduleReady: true
        readonly property bool statusFirst: false
        readonly property bool wide: window.width >= 1000
        readonly property real height: window.height
        function sourcePreviewLabel() { return "" }
        function shapeText() { return "64 x 64" }
        function calibrationText() { return "0.2 x 0.2 µm" }
        function stateText(value) { return value }
        function stateTone(value) { return "neutral" }
        function warnMultiFileDrop() {}
    }
    ScrollView {
        id: scroll
        objectName: "colorFixtureScroll"
        anchors.fill: parent
        contentWidth: availableWidth
        Pages.CountingInput {
            width: scroll.availableWidth
            workspace: workspaceState
        }
    }
}
''', encoding="utf-8")
            self.engine.load(QUrl.fromLocalFile(str(harness)))
            self.assertTrue(self.engine.rootObjects(), self.warnings)
            self.window = self.engine.rootObjects()[0]
            self.settle()
        self.addCleanup(self.dispose)

    def dispose(self):
        dialog = self.find("countChannelColorDialog")
        QMetaObject.invokeMethod(dialog, "reject")
        self.backend._maintenance_busy = False
        self.backend.counting.close()
        self.settle()
        self.app.removeTranslator(self.backend.locale._installed_translator)
        shiboken6.delete(self.engine)
        shiboken6.delete(self.backend)

    def settle(self):
        self.app.processEvents()
        QTest.qWait(30)
        self.app.processEvents()

    def find(self, name):
        found = self.window.findChild(QObject, name)
        if found is None:
            stack = [self.window.contentItem()]
            while stack and found is None:
                item = stack.pop()
                if item.objectName() == name:
                    found = item
                stack.extend(item.childItems())
        self.assertIsNotNone(found, name)
        return found

    def evaluate(self, target, expression):
        query = QQmlExpression(self.engine.contextForObject(target), target, expression)
        result = query.evaluate()
        self.assertFalse(query.hasError(), query.error().toString())
        return result[0] if isinstance(result, tuple) else result

    def open_color(self, index=0):
        self.window.requestActivate()
        self.settle()
        button = self.find("countColor_" + str(index))
        button.forceActiveFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.settle()
        dialog = self.find("countChannelColorDialog")
        self.assertTrue(dialog.property("visible"))
        return dialog

    def test_color_panel_commits_only_on_accept_and_reset_preserves_source_channels(self):
        self.assertEqual(self.find("countColor_0").property("text"), "#0000FF")
        self.assertFalse(self.find("countResetColor_0").isEnabled())
        self.assertTrue(self.find("countColor_0").isEnabled())  # C1 need not be selected for display.
        dialog = self.open_color(0)
        self.assertEqual(dialog.property("selectedColor"), QColor("#0000FF"))
        self.assertEqual(self.evaluate(dialog, "Number(options)"), 0)
        dialog.setProperty("selectedColor", QColor("#12ab34"))
        self.settle()
        self.assertEqual(self.backend.imageInfo["channel_colors"], ["", "", ""])
        QMetaObject.invokeMethod(dialog, "reject")
        self.settle()
        self.assertEqual(self.backend.imageInfo["channel_colors"], ["", "", ""])

        dialog = self.open_color(0)
        if self.app.platformName() == "cocoa":
            panel = NativeColorPanel()
            self.addCleanup(panel.restore_mode)
            panel.enter_hex("12AB34")
            panel.accept()
        else:
            dialog.setProperty("selectedColor", QColor("#12ab34"))
            QMetaObject.invokeMethod(dialog, "accept")
        self.settle()
        self.assertEqual(self.backend.imageInfo["channel_colors"], ["#12ab34", "", ""])
        self.assertEqual(self.find("countColor_0").property("text"), "#12AB34")
        self.assertEqual(self.backend.countDisplayChannels, [1])
        self.assertEqual(self.backend.channelRoles, ["DAPI", "eGFP", "Biocytin"])
        reset = self.find("countResetColor_0")
        self.assertTrue(reset.isEnabled())
        self.window.requestActivate()
        self.settle()
        reset.forceActiveFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.settle()
        self.assertEqual(self.backend.imageInfo["channel_colors"], ["", "", ""])
        self.assertEqual(self.find("countColor_0").property("text"), "#0000FF")
        self.assertFalse(reset.isEnabled())
        self.assertFalse(self.warnings)

    def test_pending_color_closes_when_context_changes_or_parameters_lock(self):
        for change in ("input", "series", "time", "module", "locked"):
            with self.subTest(change=change):
                self.backend._active_module_id = "cell-counting"
                self.backend._maintenance_busy = False
                self.backend.changed.emit()
                self.settle()
                dialog = self.open_color(1)
                dialog.setProperty("selectedColor", QColor("#123456"))
                if change == "input":
                    self.backend._image_info = dict(self.backend._image_info)
                elif change == "series":
                    self.backend._series_index += 1
                elif change == "time":
                    self.backend._time_index += 1
                elif change == "module":
                    self.backend._activate_module("project-leap-2d")
                else:
                    self.backend._maintenance_busy = True
                self.backend.changed.emit()
                self.settle()
                self.assertFalse(dialog.property("visible"))
                self.assertEqual(self.find("countingInputPage").property("colorSelectionToken"), "")
                QMetaObject.invokeMethod(dialog, "accept")  # A late acceptance cannot recolor another context.
                self.settle()
                self.assertEqual(self.backend._sessions["cell-counting"].image_info["channel_colors"], ["", "", ""])
        self.assertFalse(self.find("countColor_0").isEnabled())
        self.assertFalse(self.find("countResetColor_0").isEnabled())
        self.assertFalse(self.warnings)

    def test_explanation_and_color_controls_fit_three_languages_and_widths(self):
        before = copy.deepcopy(self.backend.imageInfo)
        roles = list(self.backend.channelRoles)
        for language, expected in (
                ("zh", "DAPI 用于检测细胞核，辅助通道独立检测胞体。"),
                ("es", "El canal DAPI permite detectar los núcleos. El canal de apoyo detecta los cuerpos celulares de forma independiente."),
                ("en", "DAPI detects nuclei. The support channel separately detects cell bodies.")):
            self.backend.setLanguage(language)
            for width in (1210, 900):
                self.window.setWidth(width)
                self.settle()
                self.assertEqual(self.find("countAnalysisChannelsExplanation").property("text"), expected)
                for index in range(3):
                    row = self.find("countSourceChannel_" + str(index))
                    for name in ("countDisplayChannel_", "countColor_", "countResetColor_"):
                        control = self.find(name + str(index))
                        rectangle = control.mapRectToItem(row, control.boundingRect())
                        self.assertGreaterEqual(rectangle.left(), 0)
                        self.assertLessEqual(rectangle.right(), row.width())
                        self.assertGreaterEqual(rectangle.top(), 0)
                        self.assertLessEqual(rectangle.bottom(), row.height())
                        self.assertTrue(self.evaluate(control, "Accessible.name.length > 0"))
                    color = self.find("countColor_" + str(index))
                    name = self.backend.locale.translate("通道 %1 的显示颜色").replace("%1", str(index + 1))
                    hint = self.backend.locale.translate("在系统色盘中选择颜色，或在颜色滑块中输入十六进制色码。")
                    self.assertEqual(self.evaluate(color, "Accessible.name"), name + ": " + color.property("text"))
                    self.assertEqual(self.evaluate(color, "Accessible.description"), hint)
                    self.assertEqual(self.evaluate(color, "ToolTip.text"), hint)
                    reset = self.find("countResetColor_" + str(index))
                    self.assertEqual(reset.property("text"), {"en": "Reset", "es": "Restablecer", "zh": "恢复默认"}[language])
                    reset_name = self.backend.locale.translate("恢复通道 %1 的默认颜色").replace("%1", str(index + 1))
                    self.assertEqual(self.evaluate(reset, "Accessible.name"), reset_name)
            dialog = self.open_color(0)
            title = self.backend.locale.translate("选择通道 %1 的显示颜色").replace("%1", "1")
            self.assertEqual(dialog.property("title"), title)
            QMetaObject.invokeMethod(dialog, "reject")
            self.settle()
            self.assertEqual(self.backend.imageInfo, before)
            self.assertEqual(self.backend.channelRoles, roles)
        self.assertFalse(self.warnings)


if __name__ == "__main__":
    unittest.main()
