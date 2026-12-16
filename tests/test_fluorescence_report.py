"""Synthetic terminal records for the two supported fluorescence report formats."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from leap_desktop import fluorescence_report as report
from leap_desktop.paths import AppPaths, write_json
from leap_desktop.run_details import load_run_details


class DesktopReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="leap-report-")
        self.addCleanup(temp.cleanup)
        self.paths = AppPaths(Path(temp.name) / "store")
        self.run = self.paths.runs / "test"
        self.results = self.run / "workspace/Result"
        self.results.mkdir(parents=True)
        self.old = self.results / "IHC_2D_Analysis_Report.txt"
        self.new = self.results / "Astrocyte Fluorescence Intensity Report.txt"
        self.body = b"\nFinal ROI Count: 12\nROI Definition Channels: DAPI + GFAP\n"
        self.old.write_bytes(b"PROJECT LEAP 2D ANALYSIS REPORT\n===============================\n" + self.body)
        self.outcome = {"module_id": "project-leap-2d", "run_id": "test", "status": "completed",
                        "results_dir": str(self.results), "artifacts": {"report": str(self.old), "other": "preserve"}}
        write_json(self.run / "outcome.json", self.outcome)

    def finalize(self):
        report.finalize_report(self.paths, self.run, self.outcome)

    def test_completed_report_is_idempotent_and_preserves_all_rows(self):
        self.finalize()
        self.finalize()
        self.assertFalse(self.old.exists())
        self.assertEqual(self.new.read_bytes().split(b"\n", 2)[0], b"Astrocyte Fluorescence Intensity Report")
        self.assertEqual(self.new.read_bytes().split(b"\n", 2)[2], self.body)
        self.assertEqual(self.outcome["artifacts"], {"report": str(self.new), "other": "preserve"})
        self.assertEqual(json.loads((self.run / "outcome.json").read_text()), self.outcome)
        details = load_run_details(self.run, {"id": "test", "module_id": "project-leap-2d", "status": "completed"})
        self.assertTrue(any(row["label"] == "最终 ROI 数量" and row["value"] == "12"
                            for section in details["summarySections"] for row in section["rows"]))

    def test_gfap_report_recovers_after_failed_pointer_update(self):
        self.old.write_bytes(b"PROJECT LEAP 2D - DAPI + GFAP ONLY ANALYSIS\n============================================\n" + self.body)
        with patch.object(report, "write_json", side_effect=OSError("no space")), self.assertRaises(OSError):
            self.finalize()
        self.assertTrue(self.old.exists())
        self.assertEqual(self.outcome["artifacts"]["report"], str(self.old))
        self.finalize()
        self.assertEqual(self.new.read_bytes().split(b"\n", 2)[2], self.body)
        self.assertFalse(self.old.exists())

    def test_journal_links_and_collisions_are_protected(self):
        original = self.old.read_bytes()
        journal = self.run / "workspace/Analysis Package/Run State/recovery/publication_transaction.json"
        journal.parent.mkdir(parents=True)
        journal.write_text("pending")
        with self.assertRaises(ValueError):
            self.finalize()
        journal.unlink()
        self.new.symlink_to(self.old)
        with self.assertRaises(ValueError):
            self.finalize()
        self.new.unlink()
        self.new.write_bytes(b"unrelated")
        with self.assertRaises(FileExistsError):
            self.finalize()
        self.assertEqual(self.new.read_bytes(), b"unrelated")
        self.assertEqual(self.old.read_bytes(), original)

    def test_wrong_job_module_path_and_uncommitted_results_are_untouched(self):
        for field, value in (("status", "failed"), ("module_id", "cell-counting"),
                             ("run_id", "other"), ("artifacts", {"report": "/tmp/other.txt"})):
            report.finalize_report(self.paths, self.run, {**self.outcome, field: value})
            self.assertTrue(self.old.is_file())
            self.assertFalse(self.new.exists())
