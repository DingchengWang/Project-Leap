"""Synthetic completion, history selection and workbench lifetime regressions."""
from __future__ import annotations

import copy
import json
import unittest
from unittest.mock import patch

from test_counting_controller import CountingControllerFixture
from PySide6.QtCore import QProcess
from leap_desktop import paths
from leap_desktop.controller import WorkerContext, WorkbenchSession
from leap_desktop.run_details import RunDetails


class FluorescenceCompletionFixture(CountingControllerFixture):
    def setUp(self):
        super().setUp()
        state = copy.deepcopy(self.controller._module_states["cell-counting"])
        state["id"] = "project-leap-2d"
        self.controller._module_states["project-leap-2d"] = state
        self.controller.selectModule("project-leap-2d")

    def fluorescence_run(self, identifier="fluorescence", *, live=True, status="completed"):
        run = self.paths.runs / identifier
        run.mkdir()
        results = run / "workspace/Result"
        results.mkdir(parents=True)
        report = results / "report.txt"
        report.write_text("Saved synthetic result; no scientific engine was run.\n")
        preview = self.paths.cache / "modules/project-leap-2d" / (identifier + ".png")
        preview.parent.mkdir(parents=True, exist_ok=True)
        preview.write_bytes(b"Disposable synthetic preview; never decoded.")
        job = {"id": identifier, "run_id": identifier, "module_id": "project-leap-2d",
               "name": self.source.name, "source": str(self.source), "status": "running",
               "created_at": "2026-12-26T00:00:00Z", "results_dir": ""}
        session = self.controller._session_for("project-leap-2d")
        session.job, session.run_dir = job, run
        session.status = "running"
        session.image_info = {"path": str(self.source), "name": self.source.name,
                              "thumbnail_url": preview.as_uri()}
        session.preview_file = str(preview)
        session.channel_roles = ["DAPI", "eGFP", "KCNN2"]
        session.series_index = session.time_index = 0
        session.run_details = RunDetails(job, live=live)
        self.controller._busy = True
        self.controller._process_kind = "analysis"
        self.controller._worker_context = WorkerContext("project-leap-2d", identifier)
        paths.write_json(run / "job.json", job)
        paths.write_json(run / "outcome.json", {"status": status, "run_id": identifier,
                         "results_dir": str(results), "artifacts": {"report": str(report)}})
        return run, session, preview

    def history_job(self, identifier="earlier", *, module_id="project-leap-2d"):
        run = self.paths.runs / identifier
        run.mkdir()
        result = run / "results"
        result.mkdir()
        (result / "report.txt").write_text("Earlier saved report.\n")
        job = {"id": identifier, "module_id": module_id, "status": "completed",
               "name": "Earlier saved image", "source": str(self.source),
               "results_dir": str(result), "created_at": "2026-12-25T00:00:00Z"}
        paths.write_json(run / "job.json", job)
        self.controller._load_jobs()
        self.controller.selectJob(identifier)
        return job


