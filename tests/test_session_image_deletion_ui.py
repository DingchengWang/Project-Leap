"""Real Job Details -> persistent Main dialog input with disposable images."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from tools.refinement_ui_probe import QtUiHarness
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from test_session_image_deletion import SessionImageDeletionFixture
from leap_desktop import task_storage


class SessionImageDeletionUiTests(SessionImageDeletionFixture, unittest.TestCase):
    def scroll_to(self, name):
        item = self.ui.find(name)
        flick = self.ui.find("jobsScroll").property("contentItem")
        rectangle = item.mapRectToScene(item.boundingRect())
        viewport = flick.mapRectToScene(flick.boundingRect())
        y = flick.property("contentY") + rectangle.top() - viewport.top() - 12
        flick.setProperty("contentY", max(0, min(max(0, flick.property("contentHeight") - flick.height()), y)))
        self.ui.settle()

    def click_popup(self, name):
        self.ui.popup_items()
        popup = next(window for window in self.ui._popup_windows
                     if window.metaObject().className() == "QQuickPopupWindow" and window.isVisible())
        item = self.ui.find(name)
        self.assertTrue(item.isVisible())
        self.assertTrue(item.isEnabled())
        position = item.mapToScene(item.boundingRect().center())
        QTest.mouseClick(popup, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(round(position.x()), round(position.y())))
        self.ui.settle()

    def test_real_button_dialog_cancel_and_confirm_in_all_languages(self):
        run, analysis, saved = self.completed_fixture()
        release_patch = patch("leap_desktop.task_storage.release_counting_review_storage",
                              wraps=task_storage.release_counting_review_storage)
        release = release_patch.start()
        self.addCleanup(release_patch.stop)
        evidence = os.environ.get("LEAP_SESSION_DELETION_UI_EVIDENCE_DIR")
        self.ui = QtUiHarness(self.controller, output=Path(evidence) if evidence else None)
        self.addCleanup(self.ui.dispose)
        dialog = self.ui.find("releaseReviewImagesDialog")
        for language, width, height in (("en", 1210, 820), ("es", 900, 620), ("zh", 900, 620)):
            self.controller.setLanguage(language)
            self.ui.window.setWidth(width)
            self.ui.window.setHeight(height)
            self.ui.settle()
            self.wait_until(lambda: not self.controller.maintenanceBusy)
            self.scroll_to("releaseCountingReviewImages")
            button = self.ui.find("releaseCountingReviewImages")
            self.assertTrue(button.isEnabled() and self.ui.in_view(button),
                f"release button: visible={button.isVisible()}, enabled={button.isEnabled()}, "
                f"rect={button.mapRectToScene(button.boundingRect())}, page={self.controller.page}, "
                f"maintenance={self.controller.maintenanceBusy}, counting={self.controller.counting.busy}")
            self.ui.click("releaseCountingReviewImages")
            self.ui.wait_until(lambda: dialog.property("opened"), timeout_ms=5000)
            self.assertIsNone(dialog.findChild(QObject, "skipDeleteConfirmation"))
            self.assertEqual(self.controller.countingReviewStoragePlan["job_id"], run.name)
            self.assertTrue(self.ui.find("reviewStorageEstimate").property("text"))
            if language == "es":
                self.assertEqual(button.property("text"), "Eliminar imágenes de la sesión")
                self.assertEqual(dialog.property("title"), "¿Eliminar imágenes de la sesión?")
                self.assertIn("TIFF", " ".join(str(item.property("text")) for item in self.ui.popup_items()))
            self.ui.capture("release-dialog-" + language)
            self.ui.capture_popups("release-dialog-" + language)
            cancel_clicked = QSignalSpy(self.ui.find("cancelReleaseReviewImages").clicked)
            confirm_clicked = QSignalSpy(self.ui.find("confirmReleaseReviewImages").clicked)
            accepted, rejected = QSignalSpy(dialog.accepted), QSignalSpy(dialog.rejected)
            self.click_popup("cancelReleaseReviewImages")
            self.ui.wait_until(lambda: not dialog.property("visible"))
            self.assertEqual((cancel_clicked.count(), confirm_clicked.count(), accepted.count(), rejected.count()),
                             (1, 0, 0, 1))
            self.assertFalse((analysis.parent / "review-storage.json").exists())
            release.assert_not_called()
            self.assertTrue((analysis.parent / "composite.png").exists())
            self.assertEqual(self.controller.countingReviewStoragePlan, {})
        self.scroll_to("releaseCountingReviewImages")
        self.ui.click("releaseCountingReviewImages")
        self.ui.wait_until(lambda: dialog.property("opened"), timeout_ms=5000)
        self.ui.popup_items()
        popup = next(window for window in self.ui._popup_windows
                     if window.metaObject().className() == "QQuickPopupWindow" and window.isVisible())
        QTest.keyClick(popup, Qt.Key.Key_Escape)
        self.ui.wait_until(lambda: not dialog.property("visible"))
        release.assert_not_called()
        self.assertEqual(self.controller.countingReviewStoragePlan, {})
        self.assertFalse((analysis.parent / "review-storage.json").exists())
        self.scroll_to("releaseCountingReviewImages")
        self.ui.click("releaseCountingReviewImages")
        self.ui.wait_until(lambda: dialog.property("opened"), timeout_ms=5000)
        self.click_popup("confirmReleaseReviewImages")
        self.wait_until(lambda: not self.controller.maintenanceBusy)
        self.assertEqual(release.call_count, 1)
        self.ui.settle()
        self.assertEqual(self.controller.resultInfo["reviewStorageState"], "released")
        self.assertFalse(self.ui.find("reopenCountingJob").isVisible())
        self.assertFalse(self.ui.find("releaseCountingReviewImages").isVisible())
        self.assertTrue(self.ui.find("countingReviewStorageMessage").isVisible())
        self.assertTrue((Path(saved["results_dir"]) / "Cell_Count_Overlay.png").is_file())
        self.assertEqual(self.source_fingerprint(), self.source_before)
        self.ui.capture("released-result-retained")
        self.assertFalse(self.ui.warnings, self.ui.warnings)


if __name__ == "__main__":
    unittest.main()
