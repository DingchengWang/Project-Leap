"""Fluorescence import controls with real QML/controller and disposable inputs.

Offscreen fixtures replace only native windows and appearance. These checks do
not validate AppKit rendering, decode scientific images, or launch workers.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.refinement_ui_probe import QtUiHarness
from PySide6.QtCore import QObject, Property, QProcess, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QImage
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from leap_desktop import modules
from leap_desktop.controller import Controller, WorkerContext
from leap_desktop.paths import AppPaths, write_json
from leap_desktop.run_details import RunDetails
import shiboken6


class NativeWindowsFixture(QObject):
    navigationWindow = Property(QObject, lambda self: None, constant=True)
    ageWindow = Property(QObject, lambda self: None, constant=True)


class AppearanceFixture(QObject):
    dark = Property(bool, lambda self: False, constant=True)
    reducedMotion = Property(bool, lambda self: True, constant=True)
    accent = Property(QColor, lambda self: QColor("#007aff"), constant=True)


class OffscreenImportHarness(QtUiHarness):
    def __init__(self, backend, output=None):
        self.app = QApplication.instance()
        self.app.setFont(QFont("Helvetica Neue", 13))
        self.backend = backend
        self.native_style = NativeWindowsFixture()
        self.appearance = AppearanceFixture()
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda values: self.warnings.extend(str(value) for value in values))
        backend.locale.install_on(self.app, self.engine)
        for name, value in (("backend", backend), ("nativeStyle", self.native_style), ("appearance", self.appearance)):
            self.engine.rootContext().setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(backend.paths.qml)))
        if not self.engine.rootObjects():
            raise AssertionError("Production Main.qml did not load")
        self.window = self.engine.rootObjects()[0]
        self.window.setWidth(1210)
        self.window.setHeight(820)
        self.output = Path(output) if output else None
        if self.output:
            self.output.mkdir(parents=True, exist_ok=True)
        self.events = []
        self.settle()

    def dispose(self):
        self.app.removeTranslator(self.backend.locale._installed_translator)
        shiboken6.delete(self.engine)
        self.app.processEvents()


class FluorescenceImportUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="leap-fluorescence-import-ui-", dir="/private/tmp")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        initial = patch.object(Controller, "_initial_status", return_value=None)
        initial.start()
        self.addCleanup(initial.stop)
        self.backend = Controller(AppPaths(self.folder / "home"))
        self.backend._timer.stop()
        self.backend._refresh_modules()
        self.backend._module_states[modules.DEFAULT_MODULE_ID].update(installed=True, status="ready", message="")
        self.backend._component_info = self.backend._module_states[modules.DEFAULT_MODULE_ID]
        self.source = self.folder / "synthetic-source.tif"
        self.source.write_bytes(b"Synthetic source sentinel; never decoded by this UI test.")
        self.source_before = self.source.read_bytes()
        self.preview = self.backend.paths.cache / "modules" / modules.DEFAULT_MODULE_ID / "preview.png"
        self.preview.parent.mkdir(parents=True, exist_ok=True)
        image = QImage(120, 120, QImage.Format.Format_RGB32)
        image.fill(QColor("#283c72"))
        self.assertTrue(image.save(str(self.preview)))
        evidence = os.environ.get("LEAP_FLUORESCENCE_IMPORT_UI_EVIDENCE_DIR")
        self.ui = OffscreenImportHarness(self.backend, Path(evidence) / self.id().split(".")[-1] if evidence else None)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.backend._busy = False
        self.backend._maintenance_busy = False
        self.ui.dispose()
        shiboken6.delete(self.backend)

    def configure(self, *, channel=0, z=55, status="ready", busy=False, job=None, preview=True):
        self.backend._image_info = {
            "path": str(self.source), "name": "Synthetic source.tif", "series_count": 1, "selected_series": 0,
            "time_count": 1, "selected_time": 0, "channel_count": 3, "width": 120, "height": 120,
            "z_count": 111, "dtype": "uint16", "axes": "ZCYX", "physical_size_um": {"x": .5, "y": .5, "z": 1},
        }
        if preview:
            self.backend._image_info.update(thumbnail_url=self.preview.as_uri(), preview_channel_index=channel, preview_z_index=z)
        self.backend._session.preview_file = str(self.preview) if preview else ""
        self.backend._series_index = self.backend._time_index = 0
        self.backend._channel_roles = ["DAPI", "eGFP", "KCNN2"]
        self.backend._status = status
        self.backend._busy = busy
        self.backend._job = job
        self.backend._stage = self.backend._message = ""
        self.refresh()

    def refresh(self):
        self.backend.changed.emit()
        self.ui.settle()

    def expression(self, item, code):
        expression = QQmlExpression(QQmlEngine.contextForObject(item), item, code)
        result = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return result[0]

    def test_empty_controls_and_change_image_dispatch(self):
        self.assertFalse(self.ui.find("fluorescenceRemoveImage").isVisible())
        self.assertFalse(self.ui.find("fluorescenceChangeImage").isVisible())
        self.assertTrue(self.ui.find("fluorescenceChooseImage").isVisible())
        self.configure()
        before = copy.deepcopy(self.backend.imageInfo)
        with patch("leap_desktop.controller.QFileDialog.getOpenFileName", return_value=("", "")) as choose:
            self.ui.click("fluorescenceChangeImage")
        choose.assert_called_once()
        self.assertEqual(self.backend.imageInfo, before)
        self.assertFalse(self.ui.warnings)

    def test_remove_resets_only_active_preparation_and_owned_preview(self):
        self.configure()
        other = self.backend._session_for("cell-counting")
        other.image_info = {"path": str(self.folder / "other-source.tif")}
        other.channel_roles = ["DAPI", "eGFP"]
        other.status = "ready"
        other_before = copy.deepcopy((other.image_info, other.channel_roles, other.status))
        self.backend._age_profile = "mature"
        self.backend._pending_measurement_marker = "KCNN2"
        self.ui.click("fluorescenceRemoveImage")
        self.assertEqual(self.backend.imageInfo, {})
        self.assertEqual(self.backend.channelRoles, [])
        self.assertEqual((self.backend.status, self.backend.ageProfile), ("idle", "auto"))
        self.assertIsNone(self.backend._series_index)
        self.assertIsNone(self.backend._time_index)
        self.assertEqual(self.backend._pending_measurement_marker, "")
        self.assertEqual((other.image_info, other.channel_roles, other.status), other_before)
        self.assertFalse(self.preview.exists())
        self.assertEqual(self.source.read_bytes(), self.source_before)
        self.assertFalse(self.ui.find("fluorescenceRemoveImage").isVisible())
        self.assertTrue(self.ui.find("fluorescenceChooseImage").isVisible())
        self.assertFalse(self.ui.warnings)

    def test_successful_completion_returns_to_empty_import_controls(self):
        run = self.backend.paths.runs / "synthetic-completion"
        run.mkdir()
        job = {"id": run.name, "run_id": run.name, "module_id": modules.DEFAULT_MODULE_ID,
               "name": "Synthetic source.tif", "source": str(self.source), "status": "running"}
        self.configure(status="running", busy=True, job=job)
        self.backend._run_dir = run
        self.backend._session.run_details = RunDetails(job, live=True)
        self.backend._worker_context = WorkerContext(modules.DEFAULT_MODULE_ID, run.name)
        self.backend._process_kind = "analysis"
        write_json(run / "job.json", job)
        write_json(run / "outcome.json", {"status": "completed", "run_id": run.name})
        with patch.object(self.backend, "_try_task_cleanup"), \
                patch.object(self.backend, "_resume_storage_refresh"):
            self.backend._process_finished(0, QProcess.ExitStatus.NormalExit)
            self.refresh()
        self.assertEqual(self.backend.status, "idle")
        self.assertTrue(self.ui.find("fluorescenceChooseImage").isVisible())
        self.assertFalse(self.ui.find("fluorescenceRemoveImage").isVisible())
        self.assertFalse(self.ui.find("fluorescenceChangeImage").isVisible())
        self.assertEqual(self.source.read_bytes(), self.source_before)
        self.assertFalse(self.preview.exists())
        saved = json.loads((run / "job.json").read_text())
        self.assertEqual(saved["status"], "completed")
        self.assertIn("run_details", saved)
        self.assertFalse(self.ui.warnings)

    def test_controls_respect_busy_review_maintenance_and_retained_terminal_jobs(self):
        for status in ("inspecting", "importing", "running", "cancelling"):
            with self.subTest(status=status):
                self.configure(status=status, busy=True)
                self.assertFalse(self.ui.find("fluorescenceRemoveImage").isEnabled())
                self.assertFalse(self.ui.find("fluorescenceChangeImage").isEnabled())
        self.configure(status="waiting_review")
        self.assertFalse(self.ui.find("fluorescenceRemoveImage").isEnabled())
        self.assertFalse(self.ui.find("fluorescenceChangeImage").isEnabled())
        # Completed inputs remain guarded until process/summary finalization releases them.
        for status in ("completed", "failed", "cancelled"):
            with self.subTest(job_status=status):
                self.configure(status=status, job={"id": "retained-job", "module_id": modules.DEFAULT_MODULE_ID})
                self.assertFalse(self.ui.find("fluorescenceRemoveImage").isEnabled())
                self.assertTrue(self.ui.find("fluorescenceChangeImage").isEnabled())
        for status in ("ready", "failed", "cancelled"):
            self.configure(status=status)
            self.assertTrue(self.ui.find("fluorescenceRemoveImage").isEnabled())
        self.backend._maintenance_busy = True
        self.refresh()
        self.assertFalse(self.ui.find("fluorescenceRemoveImage").isEnabled())
        self.assertFalse(self.ui.find("fluorescenceChangeImage").isEnabled())
        self.backend._maintenance_busy = False
        self.configure()
        self.backend._busy = True
        self.backend._worker_context = WorkerContext("cell-counting", "other-job")
        self.refresh()
        self.assertTrue(self.ui.find("fluorescenceRemoveImage").isEnabled())
        self.assertFalse(self.ui.find("fluorescenceChangeImage").isEnabled())
        self.assertEqual(self.source.read_bytes(), self.source_before)
        self.assertFalse(self.ui.warnings)

    def test_preview_uses_dynamic_indices_and_preserves_default_shared_label(self):
        self.configure()
        label = self.ui.find("fluorescenceSourcePreviewLabel")
        preview = self.ui.find("sourcePreviewImage")
        self.assertEqual(label.property("text"), "Current Display Preview: Channel 1 • Z plane 56")
        self.assertEqual(self.expression(preview, "Accessible.name"), label.property("text"))
        self.assertEqual(self.expression(self.ui.window, "sourcePreviewLabel()"), "Channel 1 · Z plane 56 · Display preview")
        self.backend._image_info.update(preview_channel_index=2, preview_z_index=6)
        self.refresh()
        self.assertEqual(label.property("text"), "Current Display Preview: Channel 3 • Z plane 7")
        for language, expected in (("es", "Vista previa actual: Canal 3 • Plano Z 7"),
                                   ("zh", "当前显示预览：通道3 • Z层7")):
            self.backend.setLanguage(language)
            self.ui.settle()
            self.assertEqual(label.property("text"), expected)
            self.assertEqual(self.expression(preview, "Accessible.name"), expected)
        self.backend.setLanguage("en")
        self.backend._image_info.pop("preview_channel_index")
        self.backend._image_info.pop("preview_z_index")
        self.refresh()
        self.assertEqual(label.property("text"), "Current Display Preview: Channel not labeled • Z plane not labeled")
        self.configure(preview=False)
        self.assertFalse(label.isVisible())
        self.assertFalse(self.ui.warnings)

    def test_keyboard_language_switch_refreshes_labels_and_preserves_input(self):
        self.configure()
        before = copy.deepcopy(self.backend.imageInfo)
        roles = list(self.backend.channelRoles)
        for key, language, index, expected in (
                (Qt.Key_Home, "en", 0, "Current Display Preview: Channel 1 • Z plane 56"),
                (Qt.Key_Down, "es", 1, "Vista previa actual: Canal 1 • Plano Z 56"),
                (Qt.Key_End, "zh", 2, "当前显示预览：通道1 • Z层56"),
                (Qt.Key_Home, "en", 0, "Current Display Preview: Channel 1 • Z plane 56")):
            with self.subTest(language=language):
                self.backend.setPage("settings")
                self.ui.settle()
                choice = self.ui.find("languageChoice")
                choice.forceActiveFocus(Qt.FocusReason.TabFocusReason)
                QTest.keyClick(self.ui.window, key)
                self.ui.settle()
                self.assertEqual(self.backend.language, language)
                self.assertEqual(choice.property("currentIndex"), index)
                self.assertEqual(json.loads(self.backend.locale.settings_path.read_text())["language"], language)
                self.backend.setPage("analysis")
                self.ui.settle()
                self.assertEqual(self.ui.find("fluorescenceSourcePreviewLabel").property("text"), expected)
                self.assertEqual(self.backend.imageInfo, before)
                self.assertEqual(self.backend.channelRoles, roles)
        self.assertFalse(self.ui.warnings)

    def test_header_alignment_and_preview_wrapping_in_three_languages_and_sizes(self):
        self.configure()
        for language, remove_text, change_text in (("en", "Remove", "Change image"),
                                                   ("es", "Quitar", "Cambiar imagen"),
                                                   ("zh", "移除", "更换图像")):
            self.backend.setLanguage(language)
            for width, height in ((1210, 820), (900, 620)):
                with self.subTest(language=language, size=(width, height)):
                    self.ui.window.setWidth(width)
                    self.ui.window.setHeight(height)
                    self.ui.settle()
                    header = self.ui.find("fluorescenceImageHeader")
                    title = self.ui.find("fluorescenceImageTitle")
                    remove = self.ui.find("fluorescenceRemoveImage")
                    change = self.ui.find("fluorescenceChangeImage")
                    self.assertIs(remove.parentItem(), header)
                    self.assertIs(change.parentItem(), header)
                    self.assertEqual(remove.property("text"), remove_text)
                    self.assertEqual(change.property("text"), change_text)
                    self.assertGreaterEqual(title.width() + 1, title.property("contentWidth"))
                    rects = [item.mapRectToScene(item.boundingRect()) for item in (title, remove, change)]
                    header_rect = header.mapRectToScene(header.boundingRect())
                    self.assertLessEqual(rects[0].right(), rects[1].left())
                    self.assertLessEqual(rects[1].right(), rects[2].left())
                    self.assertAlmostEqual(rects[1].center().y(), rects[2].center().y(), delta=1)
                    self.assertAlmostEqual(rects[2].right(), header_rect.right(), delta=1)
                    self.assertTrue(self.ui.in_view(remove))
                    self.assertTrue(self.ui.in_view(change))
                    label = self.ui.find("fluorescenceSourcePreviewLabel")
                    label_rect = label.mapRectToScene(label.boundingRect())
                    drop_rect = self.ui.find("sourceDropZone").mapRectToScene(self.ui.find("sourceDropZone").boundingRect())
                    self.assertLessEqual(label_rect.right(), drop_rect.right())
                    self.assertLessEqual(label_rect.bottom(), drop_rect.bottom())
                    self.assertGreaterEqual(label.height(), label.property("contentHeight"))
                    self.ui.capture(f"{language}-{width}")
        self.assertFalse(self.ui.warnings)


if __name__ == "__main__":
    unittest.main()
