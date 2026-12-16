"""Display language changes preserve canonical controller state and user values."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_counting_controller import CountingControllerFixture


class ControllerLocalizationStateTests(CountingControllerFixture, unittest.TestCase):
    def test_calibration_error_retranslates_without_caching_display_text(self):
        controller = self.controller
        session = controller._session_for("cell-counting")
        session.image_info = {"path": str(self.source), "z_count": 2, "physical_size_um": {"X": .2}}
        session.series_index = session.time_index = 0
        controller._start_counting()
        raw = "缺少有效的微米标定：Y, Z"
        self.assertEqual(session.message, raw)
        displays = []
        for language in ("en", "es", "zh"):
            controller.setLanguage(language)
            displays.append(controller.message)
            self.assertEqual(controller.countInputError, controller.locale.translate(raw))
            self.assertEqual(controller.message, controller.countInputError)
            self.assertEqual(session.message, raw)
        self.assertEqual(len(set(displays)), 3)

    def test_editor_error_copies_raw_message_and_changes_language_later(self):
        controller = self.controller
        raw = "无法保存计数草稿：/tmp/设置/样本.json"
        controller.counting._message = raw
        with patch.object(controller.counting, "close", return_value=False):
            controller.requestQuit()
        self.assertEqual(controller._active_session.message, raw)
        previous = controller.message
        controller.setLanguage("es")
        self.assertEqual(controller.message, controller.locale.translate(raw))
        self.assertNotEqual(previous, controller.message)
        self.assertIn("/tmp/设置/样本.json", controller.message)
        self.assertEqual(controller.counting.raw_message, raw)

    def test_history_translates_owned_status_only_and_never_mutates_saved_values(self):
        rows = [{"label": label, "value": value} for label, value in (
            ("样本", "设置"), ("辅助标记物", "已完成"), ("模型", "准备分析"),
            ("参数 · custom", "等待审核"), ("任务状态", "分析完成"),
            ("计时解释", "细胞核与胞体路线并行执行，各路线耗时不能相加。"))]
        details = {"stage": "分析完成", "rows": copy.deepcopy(rows),
                   "summarySections": [{"title": "输入与标定", "rows": copy.deepcopy(rows)}]}
        saved = copy.deepcopy(details)
        for language in ("en", "es", "zh"):
            self.controller.setLanguage(language)
            localized = self.controller._localized_details(details)
            for group in (localized["rows"], localized["summarySections"][0]["rows"]):
                for index in range(4):
                    self.assertEqual(group[index]["value"], rows[index]["value"])
                for index in (4, 5):
                    self.assertEqual(group[index]["value"], self.controller.locale.translate(rows[index]["value"]))
            self.assertEqual(details, saved)

    def test_progress_and_maintenance_status_retranslate_from_original_keys(self):
        controller = self.controller
        controller._active_session.stage = "计算与比较候选"
        raw = "计算与比较候选：已完成 3/9"
        controller._active_session.message = raw
        controller._maintenance_operation = "updates_stage"
        controller._maintenance_progressed(.5, "正在检查更新…")
        for language in ("en", "es", "zh"):
            controller.setLanguage(language)
            self.assertEqual(controller.message, controller.locale.translate(raw))
            self.assertEqual(controller.maintenanceMessage, controller.locale.translate("正在检查更新…"))
            self.assertEqual(controller.updateStatusMessage, controller.locale.translate("正在检查更新…"))
            self.assertEqual(controller._active_session.message, raw)
            self.assertEqual(controller._maintenance_message, "正在检查更新…")


if __name__ == "__main__":
    unittest.main()
