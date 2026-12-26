"""Production ActivityBar timing with synthetic, offscreen Qt Quick fixtures.

No controller, scientific image, worker, native bridge or application data is
loaded. Accelerated clock tests preserve the production timeline coordinates.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")

from PySide6.QtCore import QObject, Property, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
import shiboken6

ROOT = Path(__file__).resolve().parents[1]


class FixtureAppearance(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.reduced = False
        self.color = QColor("#007aff")

    dark = Property(bool, lambda self: False, notify=changed)
    reducedMotion = Property(bool, lambda self: self.reduced, notify=changed)
    accent = Property(QColor, lambda self: self.color, notify=changed)


class ActivityBarTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.appearance = FixtureAppearance()
        self.engine = QQmlEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda values: self.warnings.extend(str(v) for v in values))
        self.engine.rootContext().setContextProperty("appearance", self.appearance)
        self.component = QQmlComponent(self.engine)
        imports = json.dumps((ROOT / "app/leap_desktop/qml/components").as_uri())
        source = """import QtQuick
import QtQuick.Window
import %s as UI
Window {
    width: 600; height: 80; visible: true
    Item {
        anchors.fill: parent
        UI.ActivityBar { objectName: "bar"; width: 242; height: 5; active: true }
    }
}
""" % imports
        self.component.setData(source.encode(), QUrl.fromLocalFile(str(ROOT / "tests/activity_timing_fixture.qml")))
        self.assertFalse(self.component.isError(), [error.toString() for error in self.component.errors()])
        self.window = self.component.create()
        self.assertIsNotNone(self.window, [error.toString() for error in self.component.errors()])
        self.bar = self.window.findChild(QQuickItem, "bar")
        self.clock = self.bar.findChild(QObject, "activityClock")
        self.assertIsNotNone(self.clock)
        QTest.qWait(25)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.window.close()
        shiboken6.delete(self.window)
        shiboken6.delete(self.component)
        shiboken6.delete(self.engine)
        shiboken6.delete(self.appearance)
        self.app.processEvents()

    def dots(self):
        return sorted((item for item in self.bar.childItems()
                       if item.objectName().startswith("activitySegment_")),
                      key=lambda item: int(item.objectName().split("_")[-1]))

    def seek(self, elapsed):
        self.clock.setProperty("paused", True)
        self.bar.setProperty("cycleTime", elapsed)
        self.app.processEvents()

    def assert_parked(self):
        dots = self.dots()
        self.assertEqual(len(dots), self.bar.property("segmentCount"))
        for dot in dots:
            self.assertAlmostEqual(dot.x(), dot.property("restX"), places=7)
        self.assertAlmostEqual(dots[0].x() + dots[0].width(), self.bar.width(), places=7)
        self.assertAlmostEqual(dots[-1].x(), 0, places=7)

    def test_original_dot_geometry_easing_hold_and_empty_reset(self):
        self.assertEqual(self.bar.property("segmentCount"), 21)
        self.assertEqual(self.bar.property("cycleDuration"), 2850)
        self.assertEqual(self.bar.property("cycleStaggerSpan"), 605)
        self.assertEqual(self.bar.property("staggerDuration"), 30.25)
        for dot in self.dots():
            self.assertEqual((dot.width(), dot.height(), dot.property("radius")), (5, 5, 2.5))
            self.assertEqual(dot.property("color"), self.appearance.color)
        for index in (0, 10, 20):
            dot = self.dots()[index]
            delay = index * 30.25
            self.seek(delay + 240)
            self.assertAlmostEqual(dot.x(), -5 + (dot.property("restX") + 5) * .875, places=7)
            self.seek(delay + 480 + 605 + 600 + 210)
            self.assertAlmostEqual(dot.x(), dot.property("restX") + (242 - dot.property("restX")) * .125, places=7)
        # The last arrival and first departure bound a full 600 ms common hold.
        for elapsed in (1085, 1085.001, 1385, 1684.999, 1685):
            self.seek(elapsed)
            self.assert_parked()
        self.seek(1084)
        self.assertLess(self.dots()[-1].x(), 0)
        self.seek(1686)
        self.assertGreater(self.dots()[0].x(), 237)
        # All dots remain off the left edge for the complete 140 ms reset.
        for elapsed in (2710, 2780, 2849.999, 2850, 0):
            self.seek(elapsed)
            self.assertTrue(all(dot.x() == -dot.width() for dot in self.dots()))
        self.assertFalse(self.warnings)

    def test_resize_preserves_phase_and_adopts_timing_at_next_cycle(self):
        self.seek(400)
        before = [dot.x() for dot in self.dots()]
        # Cross the old width/22 timing boundary with a 0.1 px layout change.
        self.bar.setWidth(241.9)
        self.app.processEvents()
        self.assertEqual(self.bar.property("cycleTime"), 400)
        self.assertTrue(self.clock.property("paused"))
        self.assertEqual(self.bar.property("requestedStaggerSpan"), 550)
        self.assertEqual(self.bar.property("cycleStaggerSpan"), 605)
        self.assertTrue(all(abs(dot.x() - previous) <= .1 for dot, previous in zip(self.dots(), before)))
        # Let the real clock finish; the next round takes the pending duration.
        self.clock.setProperty("duration", 37)
        self.clock.setProperty("paused", False)
        deadline = time.monotonic() + 4
        while self.bar.property("cycleStaggerSpan") != 550 and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertEqual(self.bar.property("cycleStaggerSpan"), 550)
        self.assertEqual(self.bar.property("cycleDuration"), 2740)
        self.assertTrue(self.clock.property("running"))
        self.assertFalse(self.warnings)

    def test_300_accelerated_cycles_keep_every_dot_on_the_shared_timeline(self):
        self.bar.setProperty("active", False)
        # Speed up only the single driver, retaining the 2850 ms timeline and
        # fractional 30.25 ms offsets that previously created unequal periods.
        self.clock.setProperty("duration", 83)
        finished = QSignalSpy(self.clock.finished)
        self.bar.setProperty("active", True)
        deadline = time.monotonic() + 40
        hold_samples = empty_samples = 0
        while finished.count() < 300 and time.monotonic() < deadline:
            QTest.qWait(3)
            elapsed = self.bar.property("cycleTime")
            dots = self.dots()
            for index, dot in enumerate(dots):
                start = index * 30.25
                if elapsed <= start or elapsed >= start + 2105:
                    self.assertEqual(dot.x(), -5, (finished.count(), elapsed, index))
                elif start + 480 <= elapsed <= start + 1685:
                    self.assertAlmostEqual(dot.x(), dot.property("restX"), places=7,
                                           msg=str((finished.count(), elapsed, index)))
            if 1085 <= elapsed <= 1685:
                self.assert_parked()
                hold_samples += 1
            if 2710 <= elapsed < 2850:
                self.assertTrue(all(dot.x() == -5 for dot in dots))
                empty_samples += 1
        self.assertGreaterEqual(finished.count(), 300)
        self.assertGreater(hold_samples, 20)
        self.assertGreater(empty_samples, 5)
        self.assertFalse(self.warnings)

    def test_resize_across_dot_count_boundary_waits_for_the_next_batch(self):
        self.bar.setProperty("active", False)
        self.bar.setWidth(251.95)
        self.clock.setProperty("duration", 83)
        self.bar.setProperty("active", True)
        self.seek(400)
        before = [dot.x() for dot in self.dots()]
        self.bar.setWidth(252.05)
        self.app.processEvents()
        self.assertEqual(self.bar.property("cycleTime"), 400)
        self.assertEqual(self.bar.property("requestedSegmentCount"), 22)
        self.assertEqual(self.bar.property("segmentCount"), 21)
        self.assertTrue(all(abs(dot.x() - previous) <= .1 for dot, previous in zip(self.dots(), before)))
        self.clock.setProperty("paused", False)
        deadline = time.monotonic() + 1
        while self.bar.property("segmentCount") != 22 and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertEqual(len(self.dots()), 22)
        self.assertTrue(self.clock.property("running"))
        self.assertFalse(self.warnings)

    def test_hidden_parent_and_reactivation_leave_no_running_clock(self):
        parent = self.bar.parentItem()
        for _ in range(3):
            QTest.qWait(45)
            self.assertGreater(self.bar.property("cycleTime"), 0)
            parent.setVisible(False)
            self.app.processEvents()
            self.assertFalse(self.bar.property("animating"))
            self.assertFalse(self.clock.property("running"))
            self.assertEqual(self.bar.property("cycleTime"), 0)
            QTest.qWait(40)
            self.assertEqual(self.bar.property("cycleTime"), 0)
            parent.setVisible(True)
            self.app.processEvents()
            self.assertTrue(self.bar.property("animating"))
            self.assertTrue(self.clock.property("running"))
            self.assertEqual(self.bar.property("cycleTime"), 0)
        self.bar.setProperty("active", False)
        QTest.qWait(45)
        self.assertFalse(self.clock.property("running"))
        self.assertEqual(self.bar.property("cycleTime"), 0)
        self.assertFalse(self.warnings)

    def test_cancel_reduced_motion_determinate_and_theme_contracts(self):
        for property_name in ("cancelled", "active"):
            self.bar.setProperty(property_name, property_name == "cancelled")
            self.app.processEvents()
            self.assertFalse(self.bar.property("animating"))
            self.assertFalse(self.bar.isVisible())
            self.assertFalse(self.clock.property("running"))
            self.assertTrue(all(dot.x() == -5 for dot in self.dots()))
            self.bar.setProperty(property_name, property_name == "active")
            self.assertTrue(self.bar.property("animating"))
        self.appearance.reduced = True
        self.appearance.changed.emit()
        self.assertFalse(self.bar.property("animating"))
        self.assertFalse(self.bar.isVisible())
        self.bar.setProperty("progress", .4)
        fill = self.bar.findChild(QObject, "activityDeterminateFill")
        self.assertTrue(fill.isVisible())
        self.assertAlmostEqual(fill.width(), 242 * .4)
        self.assertFalse(self.clock.property("running"))
        self.appearance.color = QColor("#e04080")
        self.appearance.changed.emit()
        self.assertEqual(fill.property("color"), self.appearance.color)
        self.assertTrue(all(dot.property("color") == self.appearance.color for dot in self.dots()))
        self.assertFalse(self.warnings)


if __name__ == "__main__":
    unittest.main()
