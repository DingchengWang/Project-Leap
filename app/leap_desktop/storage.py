"""Verified data relocation. Scientific records are copied without alteration."""
from __future__ import annotations

import ctypes
from contextlib import ExitStack, contextmanager
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import uuid

from .paths import (APPLICATION_ID, AppPaths, DEFAULT_CONFIG_NAME, DEFAULT_DATA_NAME,
                    LEGACY_CONFIG_NAME, LEGACY_DATA_NAME, ensure_app_home,
                    ensure_config_home, write_json)


class ApplicationAlreadyRunning(RuntimeError):
    """A current or legacy application owns the startup lock."""


def _instance_lock(config, lock_factory):
    lock = lock_factory(str(config / "application.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        raise ApplicationAlreadyRunning("请使用已打开的 Project Leap 窗口。")
    return lock


@contextmanager
def _exclusive_file_lock(path):
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EACCES):
                raise ApplicationAlreadyRunning("分析或维护正在使用组件；请在任务及 Fiji 结束后重试。") from exc
            raise
        yield
    finally:
        os.close(descriptor)


def _sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _rename_directory_exclusive(source, destination):
    """Same-filesystem, no-replacement rename preserves every descendant inode."""
    if source.stat().st_dev != destination.parent.stat().st_dev:
        raise ValueError("默认存储升级需要源目录和目标目录位于同一文件系统。")
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform != "darwin":
        raise OSError("当前系统不支持排他式存储目录迁移。")
    rename = library.renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(source), os.fsencode(destination), 0x00000004):  # RENAME_EXCL
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))
    _sync_directory(destination.parent)


