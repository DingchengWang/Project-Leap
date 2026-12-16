"""Module progress ownership in production QML with isolated application data.

The controller and QML are real. Native windows are empty test placeholders;
maintenance emits controlled signals without downloading, installing or reading
images. These checks do not cover native compositor styling or data migration.
"""
from __future__ import annotations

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

from PySide6.QtCore import QObject, QPoint, Property, Qt, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import shiboken6

from leap_desktop import maintenance, modules
from leap_desktop.controller import Controller
from leap_desktop.paths import AppPaths


FUTURE_ID = "qa-future-module"
FUTURE_MODULE = {
    "id": FUTURE_ID, "name": "Future module fixture", "version": "1.0.0",
    "entrypoint": "fixture.worker", "import_module": "fixture.importer",
    "github_url": "", "needs_fiji": False, "input_page": "fluorescence",
}


class AppearanceFixture(QObject):
    dark = Property(bool, lambda self: False, constant=True)
    reducedMotion = Property(bool, lambda self: False, constant=True)
    accent = Property(QColor, lambda self: QColor("#007aff"), constant=True)


class NativeWindowsFixture(QObject):
    navigationWindow = Property(QObject, lambda self: None, constant=True)
    ageWindow = Property(QObject, lambda self: None, constant=True)
    ageAvailable = Property(bool, lambda self: False, constant=True)


class ControlledTask(QObject):
    progress = Signal(float, str)
    result = Signal(object)
    problem = Signal(str)
    finished = Signal()

    def __init__(self, function, *args, **kwargs):
        super().__init__()
        self.function, self.args, self.kwargs = function, args, kwargs
        self.started = False

    def start(self):
        self.started = True


def visual_items(item):
    yield item
    for child in item.childItems():
        yield from visual_items(child)


class ModuleProgressUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leap-module-progress-", dir="/private/tmp")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.paths = AppPaths(root / "Project Leap Support", config_dir=root / "config")
        self.enterContext(patch.object(modules, "CATALOG", (*modules.CATALOG, FUTURE_MODULE)))
        self.enterContext(patch.object(Controller, "_initial_status", return_value=None))
        self.states = [{"id": module["id"], "installed": True, "status": "ready",
                        "message": "", "component_version": module["version"]}
                       for module in modules.list_modules()]
        self.enterContext(patch.object(maintenance, "list_statuses",
                                     side_effect=lambda home: [dict(state) for state in self.states]))
        self.tasks = []
        self.enterContext(patch("leap_desktop.controller.MaintenanceTask", side_effect=self.make_task))
        self.backend = Controller(self.paths)
        self.backend._timer.stop()
        self.backend._refresh_modules()
        self.backend.setPage("maintenance")
        self.appearance = AppearanceFixture()
        self.native = NativeWindowsFixture()
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda values: self.warnings.extend(str(value) for value in values))
        self.backend.locale.install_on(self.app, self.engine)
        self.engine.rootContext().setContextProperty("backend", self.backend)
        self.engine.rootContext().setContextProperty("appearance", self.appearance)
        self.engine.rootContext().setContextProperty("nativeStyle", self.native)
        self.engine.load(QUrl.fromLocalFile(str(self.paths.qml)))
        self.addCleanup(self.dispose)
        self.assertTrue(self.engine.rootObjects(), self.warnings)
        self.window = self.engine.rootObjects()[0]
        self.window.setHeight(1100)
        self.settle()
        self.assertEqual(len(self.bars()), 3)

    def dispose(self):
        self.backend._maintenance_busy = False
        self.backend._maintenance_thread = None
        self.backend._timer.stop()
        self.backend._notice_timer.stop()
        self.app.removeTranslator(self.backend.locale._installed_translator)
        shiboken6.delete(self.engine)
        shiboken6.delete(self.backend)
        self.app.processEvents()

    def make_task(self, function, *args, **kwargs):
        task = ControlledTask(function, *args, **kwargs)
        self.tasks.append(task)
        return task

    def settle(self):
        self.app.processEvents()
        QTest.qWait(30)
        self.app.processEvents()

    def items(self):
        return list(visual_items(self.window.contentItem()))

    def find(self, name):
        return next(item for item in self.items() if item.objectName() == name)

    def bars(self):
        return [item for item in self.items() if item.objectName().startswith("maintenanceProgress_")]

    def click(self, name):
        item = self.find(name)
        self.assertTrue(item.isEnabled(), name)
        self.assertTrue(item.isVisible(), name)
        scroll = self.find("maintenanceScroll")
        flick = scroll.property("contentItem")
        point = item.mapToItem(flick, item.boundingRect().center())
        flick.setProperty("contentY", max(0, min(flick.property("contentHeight") - flick.height(),
                                                flick.property("contentY") + point.y() - flick.height() / 2)))
        self.settle()
        point = item.mapToScene(item.boundingRect().center())
        self.assertGreater(point.y(), 0)
        self.assertLess(point.y(), self.window.height())
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(round(point.x()), round(point.y())))
        self.settle()

    def assert_owner(self, identifier=None, fraction=None):
        self.assertEqual(len(self.bars()), 3)
        for state in self.states:
            module_id = state["id"]
            bar = self.find("maintenanceProgress_" + module_id)
            active = module_id == identifier
            self.assertEqual(bar.property("active"), active, module_id)
            self.assertEqual(bar.isVisible(), active, module_id)
            if active and fraction is not None:
                self.assertAlmostEqual(bar.property("progress"), fraction)
            button = self.find("installModule_" + module_id)
            self.assertEqual(button.property("text") == self.backend.locale.translate("正在维护…"), active)
            if self.backend.maintenanceBusy:
                for prefix in ("installModule_", "repairModule_", "removeModule_"):
                    self.assertFalse(self.find(prefix + module_id).isEnabled())

    def finish(self, task, status="intact"):
        task.result.emit({"status": status, "message": "Controlled maintenance result"})
        task.finished.emit()
        self.settle()
        self.assertFalse(self.backend.maintenanceBusy)
        self.assert_owner()

    def assert_card_buttons_fit(self):
        for state in self.states:
            controls = [self.find(prefix + state["id"])
                        for prefix in ("installModule_", "repairModule_", "removeModule_")]
            flow = controls[0].parentItem()
            for control in controls:
                rectangle = control.mapRectToItem(flow, control.boundingRect())
                self.assertGreaterEqual(rectangle.left(), 0)
                self.assertLessEqual(rectangle.right(), flow.width())
                self.assertGreaterEqual(rectangle.top(), 0)
                self.assertLessEqual(rectangle.bottom(), flow.height())
                self.assertLessEqual(control.mapRectToScene(control.boundingRect()).right(), self.window.width())

    def test_each_existing_and_future_module_owns_its_repair_progress(self):
        self.assertEqual(self.backend.maintenanceModuleId, "")
        meta = self.backend.metaObject()
        self.assertFalse(meta.property(meta.indexOfProperty("maintenanceModuleId")).isWritable())
        for language in ("en", "es", "zh"):
            self.backend.setLanguage(language)
            for width in (1210, 900):
                self.window.setWidth(width)
                self.settle()
                self.assert_card_buttons_fit()
                for state in self.states:
                    identifier = state["id"]
                    with self.subTest(language=language, width=width, module=identifier):
                        self.click("repairModule_" + identifier)
                        task = self.tasks[-1]
                        self.assertTrue(task.started)
                        self.assertIs(task.function, maintenance.repair_component)
                        self.assertEqual(task.kwargs["module_id"], identifier)
                        self.assertEqual(self.backend.maintenanceModuleId, identifier)
                        task.progress.emit(.4, "正在准备组件。")
                        self.settle()
                        self.assert_owner(identifier, .4)
                        self.assert_card_buttons_fit()
                        self.finish(task)
        self.assertFalse(self.warnings)

    def test_navigation_does_not_move_progress_to_selected_analysis_module(self):
        self.click("repairModule_" + FUTURE_ID)
        task = self.tasks[-1]
        task.progress.emit(.35, "正在准备组件。")
        self.backend.selectModule(modules.COUNTING_MODULE_ID)
        self.backend.setPage("settings")
        self.backend.setPage("maintenance")
        self.settle()
        for language, expected in (("es", "Preparando componentes."), ("zh", "正在准备组件。"),
                                   ("en", "Preparing components.")):
            self.backend.setLanguage(language)
            self.settle()
            self.assertEqual(self.backend.activeModuleId, modules.COUNTING_MODULE_ID)
            self.assertEqual(self.backend.maintenanceModuleId, FUTURE_ID)
            self.assertEqual(self.backend.maintenanceMessage, expected)
            self.assertEqual(self.find("maintenanceMessage").property("text"), expected)
            self.assert_owner(FUTURE_ID, .35)
        self.finish(task)
        self.assertFalse(self.warnings)

    def test_result_and_problem_keep_progress_until_task_finished(self):
        for kind in ("intact", "ready", "failed", "problem"):
            with self.subTest(result=kind):
                self.click("repairModule_" + modules.DEFAULT_MODULE_ID)
                task = self.tasks[-1]
                task.progress.emit(.75, "Verifying")
                if kind == "problem":
                    task.problem.emit("Controlled worker exception")
                else:
                    task.result.emit({"status": kind, "message": "Controlled result"})
                self.settle()
                self.assertTrue(self.backend.maintenanceBusy)
                self.assert_owner(modules.DEFAULT_MODULE_ID, .75)
                previous_count = len(self.tasks)
                self.backend.repairModule(modules.COUNTING_MODULE_ID)
                self.assertEqual(len(self.tasks), previous_count)
                task.finished.emit()
                self.settle()
                self.assertFalse(self.backend.maintenanceBusy)
                self.assert_owner()
        self.assertFalse(self.warnings)

    def test_targetless_storage_work_does_not_reuse_previous_card(self):
        self.click("repairModule_" + modules.DEFAULT_MODULE_ID)
        self.finish(self.tasks[-1])
        self.backend.refreshStorageUsage()
        task = self.tasks[-1]
        task.progress.emit(.6, "Inspecting disposable task storage")
        self.settle()
        self.assertTrue(self.backend.maintenanceBusy)
        self.assertEqual(self.backend.maintenanceModuleId, "")
        self.assert_owner()
        task.result.emit({"status": "inspected", "tasks": [], "message": "Storage inspection complete"})
        task.finished.emit()
        self.settle()
        self.assertFalse(self.backend.maintenanceBusy)
        self.assert_owner()
        self.assertFalse(self.warnings)

    def test_future_module_install_uses_same_card_ownership(self):
        future = next(state for state in self.states if state["id"] == FUTURE_ID)
        future.update(installed=False, status="not_installed")
        self.backend._refresh_modules()
        self.backend.changed.emit()
        self.settle()
        self.click("installModule_" + FUTURE_ID)
        task = self.tasks[-1]
        self.assertIs(task.function, maintenance.install_component)
        task.progress.emit(.2, "Preparing future module")
        self.settle()
        self.assert_owner(FUTURE_ID, .2)
        future.update(installed=True, status="ready")
        self.finish(task, "ready")
        self.assertFalse(self.warnings)

    def test_storage_card_shows_support_path_without_retired_name(self):
        self.backend.setPage("settings")
        self.settle()
        card = self.find("storageDataCard")
        texts = [item.property("text") for item in visual_items(card)
                 if item.isVisible() and isinstance(item.property("text"), str)]
        self.assertIn(str(self.paths.home), texts)
        self.assertIn("Project Leap Support", self.backend.dataLocation)
        visible_texts = [item.property("text") for item in self.items()
                         if item.isVisible() and isinstance(item.property("text"), str)]
        self.assertFalse(any("Project Leap Prototype D" in text for text in visible_texts))
        self.assertFalse(self.warnings)


if __name__ == "__main__":
    unittest.main()
