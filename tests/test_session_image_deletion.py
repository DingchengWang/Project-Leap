"""Explicit review-image retirement with synthetic results and offscreen Qt."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_counting_controller import CountingControllerFixture
from leap_desktop import paths
from leap_desktop.run_details import RunDetails


class SessionImageDeletionFixture(CountingControllerFixture):
    def completed_fixture(self):
        run, analysis = self.review_fixture()
        saved = self.confirm_and_wait()
        self.controller.setPage("jobs")
        self.controller.selectJob(run.name)
        return run, analysis, saved

    def request_release(self, identifier):
        self.controller.requestCountingReviewStorageRelease(identifier)
        self.wait_until(lambda: not self.controller.maintenanceBusy)
        self.assertEqual(self.controller.countingReviewStoragePlan.get("job_id"), identifier,
                         self.controller.maintenanceMessage)

    def release(self, identifier):
        self.request_release(identifier)
        self.controller.confirmCountingReviewStorageRelease(identifier)
        self.wait_until(lambda: not self.controller.maintenanceBusy)


class SessionImageDeletionTests(SessionImageDeletionFixture, unittest.TestCase):
    def test_confirmation_is_always_explicit_and_retains_results_after_restart(self):
        run, analysis, saved = self.completed_fixture()
        controller = self.controller
        protected = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()
                     and (p.suffix in (".json", ".csv") or "results" in p.parts)}
        channels = list((analysis.parent / "channels").glob("*.png"))
        confirmations = []
        controller.countingReviewStorageConfirmationRequested.connect(confirmations.append)
        controller.locale.set_preference("delete_confirmation_until",
            (datetime.now(timezone.utc) + timedelta(days=20)).isoformat())
        self.request_release(run.name)
        self.assertEqual(confirmations, [run.name])
        self.assertTrue(all(p.exists() for p in channels))
        controller.cancelCountingReviewStorageRelease(run.name)
        self.assertEqual(controller.countingReviewStoragePlan, {})
        self.assertFalse((analysis.parent / "review-storage.json").exists())
        # A selection owned by the other module must refresh as well.
        with controller._in_session("project-leap-2d"):
            controller._show_job(saved)
        self.release(run.name)
        self.assertEqual(confirmations, [run.name, run.name])
        self.assertFalse(any(p.exists() for p in channels))
        self.assertFalse((analysis.parent / "composite.png").exists())
        for path, content in protected.items():
            self.assertEqual(path.read_bytes(), content, str(path))
        self.assertEqual(self.source_fingerprint(), self.source_before)
        for session in controller._sessions.values():
            if session.selected_job_id == run.name:
                self.assertFalse(session.result_info["canResumeCounting"])
                self.assertFalse(session.result_info["canReleaseReviewStorage"])
                self.assertEqual(session.result_info["count"], saved["count"])
        self.assertEqual(controller.resultInfo["status"], "completed")
        self.assertEqual({item["name"] for item in controller.resultInfo["artifacts"]},
                         {"Cell_Count_Overlay.png", "Cell_Counts.csv", "Cell_Count_Session.json"})
        restarted = self.make_controller(installed=False)
        with patch.object(restarted.counting, "open_analysis") as open_editor, \
                patch.object(restarted, "_process_finished") as recover:
            restarted.openCountingJob(run.name)
            restarted._recover_live_job()
        open_editor.assert_not_called()
        recover.assert_not_called()
        restarted.selectJob(run.name)
        self.assertEqual(restarted.resultInfo["reviewStorageState"], "released")
        self.assertFalse(restarted.resultInfo["canResumeCounting"])
        with patch("leap_desktop.controller.QDesktopServices.openUrl") as opened:
            restarted.openResultsForJob(run.name)
            restarted.openArtifactForJob(run.name, str(Path(saved["results_dir"]) / "Cell_Counts.csv"))
        self.assertEqual(opened.call_count, 2)

    def test_confirm_rechecks_busy_state_and_binds_to_the_reviewed_job(self):
        run, analysis, _ = self.completed_fixture()
        self.request_release(run.name)
        with patch.object(self.controller, "_run_maintenance") as operation:
            self.controller.confirmCountingReviewStorageRelease("different-job")
            operation.assert_not_called()
            self.assertEqual(self.controller.countingReviewStoragePlan["job_id"], run.name)
            self.controller._busy = True
            try:
                self.controller.confirmCountingReviewStorageRelease(run.name)
            finally:
                self.controller._busy = False
            operation.assert_not_called()
        self.assertEqual(self.controller.countingReviewStoragePlan, {})
        self.assertTrue((analysis.parent / "composite.png").exists())

    def test_unconfirmed_open_and_updating_jobs_are_not_eligible(self):
        run, _ = self.review_fixture()
        with patch.object(self.controller, "_run_maintenance") as operation:
            self.controller.requestCountingReviewStorageRelease(run.name)
            operation.assert_not_called()
        self.confirm_and_wait()
        self.reopen_counting(run.name)
        with patch.object(self.controller, "_run_maintenance") as operation:
            self.controller.requestCountingReviewStorageRelease(run.name)
            operation.assert_not_called()
        self.controller.counting.close()
        self.wait_until(lambda: self.controller.counting.drained)
        self.controller._updates_phase = "waiting_app"
        try:
            with patch.object(self.controller, "_run_maintenance") as operation:
                self.controller.requestCountingReviewStorageRelease(run.name)
                operation.assert_not_called()
        finally:
            self.controller._updates_phase = ""

    def test_marker_survives_late_job_summary_and_blocks_all_loader_routes(self):
        run, analysis, saved = self.completed_fixture()
        self.release(run.name)
        marker = analysis.parent / "review-storage.json"
        marker_bytes = marker.read_bytes()
        session = self.controller._session_for("cell-counting")
        session.job, session.run_dir = dict(saved), run
        session.run_details = RunDetails(saved, live=True)
        session.details_finalized = False
        self.controller._persist_detail_summary(session)
        self.assertEqual(marker.read_bytes(), marker_bytes)
        with patch.object(self.controller.counting, "open_analysis") as opened:
            with self.assertRaises(RuntimeError):
                self.controller._open_counting_analysis(analysis)
            self.controller.openCountingJob(run.name)
            opened.assert_not_called()
        # A stale event/outcome may not restore a retired session on startup.
        stale = {**saved, "status": "waiting_review"}
        paths.write_json(run / "job.json", stale)
        self.controller._load_jobs()
        with patch.object(self.controller, "_matches_process", side_effect=AssertionError("retired job reconnected")):
            self.controller._recover_live_job()
        for value in (analysis, Path(saved["results_dir"]) / "Cell_Count_Session.json"):
            with self.assertRaises((ValueError, RuntimeError, OSError)):
                self.controller.counting.open_analysis(value)
            self.assertFalse(self.controller.counting.available)

    def test_partial_and_corrupt_markers_never_offer_resume(self):
        run, analysis, _ = self.completed_fixture()
        marker = analysis.parent / "review-storage.json"
        for state in ("releasing", "partial"):
            paths.write_json(marker, {"schema_version": 1, "job_id": run.name, "state": state, "files": []})
            result = self.controller._result_for_job(self.controller._jobs[0])
            self.assertFalse(result["canResumeCounting"])
            self.assertTrue(result["canReleaseReviewStorage"])
        marker.write_text("broken json")
        result = self.controller._result_for_job(self.controller._jobs[0])
        self.assertFalse(result["canResumeCounting"])
        self.assertFalse(result["canReleaseReviewStorage"])


if __name__ == "__main__":
    unittest.main()