class WorkbenchCompletionTests(FluorescenceCompletionFixture, unittest.TestCase):
    def test_fiji_launch_does_not_offer_review_until_ready(self):
        run, session, _ = self.fluorescence_run()
        events = run / "events.jsonl"
        process = {"type": "process", "pid": 99999999, "pgid": 99999999,
                   "process_type": "fiji", "process_status": "started"}
        def send(event):
            with events.open("a") as f:
                f.write(json.dumps({**event, "run_id": run.name}) + "\n")
            self.assertTrue(self.controller._read_events())
        send(process)
        self.assertEqual(session.stage, "启动 Fiji")
        self.assertFalse(self.controller.fijiAvailable)
        self.assertFalse(self.controller.runningTask["fijiAvailable"])
        session.fiji_started_at -= 61
        self.controller._poll()
        self.assertIn("程序坞", session.message)
        self.assertIsNone(session.fiji_started_at)
        self.assertEqual(session.status, "running")
        send({"type": "review_ready", "stage": "awaiting_review", "pid": 99999999})
        self.assertTrue(self.controller.fijiAvailable)
        self.assertTrue(self.controller.runningTask["fijiAvailable"])
        send(dict(process, process_status="exited"))
        self.assertFalse(self.controller.fijiAvailable)

    def test_changed_fiji_prevents_engine_start_and_keeps_counting_ready(self):
        run, session, _ = self.fluorescence_run()
        self.controller._process_kind = "import"
        session.status = "importing"
        paths.write_json(run / "import-result.json", {"status": "failed", "error_code": "fiji_integrity"})
        with patch.object(self.controller, "_start_engine") as start:
            self.controller._process_finished(1, QProcess.ExitStatus.NormalExit)
        start.assert_not_called()
        self.assertFalse(self.controller.busy)
        self.assertEqual(self.controller.componentInfo["status"], "damaged")
        self.assertEqual(self.controller.componentInfo["dependency_error"], "fiji")
        self.assertEqual(self.controller._module_states["cell-counting"]["status"], "ready")
        self.assertFalse(self.controller._module_faults)

    def test_success_waits_for_final_console_summary_then_resets_and_retains_results(self):
        run, old_session, preview = self.fluorescence_run()
        (run / "console.log").write_text("ordinary log\n" * 20000 + "Complete pipeline elapsed: 77.125 s\n")
        result_before = (run / "workspace/Result/report.txt").read_bytes()
        self.controller.setPage("jobs")
        self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(self.controller.status, "completed")
        self.assertFalse(old_session.details_finalized)
        self.assertTrue(preview.exists())
        self.wait_until(lambda: self.controller.status == "idle")
        saved = json.loads((run / "job.json").read_text())
        self.assertEqual(saved["status"], "completed")
        self.assertEqual(saved["run_details"]["elapsedSeconds"], 77.125)
        self.assertEqual(old_session.console_offset, (run / "console.log").stat().st_size)
        self.assertTrue(old_session.details_finalized)
        self.assertEqual((self.controller.imageInfo, self.controller.channelRoles), ({}, []))
        self.assertIsNone(self.controller._job)
        self.assertIsNone(self.controller._run_dir)
        self.assertIsNone(self.controller._active_session.run_details)
        self.assertFalse(preview.exists())
        self.assertEqual(self.controller.page, "jobs")
        self.assertEqual((run / "workspace/Result/report.txt").read_bytes(), result_before)
        self.assertEqual(self.source_fingerprint(), self.source_before)
        self.controller.selectJob(run.name)
        self.assertEqual(self.controller.selectedJobId, run.name)
        self.assertEqual(self.controller.resultInfo["results_dir"], str(run / "workspace/Result"))
        with patch("leap_desktop.controller.QDesktopServices.openUrl") as opened:
            self.controller.openResultsForJob(run.name)
        opened.assert_called_once()

    def test_success_preserves_other_selected_history_and_explicit_selection_still_works(self):
        run, _, _ = self.fluorescence_run()
        old = self.history_job()
        selected = copy.deepcopy(self.controller.resultInfo)
        self.controller.setPage("jobs")
        self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual((self.controller.selectedJobId, self.controller.resultInfo), (old["id"], selected))
        self.wait_until(lambda: self.controller.status == "idle")
        self.assertEqual((self.controller.selectedJobId, self.controller.resultInfo), (old["id"], selected))
        self.assertEqual(self.controller.page, "jobs")
        self.controller.selectJob(run.name)
        self.assertEqual(self.controller.selectedJobId, run.name)

    def test_other_terminal_outcomes_keep_inputs_and_preserve_other_history(self):
        for status in ("failed", "cancelled", "rejected"):
            with self.subTest(status=status):
                run, session, preview = self.fluorescence_run(status, status=status)
                old = self.history_job("earlier-" + status)
                selected = copy.deepcopy(self.controller.resultInfo)
                self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
                self.wait_until(lambda: session.details_finalized)
                self.assertIs(self.controller._active_session, session)
                self.assertEqual(self.controller.status, status)
                self.assertEqual((self.controller.selectedJobId, self.controller.resultInfo), (old["id"], selected))
                self.assertTrue(preview.exists())
                self.assertEqual(json.loads((run / "job.json").read_text())["status"], status)

    def test_summary_write_failure_keeps_completed_session_until_summary_is_saved(self):
        run, session, preview = self.fluorescence_run()
        with patch("leap_desktop.controller.QTimer.singleShot"):
            self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        with patch("leap_desktop.controller.write_json", side_effect=OSError("Synthetic summary save failure")):
            self.controller._finish_detail_observation("project-leap-2d", run.name)
        self.assertIs(self.controller._active_session, session)
        self.assertEqual(session.status, "completed")
        self.assertFalse(session.details_finalized)
        self.assertTrue(preview.exists())
        self.assertEqual(json.loads((run / "job.json").read_text())["status"], "completed")
        self.controller._finish_detail_observation("project-leap-2d", run.name)
        self.assertEqual(self.controller.status, "idle")
        self.assertIn("run_details", json.loads((run / "job.json").read_text()))

    def test_recovered_nonlive_details_also_persist_and_release_completed_workbench(self):
        run, session, _ = self.fluorescence_run(live=False)
        (run / "console.log").write_text("Complete pipeline elapsed: 12.5 s\n")
        self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.wait_until(lambda: self.controller.status == "idle")
        self.assertTrue(session.details_finalized)
        self.assertEqual(json.loads((run / "job.json").read_text())["run_details"]["elapsedSeconds"], 12.5)

    def test_completed_cleanup_waits_for_owned_process_exit_without_stealing_history(self):
        run, session, preview = self.fluorescence_run()
        old = self.history_job()
        owned = {"pid": 424242, "pgid": 424242}
        with patch.object(self.controller, "_alive_owned_processes", return_value=[owned]), \
                patch.object(self.controller, "_signal_owned"):
            self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(session.status, "cancelling")
        self.assertIs(self.controller._active_session, session)
        self.assertTrue(preview.exists())
        self.assertEqual(self.controller.selectedJobId, old["id"])
        with patch.object(self.controller, "_alive_owned_processes", return_value=[]):
            self.controller._poll()
        self.wait_until(lambda: self.controller.status == "idle")
        self.assertEqual(self.controller.selectedJobId, old["id"])
        self.assertEqual(json.loads((run / "job.json").read_text())["status"], "completed")

    def test_cancellation_without_outcome_does_not_select_over_another_history(self):
        run, session, _ = self.fluorescence_run()
        old = self.history_job()
        (run / "outcome.json").unlink()
        session.status = "cancelling"
        self.controller._process_finished(1, QProcess.ExitStatus.NormalExit)
        self.assertEqual(self.controller.status, "cancelled")
        self.assertEqual(self.controller.selectedJobId, old["id"])

    def test_delayed_completion_does_not_change_other_module_worker_or_preparation(self):
        run, session, _ = self.fluorescence_run()
        old = self.history_job()
        with patch("leap_desktop.controller.QTimer.singleShot"):
            self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.controller.selectModule("cell-counting")
        other = self.controller._active_session
        other.job = {"id": "counting-run", "module_id": "cell-counting"}
        other.image_info = {"path": str(self.source), "support_marker": "Biocytin"}
        other.status = "running"
        self.controller._busy = True
        self.controller._process_kind = "analysis"
        context = WorkerContext("cell-counting", "counting-run")
        self.controller._worker_context = context
        self.controller._finish_detail_observation("project-leap-2d", run.name)
        self.assertEqual(self.controller.activeModuleId, "cell-counting")
        self.assertIs(self.controller._active_session, other)
        self.assertEqual(self.controller.status, "running")
        self.assertEqual(self.controller.imageInfo["support_marker"], "Biocytin")
        self.assertIs(self.controller._worker_context, context)
        replacement = self.controller._session_for("project-leap-2d")
        self.assertIsNot(replacement, session)
        self.assertEqual((replacement.status, replacement.selected_job_id), ("idle", old["id"]))

    def test_stale_run_or_session_callback_cannot_clear_new_preparation(self):
        run, session, preview = self.fluorescence_run()
        with patch("leap_desktop.controller.QTimer.singleShot"):
            self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        replacement = WorkbenchSession("project-leap-2d", status="ready",
                                       image_info={"path": "new-source.tif"})
        self.controller._sessions["project-leap-2d"] = replacement
        session.details_finalized = True
        self.controller._finish_detail_observation("project-leap-2d", run.name)
        self.controller._reset_completed_fluorescence("project-leap-2d", run.name, session)
        self.assertIs(self.controller._active_session, replacement)
        self.assertEqual(self.controller.imageInfo, {"path": "new-source.tif"})
        self.assertTrue(preview.exists())

    def test_wrong_module_or_run_details_are_rejected_before_summary_write(self):
        run, session, _ = self.fluorescence_run()
        with patch("leap_desktop.controller.QTimer.singleShot"):
            self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        before = (run / "job.json").read_bytes()
        original = session.run_details
        for job in ({"id": "another-run", "module_id": "project-leap-2d"},
                    {"id": run.name, "module_id": "cell-counting"}):
            with self.subTest(job=job):
                session.run_details = RunDetails(job, live=True)
                self.controller._finish_detail_observation("project-leap-2d", run.name)
                self.assertEqual((run / "job.json").read_bytes(), before)
                self.assertIs(self.controller._active_session, session)
        session.run_details = original
        session.job["module_id"] = "cell-counting"
        self.controller._finish_detail_observation("project-leap-2d", run.name)
        self.assertEqual((run / "job.json").read_bytes(), before)
        self.assertFalse(session.details_finalized)

    def test_already_finalized_callback_releases_only_matching_completed_fluorescence(self):
        run, session, _ = self.fluorescence_run()
        with patch("leap_desktop.controller.QTimer.singleShot"):
            self.controller._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.controller._persist_detail_summary(session)
        self.assertTrue(session.details_finalized)
        self.controller._finish_detail_observation("cell-counting", run.name)
        self.assertIs(self.controller._active_session, session)
        self.controller._finish_detail_observation("project-leap-2d", run.name)
        self.assertEqual(self.controller.status, "idle")


if __name__ == "__main__":
    unittest.main()
