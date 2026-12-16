"""Application-owned task storage; callers stop every consumer before mutation.

All operations are synchronous and Qt-free so the controller can run them on its
maintenance worker. Allocated-byte figures are estimates, not reclaimable space:
APFS clones can share physical extents that st_blocks cannot identify.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

from .maintenance import ComponentBusy, component_maintenance_lock
from .paths import write_json


_CACHE_PATHS = ("cache", "counting/.editor", "workspace/Sample Image")
_SOURCE_RECORDS = ("job.json", "request.json", "import-request.json", "import-result.json", "counting/analysis.json")


def _runs_root(paths):
    paths.check_owned_directory(paths.runs)
    return paths.runs.resolve(strict=True)


def _run(paths, identifier):
    if (not isinstance(identifier, str) or not identifier or identifier in (".", "..")
            or "/" in identifier or "\\" in identifier or "\x00" in identifier):
        raise ValueError("任务 ID 必须是单个目录名。")
    runs = _runs_root(paths)
    root = runs / identifier
    if root.is_symlink() or root.resolve(strict=True).parent != runs or not root.is_dir():
        raise ValueError("任务目录必须是 runs 下的真实直接子目录。")
    return root


def _run_directories(paths):
    for entry in sorted(_runs_root(paths).iterdir()):
        if entry.is_symlink():
            raise ValueError("任务目录不能是符号链接：" + entry.name)
        if entry.is_dir():
            yield _run(paths, entry.name)


def _walk(root):
    """Yield owned entries without descending through symbolic links."""
    yield root, root.lstat()
    if root.is_dir() and not root.is_symlink():
        def fail(error):
            raise error
        for directory, dirs, files in os.walk(root, followlinks=False, onerror=fail):
            for name in dirs + files:
                path = Path(directory) / name
                yield path, path.lstat()


def _size(root, seen=None):
    seen = set() if seen is None else seen
    allocated = logical = 0
    for _, info in _walk(root):
        identity = info.st_dev, info.st_ino
        if identity in seen:
            continue
        seen.add(identity)
        allocated += info.st_blocks * 512
        if stat.S_ISREG(info.st_mode):
            logical += info.st_size
    return allocated, logical


def _cache_targets(paths, root):
    targets = []
    for relative in _CACHE_PATHS:
        path = root / relative
        paths.check_owned_directory(path)
        if path.exists():
            targets.append(path)
    return targets


def task_storage_usage(paths, progress=None):
    """Return per-task allocated/logical bytes, with hard links counted once."""
    try:
        roots = list(_run_directories(paths))
        tasks, seen = [], set()
        total = 0
        for index, root in enumerate(roots):
            allocated, logical = _size(root)
            cache_seen = set()
            cache = sum(_size(path, cache_seen)[0] for path in _cache_targets(paths, root))
            total += _size(root, seen)[0]
            tasks.append({"id": root.name, "allocated_bytes": allocated,
                          "logical_bytes": logical, "cache_bytes": cache})
            if progress:
                progress((index + 1) / max(1, len(roots)), "正在统计任务占用…")
        paths.check_owned_directory(paths.cache)
        global_cache = _size(paths.cache)[0]
        total += _size(paths.cache, seen)[0]
        return {"status": "inspected", "tasks": tasks, "allocated_bytes": total,
                "global_cache_bytes": global_cache, "is_estimate": True,
                "message": "已统计应用内部任务及缓存占用。"}
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return {"status": "failed", "tasks": [], "message": str(exc)}


def _source_values(value, key=""):
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from _source_values(child, child_key)
    elif isinstance(value, list):
        for child in value:
            yield from _source_values(child, key)
    elif key in ("source", "source_path") and isinstance(value, str) and value and "\x00" not in value:
        yield value


def _resolved_reference(paths, value, base):
    reference = Path(value).expanduser()
    if not reference.is_absolute():
        reference = base / reference
    reference = paths.resolve_managed_path(reference)
    # References to already missing files do not lose data through deletion.
    return reference.resolve() if reference.exists() else None


def _source_references(paths, current_sources, excluded_runs=()):
    for value in current_sources:
        if value:
            yield _resolved_reference(paths, value, paths.home), "当前图像"
    for run in _run_directories(paths):
        if run.name in excluded_runs:
            continue
        for relative in _SOURCE_RECORDS:
            record = run / relative
            paths.check_owned_directory(record.parent)
            if record.is_symlink():
                raise ValueError("任务输入记录不能是符号链接：" + str(record))
            if record.exists():
                value = json.loads(record.read_text(encoding="utf-8"))
                for source in _source_values(value):
                    yield _resolved_reference(paths, source, record.parent), record


def _assert_unreferenced(targets, references):
    for reference, origin in references:
        if reference is not None and any(reference == target or reference.is_relative_to(target)
                                         for target in targets):
            raise ValueError("待清理目录仍被引用：" + str(origin) + " → " + str(reference))


def _identity(path):
    info = path.lstat()
    return info.st_dev, info.st_ino


def _remove_checked(paths, path, identity):
    paths.check_owned_directory(path.parent)
    if _identity(path) != identity:
        raise ValueError("待删除目录已发生变化：" + str(path))
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()
    if path.exists() or path.is_symlink():
        raise OSError("未能完整删除目录：" + str(path))


def delete_tasks(paths, identifiers, *, current_sources=(), progress=None):
    """Delete exact run roots only, after validating the entire requested batch."""
    deleted = []
    try:
        if not isinstance(identifiers, (list, tuple)) or not identifiers:
            raise ValueError("请选择要删除的任务。")
        with component_maintenance_lock(paths.home):
            identifiers = list(dict.fromkeys(identifiers))
            roots = [_run(paths, identifier) for identifier in identifiers]
            identities = [_identity(root) for root in roots]
            _assert_unreferenced(roots, _source_references(paths, current_sources, identifiers))
            for index, (root, identity) in enumerate(zip(roots, identities)):
                _remove_checked(paths, root, identity)
                deleted.append(root.name)
                if progress:
                    progress((index + 1) / len(roots), "正在删除所选任务…")
        return {"status": "deleted", "deleted_ids": deleted,
                "message": "已删除所选任务的应用内部数据；外部原图和导出文件保留。"}
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return {"status": "blocked" if isinstance(exc, ComponentBusy) else "failed",
                "deleted_ids": deleted, "message": str(exc)}


def _clear_cache(paths, identifiers, current_sources, progress, *, global_cache):
    cleared, removed = [], []
    try:
        with component_maintenance_lock(paths.home):
            roots = list(_run_directories(paths)) if identifiers is None else [_run(paths, item) for item in identifiers]
            completed = []
            for root in roots:
                record = root / "job.json"
                if record.is_symlink():
                    raise ValueError("任务记录不能是符号链接：" + root.name)
                if not record.exists():
                    continue
                value = json.loads(record.read_text(encoding="utf-8"))
                if isinstance(value, dict) and value.get("status") == "completed":
                    completed.append(root)
            task_targets = [(root, _cache_targets(paths, root)) for root in completed]
            targets = [target for _, items in task_targets for target in items]
            references = list(_source_references(paths, current_sources))
            global_targets = []
            if global_cache:
                paths.check_owned_directory(paths.cache)
                for entry in paths.cache.iterdir():
                    if not any(reference is not None and (reference == entry or reference.is_relative_to(entry))
                               for reference, _ in references):
                        global_targets.append(entry)
                targets.extend(global_targets)
            identities = {target: _identity(target) for target in targets}
            _assert_unreferenced(targets, references)
            for index, (root, items) in enumerate(task_targets):
                for target in items:
                    _remove_checked(paths, target, identities[target])
                    removed.append(str(target))
                cleared.append(root.name)
                if progress:
                    progress((index + 1) / max(1, len(task_targets)), "正在清理已完成任务的临时数据…")
            for target in global_targets:
                _remove_checked(paths, target, identities[target])
                removed.append(str(target))
        return {"status": "cleared", "cleared_ids": cleared, "removed_paths": removed,
                "message": "已清理预览缓存及已完成任务的临时数据；源文件和结果保留。"}
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return {"status": "blocked" if isinstance(exc, ComponentBusy) else "failed",
                "cleared_ids": cleared, "removed_paths": removed, "message": str(exc)}


def clear_disposable_cache(paths, *, current_sources=(), progress=None):
    """Clear global Qt cache and only completed tasks' known temporary roots."""
    return _clear_cache(paths, None, current_sources, progress, global_cache=True)


