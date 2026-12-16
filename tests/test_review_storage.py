"""Explicit review retirement uses synthetic files only, never research images."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from leap_desktop import task_storage
from leap_desktop.maintenance import component_use_lock
from leap_desktop.paths import AppPaths, write_json


class ReviewStorageTests(unittest.TestCase):
    review_files = ("counting/labels.npy", "counting/body-labels.npy", "counting/composite.png",
                    "counting/channels/C1.png", "counting/channels/C2.png")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="Leap review retirement ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.paths = AppPaths(self.root / "data", config_dir=self.root / "settings")
        self.source = self.root / "original.tif"
        self.source.write_bytes(b"original synthetic image")
        self.run = self.fixture("confirmed")

    def fixture(self, identifier):
        root = self.paths.runs / identifier
        revision = root / "counting/results/revision-001"
        revision.mkdir(parents=True)
        (root / "counting/channels").mkdir()
        for name in self.review_files:
            (root / name).write_bytes(("synthetic " + name).encode())
        (root / "counting/statistics").mkdir()
        (root / "counting/statistics/count.npy").write_bytes(b"statistics")
        (root / "counting/channels/C1-extra.png").write_bytes(b"not an owned display plane")
        (root / "counting/channels/C0.png").write_bytes(b"not a valid display channel")
        (root / "counting/observations.json").write_text('{"evidence": true}')
        write_json(root / "job.json", {"id": identifier, "run_id": identifier, "status": "completed",
            "module_id": "cell-counting", "revision": 1, "count": 3, "source": str(self.source),
            "analysis_path": str(root / "counting/analysis.json"), "results_dir": str(revision)})
        write_json(root / "request.json", {"source_path": str(self.source)})
        write_json(root / "counting/analysis.json", {"schema_version": 2, "run_id": identifier,
            "source_path": str(self.source), "channels": [{"index": 0, "path": "channels/C1.png"},
                                                           {"index": 1, "path": "channels/C2.png"}],
            "labels_path": "labels.npy"})
        confirmation = {"run_id": identifier, "revision": 1, "count": 3, "confirmed_at": "2026-01-01"}
        write_json(root / "counting/results/latest.json", {**confirmation,
            "results_dir": "revision-001", "session_path": "revision-001/Cell_Count_Session.json"})
        write_json(revision / "Cell_Count_Session.json", {**confirmation, "source_path": str(self.source),
            "analysis_path": "../../analysis.json", "labels_path": "../../labels.npy",
            "channels": [{"path": "../../channels/C1.png"}]})
        (revision / "Cell_Count_Overlay.png").write_bytes(b"formal numbered overlay")
        (revision / "Cell_Counts.csv").write_bytes(b"count\n3\n")
        return root

    def inspect(self, root=None, **kwargs):
        return task_storage.inspect_counting_review_storage(self.paths, (root or self.run).name, **kwargs)

    def release(self, plan=None, **kwargs):
        plan = plan or self.inspect()
        self.assertEqual(plan["status"], "inspected", plan)
        return task_storage.release_counting_review_storage(self.paths, self.run.name,
            plan_token=plan["plan_token"], **kwargs)

    def change(self, relative, **values):
        path = self.run / relative
        value = json.loads(path.read_text())
        value.update(values)
        write_json(path, value)

    def snapshot_protected(self):
        return {str(path.relative_to(self.run)): path.read_bytes() for path in self.run.rglob("*")
                if path.is_file() and str(path.relative_to(self.run)) not in self.review_files
                and path.name != "review-storage.json"}

    def test_release_removes_only_whitelist_and_preserves_every_formal_revision(self):
        old = self.run / "counting/results/revision-000"
        old.mkdir()
        (old / "Cell_Count_Overlay.png").write_bytes(b"historical result")
        protected = self.snapshot_protected()
        plan = self.inspect()
        self.assertEqual(len(plan["files"]), 5)
        result = self.release(plan)
        self.assertEqual(result["status"], "released", result)
        for item in plan["files"]:
            self.assertFalse((self.run / item["path"]).exists())
        self.assertEqual(protected, self.snapshot_protected())
        self.assertEqual(self.source.read_bytes(), b"original synthetic image")
        self.assertEqual(task_storage.counting_review_storage_state(self.paths, self.run.name)["state"], "released")
        self.assertFalse(self.inspect()["can_release"])
        self.assertEqual(self.release()["status"], "released")

    def test_sparse_estimate_uses_allocated_blocks_without_reading_pixels(self):
        sparse = self.run / "counting/labels.npy"
        with sparse.open("wb") as stream:
            stream.write(b"header")
            stream.seek(64 * 1024 * 1024 - 1)
            stream.write(b"\0")
        plan = self.inspect()
        self.assertGreater(plan["logical_bytes"], 64 * 1024 * 1024)
        self.assertLess(plan["allocated_bytes"], 1024 * 1024)
        self.assertEqual(plan["allocated_bytes"], sum((self.run / i["path"]).stat().st_blocks * 512 for i in plan["files"]))

    def test_unregistered_or_misnumbered_channel_files_are_preserved(self):
        foreign = self.run / "counting/channels/C999.png"
        foreign.write_bytes(b"user supplied unrelated image")
        self.change("counting/analysis.json", channels=[{"index": 0, "path": "channels/C2.png"},
                                                       {"index": 2, "path": str(self.source)}])
        plan = self.inspect()
        self.assertEqual(len(plan["files"]), 3)
        self.assertEqual(self.release(plan)["status"], "released")
        for name in ("C1.png", "C2.png", "C999.png"):
            self.assertTrue((foreign.parent / name).exists())
        self.assertEqual(foreign.read_bytes(), b"user supplied unrelated image")

    def test_unconfirmed_or_mismatched_results_fail_before_marker(self):
        for relative, field, value in [("job.json", "status", "waiting_review"),
                ("job.json", "module_id", "project-leap-2d"),
                ("counting/results/latest.json", "count", 4),
                ("counting/results/revision-001/Cell_Count_Session.json", "revision", 2)]:
            with self.subTest(relative=relative, field=field):
                path = self.run / relative
                before = path.read_bytes()
                self.change(relative, **{field: value})
                self.assertEqual(self.inspect()["status"], "failed")
                self.assertFalse((self.run / task_storage._REVIEW_MARKER).exists())
                path.write_bytes(before)

    def test_zero_length_result_blocks_release(self):
        for name in ("Cell_Count_Overlay.png", "Cell_Counts.csv"):
            path = self.run / "counting/results/revision-001" / name
            original = path.read_bytes()
            path.write_bytes(b"")
            self.assertEqual(self.inspect()["status"], "failed")
            self.assertFalse((self.run / task_storage._REVIEW_MARKER).exists())
            path.write_bytes(original)

    def test_concurrent_replacement_at_rename_keeps_the_new_file(self):
        target = self.run / "counting/body-labels.npy"
        incoming = self.run / "other-image"
        incoming.write_bytes(b"user data")
        rename = task_storage._rename_review_exclusive

        def swap(fd, old, new):
            if old == target.name:
                os.replace(incoming, target)
            rename(fd, old, new)

        with mock.patch.object(task_storage, "_rename_review_exclusive", side_effect=swap):
            result = self.release()
        self.assertEqual(result["state"], "partial")
        self.assertEqual(target.read_bytes(), b"user data")
        self.assertEqual(self.inspect()["status"], "failed")

    def test_interrupted_private_rename_can_be_retried(self):
        rename = task_storage._rename_review_exclusive

        def stop_after_rename(fd, old, new):
            rename(fd, old, new)
            raise KeyboardInterrupt

        with mock.patch.object(task_storage, "_rename_review_exclusive", side_effect=stop_after_rename):
            with self.assertRaises(KeyboardInterrupt):
                self.release()
        self.assertEqual(len(list(self.run.rglob(".leap-release-*"))), 1)
        self.assertEqual(len(self.inspect()["files"]), 5)
        self.assertEqual(self.release()["status"], "released")
        self.assertFalse(list(self.run.rglob(".leap-release-*")))

    def test_missing_formal_result_blocks_release(self):
        (self.run / "counting/results/revision-001/Cell_Counts.csv").unlink()
        self.assertEqual(self.inspect()["status"], "failed")

    def test_legacy_schema_with_display_images_only_is_supported(self):
        self.change("counting/analysis.json", schema_version=1)
        (self.run / "counting/labels.npy").unlink()
        (self.run / "counting/body-labels.npy").unlink()
        self.assertEqual(self.release()["status"], "released")

    def test_source_and_foreign_session_dependencies_block_release(self):
        other = self.fixture("other")
        target = self.run / "counting/labels.npy"
        session = other / "counting/results/revision-001/Cell_Count_Session.json"
        value = json.loads(session.read_text())
        value["labels_path"] = str(target)
        write_json(session, value)
        self.assertEqual(self.inspect()["status"], "failed")
        value.pop("labels_path")
        write_json(session, value)
        self.assertEqual(self.inspect(current_sources=[str(target)])["status"], "failed")
        self.change("request.json", source_path=str(target))
        self.assertEqual(self.inspect()["status"], "failed")
        self.assertTrue(target.exists())

    def test_own_historical_source_is_protected_even_after_relocation(self):
        old = self.run / "counting/results/revision-000"
        old.mkdir()
        write_json(old / "Cell_Count_Session.json", {"source_path": str(self.run / "counting/labels.npy")})
        self.assertEqual(self.inspect()["status"], "failed")

    def test_links_in_target_parent_and_records_are_rejected(self):
        target = self.run / "counting/channels/C1.png"
        data = target.read_bytes()
        target.unlink()
        target.symlink_to(self.source)
        self.assertEqual(self.inspect()["status"], "failed")
        target.unlink()
        os.link(self.source, target)
        self.assertEqual(self.inspect()["status"], "failed")
        target.unlink()
        target.write_bytes(data)
        channels = target.parent
        real = self.run / "counting/other-channels"
        channels.rename(real)
        channels.symlink_to(real, target_is_directory=True)
        self.assertEqual(self.inspect()["status"], "failed")
        channels.unlink()
        real.rename(channels)
        record = self.run / "job.json"
        backup = self.root / "job-backup.json"
        record.rename(backup)
        record.symlink_to(backup)
        self.assertEqual(self.inspect()["status"], "failed")
        self.assertEqual(self.source.read_bytes(), b"original synthetic image")

    def test_lock_and_live_worker_block_release(self):
        plan = self.inspect()
        with component_use_lock(self.paths.home):
            self.assertEqual(self.release(plan)["status"], "blocked")
        write_json(self.run / "worker.json", {"pid": 1234})
        live = subprocess.CompletedProcess([], 0, "python " + str(self.run / "request.json"), "")
        with mock.patch.object(task_storage.subprocess, "run", return_value=live):
            self.assertEqual(self.inspect()["status"], "blocked")
        (self.run / "worker.json").unlink()
        self.change("job.json", worker={"pid": 1234})
        with mock.patch.object(task_storage.subprocess, "run", return_value=live):
            self.assertEqual(self.inspect()["status"], "blocked")

    def test_owned_process_dictionary_and_extra_worker_metadata_are_supported(self):
        self.change("job.json", owned_processes={"1234": {"pid": 1234, "kind": "analysis",
                    "process_status": "exited"}}, worker={"pid": 1234, "kind": "analysis"})
        ended = subprocess.CompletedProcess([], 1, "", "")
        with mock.patch.object(task_storage.subprocess, "run", return_value=ended) as probe:
            self.assertEqual(self.inspect()["status"], "inspected")
        self.assertEqual(probe.call_count, 1)
        live = subprocess.CompletedProcess([], 0, "python " + str(self.run / "request.json"), "")
        with mock.patch.object(task_storage.subprocess, "run", return_value=live):
            self.assertEqual(self.inspect()["status"], "blocked")

    def test_stale_plan_is_rejected_before_deletion(self):
        plan = self.inspect()
        (self.run / "counting/channels/C1.png").write_bytes(b"changed")
        result = self.release(plan)
        self.assertEqual(result["status"], "failed")
        self.assertFalse((self.run / task_storage._REVIEW_MARKER).exists())
        self.assertTrue((self.run / "counting/labels.npy").exists())

    def test_partial_failure_records_state_and_retry_finishes_exact_manifest(self):
        remove = task_storage._review_unlink
        calls = []
        def fail_second(paths, root, item):
            calls.append(item)
            if len(calls) == 2:
                raise OSError("synthetic unlink failure")
            remove(paths, root, item)
        with mock.patch.object(task_storage, "_review_unlink", side_effect=fail_second):
            result = self.release()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["state"], "partial")
        self.assertEqual(len(result["removed_paths"]), 1)
        extra = self.run / "counting/channels/C3.png"
        extra.write_bytes(b"created after confirmation")
        plan = self.inspect()
        self.assertEqual(len(plan["files"]), 4)
        self.assertEqual(self.release(plan)["status"], "released")
        self.assertEqual(extra.read_bytes(), b"created after confirmation")

    def test_interruption_after_unlink_is_inferred_from_durable_manifest(self):
        remove = task_storage._review_unlink
        def interrupt(paths, root, item):
            remove(paths, root, item)
            raise KeyboardInterrupt("synthetic process interruption")
        with mock.patch.object(task_storage, "_review_unlink", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.release()
        self.assertEqual(task_storage.counting_review_storage_state(self.paths, self.run.name)["state"], "releasing")
        self.assertEqual(len(self.inspect()["files"]), 4)
        self.assertEqual(self.release()["status"], "released")

    def test_replaced_manifest_file_is_never_adopted_on_retry(self):
        with mock.patch.object(task_storage, "_review_unlink", side_effect=OSError("stopped")):
            self.assertEqual(self.release()["state"], "partial")
        target = self.run / "counting/labels.npy"
        target.unlink()
        target.write_bytes(b"different evidence")
        self.assertEqual(self.inspect()["status"], "failed")
        self.assertEqual(target.read_bytes(), b"different evidence")

    def test_tampered_journal_cannot_add_unregistered_image(self):
        with mock.patch.object(task_storage, "_review_unlink", side_effect=OSError("stopped")):
            self.release()
        foreign = self.run / "counting/channels/C999.png"
        foreign.write_bytes(b"foreign")
        marker_path = self.run / task_storage._REVIEW_MARKER
        marker = json.loads(marker_path.read_text())
        marker["files"].append({"path": "counting/channels/C999.png",
                                "identity": task_storage._review_stamp(foreign.stat())})
        write_json(marker_path, marker)
        self.assertEqual(self.inspect()["status"], "failed")
        self.assertEqual(foreign.read_bytes(), b"foreign")

    def test_marker_write_failure_removes_nothing_and_malformed_marker_blocks(self):
        plan = self.inspect()
        with mock.patch.object(task_storage, "write_json", side_effect=OSError("disk full")):
            result = self.release(plan)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(all((self.run / item["path"]).exists() for item in plan["files"]))
        marker = self.run / task_storage._REVIEW_MARKER
        marker.write_text("interrupted json")
        state = task_storage.counting_review_storage_state(self.paths, self.run.name)
        self.assertEqual(state["state"], "blocked")
        self.assertFalse(state["can_release"])
        self.assertEqual(self.inspect()["status"], "failed")

    def test_invalid_ids_never_escape_runs(self):
        for identifier in ("../outside", "", ".", "/tmp", "a/b", None):
            with self.subTest(identifier=identifier):
                self.assertEqual(task_storage.inspect_counting_review_storage(self.paths, identifier)["status"], "failed")


if __name__ == "__main__":
    unittest.main()