def _read_owned_json(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("存储迁移记录缺失或不是普通文件：" + str(path))
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1 or value.get("application") != APPLICATION_ID:
        raise ValueError("存储迁移记录不属于 Project Leap：" + str(path))
    return value


def _directory_identity(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("存储迁移目录缺失或是符号链接：" + str(path))
    info = path.stat()
    return [info.st_dev, info.st_ino]


def _validate_movable_links(root):
    """Check relocation-sensitive links without reading research file content."""
    def unreadable(error):
        raise error
    for directory, folders, files in os.walk(root, followlinks=False, onerror=unreadable):
        for name in folders + files:
            path = Path(directory) / name
            if path.is_symlink():
                target = os.readlink(path)
                if os.path.isabs(target) or not path.exists() or not path.resolve().is_relative_to(root):
                    raise ValueError("应用数据含外部或失效符号链接：" + str(path.relative_to(root)))


def _locate_migration_directory(source, target, identity):
    candidates = [source] if source == target else [source, target]
    present = [path for path in candidates if path.exists() or path.is_symlink()]
    if len(present) != 1 or _directory_identity(present[0]) != identity:
        raise ValueError("存储迁移目录发生冲突或已被替换；请保留现有目录并恢复原目录后重试。")
    return present[0]


def _validate_upgrade_record(record, old_config, new_config, old_default, new_default):
    if (record.get("kind") != "default-storage-upgrade" or
            record.get("old_config") != str(old_config) or record.get("new_config") != str(new_config)):
        raise ValueError("默认存储迁移记录无效。")
    source = record.get("old_data")
    if not isinstance(source, str) or not Path(source).is_absolute():
        raise ValueError("默认存储迁移来源无效。")
    old_data = Path(source)
    new_data = new_default if old_data == old_default else old_data
    if record.get("new_data") != str(new_data):
        raise ValueError("默认存储迁移目标无效。")
    for field in ("data_identity", "config_identity"):
        if not isinstance(record.get(field), list) or len(record[field]) != 2 or any(type(n) is not int for n in record[field]):
            raise ValueError("默认存储迁移目录身份无效。")
    if any(a == b or a.is_relative_to(b) or b.is_relative_to(a)
           for a in (old_data, new_data) for b in (old_config, new_config)):
        raise ValueError("应用配置目录和数据目录必须相互独立。")
    return old_data, new_data


def _upgrade_default_storage(old_config, new_config, old_default, new_default, journal, lock_factory):
    """Recover forward using directory identities; never rewrite task records."""
    record = _read_owned_json(journal) if journal.exists() or journal.is_symlink() else None
    if record is None:
        if new_config.exists() or new_config.is_symlink():
            raise ValueError("新旧应用配置目录同时存在；请确认要保留的配置后重试，应用不会自动合并。")
        ensure_config_home(old_config, create=False)
        _read_owned_json(old_config / "configuration.json")
        settings = _read_owned_json(old_config / "storage.json")
        data_value = settings.get("data_dir")
        if not isinstance(data_value, str) or not Path(data_value).is_absolute():
            raise ValueError("旧应用数据位置无效。")
        old_data = Path(data_value)
        ensure_app_home(old_data, create=False)
        marker = _read_owned_json(old_data / "application.json")
        if marker.get("config_dir") != str(old_config):
            raise ValueError("旧应用数据与配置目录不匹配。")
        new_data = new_default if old_data == old_default else old_data
        record = {"schema_version": 1, "application": APPLICATION_ID, "kind": "default-storage-upgrade",
                  "old_config": str(old_config), "new_config": str(new_config),
                  "old_data": str(old_data), "new_data": str(new_data),
                  "config_identity": _directory_identity(old_config), "data_identity": _directory_identity(old_data)}
    old_data, new_data = _validate_upgrade_record(record, old_config, new_config, old_default, new_default)
    config = _locate_migration_directory(old_config, new_config, record["config_identity"])
    home = _locate_migration_directory(old_data, new_data, record["data_identity"])
    ensure_config_home(config, create=False)
    ensure_app_home(home, create=False)
    instance = _instance_lock(config, lock_factory)
    try:
        with ExitStack() as locks:
            locks.enter_context(_exclusive_file_lock(config / "maintenance.lock"))
            legacy_lock = home / "components/project-leap-2d/component.lock"
            if any(path.is_symlink() for path in (home / "components", legacy_lock.parent)):
                raise ValueError("受管理组件目录不得为符号链接。")
            if legacy_lock.exists() or legacy_lock.is_symlink():
                locks.enter_context(_exclusive_file_lock(legacy_lock))
            # Revalidate under both locks before publishing the recovery record.
            if (_locate_migration_directory(old_config, new_config, record["config_identity"]) != config or
                    _locate_migration_directory(old_data, new_data, record["data_identity"]) != home):
                raise ValueError("存储迁移目录在加锁期间发生变化。")
            marker = _read_owned_json(home / "application.json")
            settings = _read_owned_json(config / "storage.json")
            if marker.get("config_dir") not in (str(old_config), str(new_config)) or settings.get("data_dir") not in (str(old_data), str(new_data)):
                raise ValueError("存储迁移绑定与恢复记录不匹配。")
            previous = marker.get("previous_data_dirs", [])
            if not isinstance(previous, list) or any(not isinstance(value, str) for value in previous):
                raise ValueError("历史数据位置记录无效。")
            if home != new_data:
                _validate_movable_links(home)
            if config != new_config:
                _validate_movable_links(config)
            if not journal.exists():
                write_json(journal, record)
                _sync_directory(journal.parent)
            if home != new_data:
                _rename_directory_exclusive(home, new_data)
                home = new_data
            if _directory_identity(home) != record["data_identity"]:
                raise ValueError("迁移后的数据目录身份不匹配。")
            marker["config_dir"] = str(new_config)
            if old_data != new_data:
                marker["previous_data_dirs"] = list(dict.fromkeys([*previous, str(old_data)]))
            write_json(home / "application.json", marker)
            _sync_directory(home)
            write_json(config / "storage.json", {**settings, "data_dir": str(new_data)})
            _sync_directory(config)
            if config != new_config:
                # The legacy binding now rejects old launches before their lock
                # stage. Release Qt's path-based lock before moving its directory.
                instance.unlock()
                instance = None
                _rename_directory_exclusive(config, new_config)
                config = new_config
                instance = _instance_lock(config, lock_factory)
            if _directory_identity(config) != record["config_identity"]:
                raise ValueError("迁移后的配置目录身份不匹配。")
            paths = AppPaths(config_dir=new_config)
            journal.unlink()
            _sync_directory(journal.parent)
            return paths, instance
    except BaseException:
        if instance is not None:
            instance.unlock()
        raise


def open_application_paths(data_dir=None, *, config_dir=None, lock_factory):
    """Lock default startup, upgrade verified legacy storage, then open paths.

    Explicit isolated roots retain their existing selection rules. The Qt lock
    factory is supplied by the entrypoint so this module remains GUI-independent.
    """
    support = (Path.home() / "Library/Application Support").resolve()
    old_config, new_config = support / LEGACY_CONFIG_NAME, support / DEFAULT_CONFIG_NAME
    old_default, new_default = support / LEGACY_DATA_NAME, support / DEFAULT_DATA_NAME
    explicit_home = data_dir or os.environ.get("PROJECT_LEAP_HOME")
    explicit_config = config_dir or os.environ.get("PROJECT_LEAP_CONFIG_HOME")
    default_startup = explicit_home is None and (explicit_config is None or
        Path(explicit_config).expanduser().absolute() in (old_config, new_config))
    if not default_startup:
        paths = AppPaths(data_dir, config_dir=config_dir)
        return paths, _instance_lock(paths.config_home, lock_factory)
    support.mkdir(parents=True, exist_ok=True)
    # This inode stays outside both directories during their one-time rename.
    with _exclusive_file_lock(support / ".Project Leap Settings.startup.lock"):
        journal = support / ".Project Leap Settings.migration.json"
        if journal.exists() or journal.is_symlink() or old_config.exists() or old_config.is_symlink():
            return _upgrade_default_storage(old_config, new_config, old_default, new_default, journal, lock_factory)
        if not new_config.exists() and (old_default.exists() or old_default.is_symlink()):
            raise ValueError("旧默认数据目录存在但缺少已验证的配置；请恢复原配置后重试。")
        ensure_config_home(new_config)
        instance = _instance_lock(new_config, lock_factory)
        try:
            return AppPaths(config_dir=new_config), instance
        except BaseException:
            instance.unlock()
            raise


def _copy_preserving_sparse(source, destination):
    """Keep sparse data sparse; never permit copyfile's dense-copy fallback."""
    info = os.stat(source, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_blocks * 512 >= info.st_size:
        return shutil.copy2(source, destination, follow_symlinks=False)
    if sys.platform != "darwin":
        raise OSError("稀疏应用数据迁移需要 macOS copyfile 支持。")
    library = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    copyfile = library.copyfile
    copyfile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
    copyfile.restype = ctypes.c_int
    # copyfile.h: EXCL, NOFOLLOW_SRC, NOFOLLOW_DST, DATA_SPARSE. Do not add
    # COPYFILE_DATA: copyfile(3) permits a dense fallback when that flag is set.
    flags = (1 << 17) | (1 << 18) | (1 << 19) | (1 << 27)
    if copyfile(os.fsencode(source), os.fsencode(destination), None, flags):
        code = ctypes.get_errno()
        raise OSError(code, "无法保持稀疏文件迁移；目标文件系统必须支持稀疏复制：" + os.strerror(code), str(source))
    shutil.copystat(source, destination, follow_symlinks=False)
    return str(destination)


def _publish_directory(paths, source, destination):
    """Publish through the macOS coordinator on the maintenance worker thread."""
    library = ctypes.CDLL(str(paths.native_library))
    try:
        publish = library.leap_storage_publish_directory
    except AttributeError as exc:
        raise RuntimeError("应用存储迁移组件缺少必要接口。") from exc
    publish.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_char), ctypes.c_size_t]
    publish.restype = ctypes.c_int
    error = ctypes.create_string_buffer(4096)
    if publish(os.fsencode(source), os.fsencode(destination), error, len(error)):
        raise OSError("无法发布迁移数据目录：" + error.value.decode("utf-8", errors="replace"))


def tree_manifest(root):
    """Inventory bytes, modes and internal links without following links."""
    root = Path(root).resolve()
    entries = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in sorted(dirs + files):
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                target = os.readlink(path)
                if os.path.isabs(target) or not path.resolve().is_relative_to(root) or not path.exists():
                    raise ValueError("应用数据含外部或失效符号链接：" + relative)
                entries[relative] = ("link", target)
            elif stat.S_ISDIR(info.st_mode):
                entries[relative] = ("directory", stat.S_IMODE(info.st_mode))
            elif stat.S_ISREG(info.st_mode):
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                        digest.update(chunk)
                entries[relative] = ("file", info.st_size, stat.S_IMODE(info.st_mode), digest.hexdigest())
            else:
                raise ValueError("应用数据含不支持的文件类型：" + relative)
    return entries


def migrate_app_data(paths, destination, progress=None):
    """Copy, verify, activate the fixed pointer, then remove the old copy."""
    from .maintenance import ComponentBusy, component_maintenance_lock
    stage = None
    target = None
    target_created = False
    activated = False
    old = paths.home
    def report(fraction, message):
        if progress:
            progress(fraction, message)
    try:
        with component_maintenance_lock(old):
            target = ensure_app_home(destination, create=False)
            if target == old or target.is_relative_to(old) or old.is_relative_to(target):
                raise ValueError("新数据目录必须与当前数据目录相互独立。")
            config = paths.config_home
            if target == config or target.is_relative_to(config) or config.is_relative_to(target):
                raise ValueError("新数据目录不能包含固定配置目录。")
            if target.exists() and any(target.iterdir()):
                raise ValueError("迁移目标必须是新的空目录。")
            target.parent.mkdir(parents=True, exist_ok=True)
            stage = target.with_name("." + target.name + ".migrating-" + uuid.uuid4().hex)
            report(0.05, "正在校验现有应用数据…")
            original = tree_manifest(old)
            report(0.20, "正在复制组件、任务与结果…")
            shutil.copytree(old, stage, symlinks=True, copy_function=_copy_preserving_sparse)
            report(0.70, "正在核对完整数据副本…")
            if tree_manifest(stage) != original or tree_manifest(old) != original:
                raise ValueError("迁移校验失败；原数据目录仍可用。")
            marker = stage / "application.json"
            state = json.loads(marker.read_text(encoding="utf-8"))
            previous = state.get("previous_data_dirs", [])
            state["previous_data_dirs"] = list(dict.fromkeys([*previous, str(old)]))
            write_json(marker, state)
            _publish_directory(paths, stage, target)
            stage = None
            target_created = True
            report(0.95, "正在启用已验证的数据目录…")
            write_json(paths.settings_file, {"schema_version": 1, "application": APPLICATION_ID, "data_dir": str(target)})
            activated = True
            cleanup_warning = ""
            try:
                shutil.rmtree(old)
            except OSError as exc:
                cleanup_warning = str(exc)
            result = {"status": "migrated", "message": "应用数据迁移完成，正在重新启动。", "data_dir": str(target),
                      "config_dir": str(config), "restart_required": True, "previous_environment_preserved": bool(cleanup_warning)}
            if cleanup_warning:
                result["cleanup_warning"] = cleanup_warning
                result["message"] = "新数据目录已启用；旧副本未完全清除：" + cleanup_warning
            return result
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return {"status": "blocked" if isinstance(exc, ComponentBusy) else "failed", "message": str(exc),
                "previous_environment_preserved": not activated, "restart_required": activated}
    finally:
        if stage is not None and stage.exists():
            shutil.rmtree(stage)
        if target_created and not activated and target is not None:
            shutil.rmtree(target)