def cleanup_completed_task(paths, identifier, *, current_sources=(), progress=None):
    """Release one completed task's temporary roots after consumers detach."""
    return _clear_cache(paths, [identifier], current_sources, progress, global_cache=False)


# This is an explicit, irreversible retirement of review evidence, not cache
# cleanup. Metadata may select only these exact owned names, never arbitrary paths.
_REVIEW_MARKER = "counting/review-storage.json"
_REVIEW_FIXED = ("counting/labels.npy", "counting/body-labels.npy", "counting/composite.png")
_REVIEW_CHANNEL = re.compile(r"counting/channels/C[1-9][0-9]*\.png\Z")


def _review_target_name(value):
    return isinstance(value, str) and (value in _REVIEW_FIXED or bool(_REVIEW_CHANNEL.fullmatch(value)))


def _review_stamp(info):
    return [info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns, info.st_blocks]


def _review_file(paths, path):
    paths.check_owned_directory(path.parent)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("审核文件必须是无链接的普通文件：" + str(path))
    return _review_stamp(info)


def _review_json(paths, path):
    before = _review_file(paths, path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        if _review_stamp(os.fstat(stream.fileno())) != before:
            raise ValueError("审核记录在读取前发生变化。")
        value = json.load(stream)
        if _review_stamp(os.fstat(stream.fileno())) != before:
            raise ValueError("审核记录在读取期间发生变化。")
    if not isinstance(value, dict):
        raise ValueError("审核记录必须为 JSON 对象：" + str(path))
    return value, before


def _review_marker(paths, root):
    marker = root / _REVIEW_MARKER
    paths.check_owned_directory(marker.parent)
    if not marker.exists() and not marker.is_symlink():
        return None
    value, _ = _review_json(paths, marker)
    if (value.get("schema_version") != 1 or value.get("job_id") != root.name
            or value.get("state") not in ("releasing", "partial", "released")
            or not isinstance(value.get("files"), list)):
        raise ValueError("审核图像清理记录无效；已阻止继续审核和清理。")
    names = set()
    for item in value["files"]:
        if (not isinstance(item, dict) or not _review_target_name(item.get("path"))
                or item["path"] in names or not isinstance(item.get("identity"), list)
                or len(item["identity"]) != 8 or any(type(v) is not int for v in item["identity"])):
            raise ValueError("审核图像清理清单无效。")
        names.add(item["path"])
    return value


def counting_review_storage_state(paths, identifier):
    """Cheap UI status; any unreadable marker fails closed, without a scan."""
    try:
        root = _run(paths, identifier)
        marker = _review_marker(paths, root)
        state = marker["state"] if marker else "available"
        message = ("内部会话图像已删除，无法继续审核或重新打开计数。已保存结果和原始图像保留。"
                   if state == "released" else
                   "内部会话图像清理未完成，无法继续审核；可重试清理。已保存结果和原始图像保留。"
                   if marker else "")
        return {"job_id": identifier, "state": state, "can_release": state != "released",
                "message": message}
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return {"job_id": identifier, "state": "blocked", "can_release": False, "message": str(exc)}


def _review_reference(paths, value, base):
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("计数结果路径无效。")
    path = Path(value)
    return paths.resolve_managed_path(path if path.is_absolute() else base / path).resolve()


def _review_worker_idle(paths, root, job):
    owned = job.get("owned_processes") or []
    if isinstance(owned, dict):
        records = [owned] if "pid" in owned else list(owned.values())
    elif isinstance(owned, list):
        records = list(owned)
    else:
        raise ValueError("计数进程记录无效。")
    if job.get("worker"):
        records.append(job["worker"])
    worker = root / "worker.json"
    if worker.exists() or worker.is_symlink():
        records.append(_review_json(paths, worker)[0])
    checked = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("计数进程记录无效。")
        pid = record.get("pid")
        if type(pid) is not int or pid <= 0:
            raise ValueError("计数进程标识无效。")
        if pid in checked:
            continue
        checked.add(pid)
        command = subprocess.run(["/bin/ps", "-ww", "-p", str(pid), "-o", "command="],
                                 capture_output=True, text=True, timeout=3)
        request = record.get("request_path")
        if command.returncode == 0 and (str(root) in command.stdout
                or isinstance(request, str) and request and request in command.stdout):
            raise ComponentBusy("该计数任务仍有活动进程，请等待结束后重试。")
        if command.returncode not in (0, 1):
            raise ValueError("无法核验计数进程是否已结束。")


def _review_confirmation(paths, root):
    """Require the committed job, pointer and confirmed revision to agree."""
    job, job_stamp = _review_json(paths, root / "job.json")
    if (job.get("id") != root.name or job.get("module_id") != "cell-counting"
            or job.get("status") != "completed" or type(job.get("revision")) is not int
            or job["revision"] < 1 or type(job.get("count")) is not int or job["count"] < 0):
        raise ValueError("只能释放已完成且已确认的计数任务图像。")
    _review_worker_idle(paths, root, job)
    base = root / "counting"
    if _review_reference(paths, job.get("analysis_path"), root) != base / "analysis.json":
        raise ValueError("计数分析记录不属于当前任务。")
    analysis, analysis_stamp = _review_json(paths, base / "analysis.json")
    if analysis.get("run_id") != root.name or analysis.get("schema_version") not in (1, 2):
        raise ValueError("计数分析记录与任务不一致。")
    pointer, pointer_stamp = _review_json(paths, base / "results/latest.json")
    revision = base / "results" / f"revision-{job['revision']:03d}"
    session_path = revision / "Cell_Count_Session.json"
    if (_review_reference(paths, job.get("results_dir"), root) != revision
            or _review_reference(paths, pointer.get("session_path"), base / "results") != session_path
            or _review_reference(paths, pointer.get("results_dir"), base / "results") != revision):
        raise ValueError("已确认计数结果目录不一致。")
    session, session_stamp = _review_json(paths, session_path)
    if _review_reference(paths, session.get("analysis_path"), revision) != base / "analysis.json":
        raise ValueError("已确认会话引用了不同的分析记录。")
    for record in (pointer, session):
        if (record.get("run_id") != root.name or type(record.get("revision")) is not int
                or record["revision"] != job["revision"]
                or type(record.get("count")) is not int or record["count"] != job["count"]
                or not record.get("confirmed_at")):
            raise ValueError("计数确认记录不一致。")
    proof = [job_stamp, analysis_stamp, pointer_stamp, session_stamp]
    for name in ("Cell_Count_Overlay.png", "Cell_Counts.csv"):
        artifact = _review_file(paths, revision / name)
        if artifact[4] == 0:
            raise ValueError("已保存的计数文件为空，无法安全删除会话图像。")
        proof.append(artifact)
    return proof, analysis, {root / "job.json": job, base / "analysis.json": analysis,
                            base / "results/latest.json": pointer, session_path: session}


def _review_path_values(value, key=""):
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from _review_path_values(child, child_key)
    elif isinstance(value, list):
        for child in value:
            yield from _review_path_values(child, key)
    elif isinstance(value, str) and value and (key in ("path", "source") or key.endswith("_path")):
        yield value


def _review_dependencies(paths, root, targets, current_sources, known_records):
    _assert_unreferenced(targets, ((_resolved_reference(paths, item, paths.home), "当前图像")
                                   for item in current_sources if item))
    # Other tasks may reuse these files as review evidence rather than raw input.
    for other in _run_directories(paths):
        records = [other / name for name in _SOURCE_RECORDS]
        records.append(other / "counting/draft.json")
        results = other / "counting/results"
        paths.check_owned_directory(results)
        if results.exists():
            records.extend(results.glob("revision-*/Cell_Count_Session.json"))
        for record in records:
            if record.exists() or record.is_symlink():
                value = known_records.get(record)
                if value is None:
                    value, _ = _review_json(paths, record)
                values = _source_values(value) if other == root else _review_path_values(value)
                _assert_unreferenced(targets, ((_resolved_reference(paths, item, record.parent), record)
                                               for item in values))


def _staged_review_name(item):
    # Derived from the durable manifest, so a crash between rename and unlink
    # cannot orphan a multi-gigabyte file or make a retry adopt a replacement.
    digest = hashlib.sha256(json.dumps([item["path"], item["identity"]]).encode()).hexdigest()
    return ".leap-release-" + digest


def _same_staged_review(actual, expected):
    # rename updates ctime. Device, inode, mode, link count, size, mtime and
    # allocated blocks must still match the confirmed object.
    return actual[:6] == expected[:6] and actual[7] == expected[7]


def _review_plan(paths, identifier, current_sources):
    root = _run(paths, identifier)
    proof, analysis, known_records = _review_confirmation(paths, root)
    marker = _review_marker(paths, root)
    state = marker["state"] if marker else "available"
    names = set(_REVIEW_FIXED)
    paths.check_owned_directory(root / "counting/channels")
    for channel in analysis.get("channels", []):
        if not isinstance(channel, dict):
            raise ValueError("计数显示通道记录无效。")
        index, value = channel.get("index"), channel.get("path")
        if type(index) is int and index >= 0 and isinstance(value, str) and value:
            name = f"counting/channels/C{index + 1}.png"
            declared = Path(value)
            declared = paths.resolve_managed_path(declared if declared.is_absolute() else root / "counting" / declared)
            # Compare the declared name before following any filesystem link;
            # a symlink at the selected name must be rejected by _review_file.
            if Path(os.path.abspath(declared)) == root / name:
                names.add(name)
    if marker:
        inventory = marker["files"]
        if any(item["path"] not in names for item in inventory):
            raise ValueError("审核图像清理清单与分析登记不一致。")
    else:
        inventory = []
        for name in sorted(names):
            target = root / name
            if target.exists() or target.is_symlink():
                inventory.append({"path": name, "identity": _review_file(paths, target)})
    remaining = []
    for item in inventory:
        target = root / item["path"]
        paths.check_owned_directory(target.parent)
        staged = target.with_name(_staged_review_name(item))
        if os.path.lexists(staged):
            if (not marker or os.path.lexists(target)
                    or not _same_staged_review(_review_file(paths, staged), item["identity"])):
                raise ValueError("待清理文件已改变；请检查任务数据。")
            remaining.append(item)
        elif os.path.lexists(target):
            if _review_file(paths, target) != item["identity"]:
                raise ValueError("待清理文件已改变；请检查任务数据。")
            remaining.append(item)
    if state == "released" and remaining:
        raise ValueError("已释放图像重新出现；请检查任务数据。")
    targets = [root / item["path"] for item in remaining]
    targets.extend((root / item["path"]).with_name(_staged_review_name(item)) for item in remaining)
    _review_dependencies(paths, root, targets, current_sources, known_records)
    token_data = [identifier, _identity(root), proof, marker, remaining]
    token = hashlib.sha256(json.dumps(token_data, sort_keys=True).encode()).hexdigest()
    return root, {"status": "inspected", "job_id": identifier, "state": state,
                  "can_release": state != "released" and bool(inventory), "files": remaining,
                  "allocated_bytes": sum(item["identity"][7] * 512 for item in remaining),
                  "logical_bytes": sum(item["identity"][4] for item in remaining),
                  "is_estimate": True, "plan_token": token,
                  "message": "将仅删除继续审核所需的内部图像；所有已确认结果文件和原图保留。"}, inventory


def inspect_counting_review_storage(paths, identifier, *, current_sources=(), progress=None):
    """Validate and estimate on the maintenance worker before every confirmation."""
    try:
        with component_maintenance_lock(paths.home):
            return _review_plan(paths, identifier, current_sources)[1]
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return {"status": "blocked" if isinstance(exc, ComponentBusy) else "failed",
                **counting_review_storage_state(paths, identifier), "can_release": False,
                "allocated_bytes": 0, "logical_bytes": 0, "plan_token": "", "files": [],
                "message": str(exc)}


def _review_write_marker(paths, root, marker):
    target = root / _REVIEW_MARKER
    paths.check_owned_directory(target.parent)
    if target.exists() or target.is_symlink():
        _review_file(paths, target)
    write_json(target, marker)
    # Persist the directory entry before unlinking any review image.
    fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _rename_review_exclusive(fd, old, new):
    rename = ctypes.CDLL(None, use_errno=True).renameatx_np
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(fd, os.fsencode(old), fd, os.fsencode(new), 0x00000004):  # macOS RENAME_EXCL
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), old)


