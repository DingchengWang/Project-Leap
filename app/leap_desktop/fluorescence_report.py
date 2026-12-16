"""Name new desktop reports without changing the independently released engine."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import tempfile

from .paths import write_json

TITLE = "Astrocyte Fluorescence Intensity Report"
REPORT_NAME = TITLE + ".txt"
ENGINE_NAME = "IHC_2D_Analysis_Report.txt"
_ENGINE_HEADINGS = {b"PROJECT LEAP 2D ANALYSIS REPORT", b"PROJECT LEAP 2D - DAPI + GFAP ONLY ANALYSIS"}


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"Unexpected report file: {path}")
    return info


def finalize_report(paths, run, outcome):
    """Apply the display name only after the engine closed its publication journal.

    Keep the engine output until both the new file and its artifact reference
    are durable. A recovered job may arrive between any two steps.
    """
    files = outcome.get("artifacts")
    if (outcome.get("status") != "completed" or outcome.get("module_id") != "project-leap-2d"
            or outcome.get("run_id") != run.name or not isinstance(files, dict) or not files.get("report")):
        return
    folder = run / "workspace/Result"
    old, new = folder / ENGINE_NAME, folder / REPORT_NAME
    if (run.parent != paths.runs or outcome.get("results_dir") != str(folder)
            or files["report"] not in (str(old), str(new))):
        return
    paths.check_owned_directory(folder)
    journal = run / "workspace/Analysis Package/Run State/recovery/publication_transaction.json"
    if os.path.lexists(journal):
        raise ValueError("The engine is still finalizing its report.")
    if files["report"] == str(new) and not os.path.lexists(old):
        return
    before = _regular(old)
    original = old.read_bytes()
    title, sep, rest = original.partition(b"\n")
    underline, sep2, body = rest.partition(b"\n")
    if title.rstrip(b"\r") not in _ENGINE_HEADINGS or not sep or not sep2 or set(underline.rstrip(b"\r")) != set(b"="):
        raise ValueError("Unrecognized fluorescence report heading.")
    newline = b"\r\n" if title.endswith(b"\r") else b"\n"
    formatted = TITLE.encode() + newline + b"=" * len(TITLE) + newline + body
    if os.path.lexists(new):
        _regular(new)
        if new.read_bytes() != formatted:
            raise FileExistsError(new)
    else:
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".report-", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(formatted)
                stream.flush()
                os.fsync(stream.fileno())
                os.link(temporary, new)
            finally:
                temporary.unlink(missing_ok=True)
    # Never overwrite a colliding result or discard a file edited during naming.
    if files["report"] != str(new):
        record = run / "outcome.json"
        _regular(record)
        updated = {**outcome, "artifacts": {**files, "report": str(new)}}
        write_json(record, updated)
        outcome.update(updated)
    current = _regular(old)
    if (not os.path.samestat(current, before) or current.st_mtime_ns != before.st_mtime_ns
            or _regular(new).st_size != len(formatted) or new.read_bytes() != formatted):
        raise ValueError("The report changed during naming.")
    old.unlink()