def _review_unlink(paths, root, item):
    target = root / item["path"]
    paths.check_owned_directory(target.parent)
    parent_identity = _identity(target.parent)
    fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != parent_identity:
            raise ValueError("待清理文件目录已改变。")
        staged = _staged_review_name(item)
        try:
            original = os.stat(target.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            original = None  # Retry an interrupted rename only after verifying its identity.
        if original is not None:
            if _review_stamp(original) != item["identity"]:
                raise ValueError("待清理文件已改变。")
            _rename_review_exclusive(fd, target.name, staged)
        # Verify the object we actually moved, never unlink the public name.
        moved = _review_stamp(os.stat(staged, dir_fd=fd, follow_symlinks=False))
        if not _same_staged_review(moved, item["identity"]):
            if original is not None:
                _rename_review_exclusive(fd, staged, target.name)
            raise ValueError("待清理文件已改变。")
        paths.check_owned_directory(target.parent)
        if _identity(target.parent) != parent_identity:
            raise ValueError("待清理文件目录已改变。")
        os.unlink(staged, dir_fd=fd)
        os.fsync(fd)
    finally:
        os.close(fd)


def release_counting_review_storage(paths, identifier, *, plan_token, current_sources=(), progress=None):
    """Retire exactly the confirmed manifest; a crash leaves a noneditable marker.

    Missing manifest files on retry are already removed. A replaced file is never
    adopted. The caller must detach the editor and drain every image consumer.
    """
    removed = []
    try:
        with component_maintenance_lock(paths.home):
            root, plan, inventory = _review_plan(paths, identifier, current_sources)
            if not isinstance(plan_token, str) or not plan_token or plan_token != plan["plan_token"]:
                raise ValueError("任务数据已改变，请重新查看清理确认。")
            if plan["state"] == "released":
                return {**plan, "status": "released", "released_ids": [identifier], "removed_paths": []}
            if not plan["can_release"]:
                raise ValueError("该任务没有可释放的审核图像。")
            marker = {"schema_version": 1, "job_id": identifier, "state": "releasing", "files": inventory}
            _review_write_marker(paths, root, marker)
            try:
                for index, item in enumerate(plan["files"]):
                    _review_unlink(paths, root, item)
                    removed.append(item["path"])
                    if progress:
                        progress((index + 1) / len(plan["files"]), "正在释放继续审核所需的内部图像…")
                marker["state"] = "released"
                _review_write_marker(paths, root, marker)
            except (OSError, ValueError, TypeError, RuntimeError):
                marker["state"] = "partial"
                try:
                    _review_write_marker(paths, root, marker)
                except (OSError, ValueError, TypeError, RuntimeError):
                    pass  # The durable releasing marker already blocks reopening.
                raise
            return {"status": "released", "job_id": identifier, "state": "released", "can_release": False,
                    "released_ids": [identifier], "removed_paths": removed,
                    "message": "继续审核所需的内部图像已释放；原图和全部已确认结果文件保留。此任务不能再继续审核。"}
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return {"status": "blocked" if isinstance(exc, ComponentBusy) else "failed",
                **counting_review_storage_state(paths, identifier), "released_ids": [],
                "removed_paths": removed, "message": str(exc)}
