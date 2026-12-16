"""Default-name upgrades use only temporary, synthetic application trees."""
from pathlib import Path
import fcntl
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from leap_desktop import paths, storage
from leap_desktop.update_manager import discard_staged_updates


class FixtureInstanceLock:
    """Exercise the injected Qt lock protocol without importing the GUI."""

    def __init__(self, filename):
        self.path = Path(filename)
        self.identity = None

    def setStaleLockTime(self, value):
        assert value == 0

    def tryLock(self, timeout):
        assert timeout == 0
        try:
            with self.path.open("x") as stream:
                stream.write("synthetic instance lock")
            self.identity = self.path.stat().st_ino
            return True
        except FileExistsError:
            return False

    def unlock(self):
        if self.identity is not None and self.path.exists() and self.path.stat().st_ino == self.identity:
            self.path.unlink()
        self.identity = None


class DefaultStorageUpgradeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="Leap default upgrade 中文 ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.user = self.root / "User"
        self.user.mkdir()
        home = mock.patch.object(Path, "home", return_value=self.user)
        home.start()
        self.addCleanup(home.stop)
        environment = mock.patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.support = self.user / "Library/Application Support"
        self.old_home = self.support / paths.LEGACY_DATA_NAME
        self.old_config = self.support / paths.LEGACY_CONFIG_NAME
        self.new_home = self.support / paths.DEFAULT_DATA_NAME
        self.new_config = self.support / paths.DEFAULT_CONFIG_NAME
        self.journal = self.support / ".Project Leap Settings.migration.json"

    def open(self, **kwargs):
        current, lock = storage.open_application_paths(lock_factory=FixtureInstanceLock, **kwargs)
        self.addCleanup(lock.unlock)
        return current, lock

    def legacy(self, custom=None):
        current = paths.AppPaths(custom or self.old_home, config_dir=self.old_config)
        run = current.runs / "saved run"
        run.mkdir()
        records = {
            "request.json": {"source": str(self.root / "external-original.tif"), "workspace": str(run)},
            "job.json": {"results_dir": str(run), "status": "completed"},
            "analysis.json": {"channels": [{"path": "display.bin"}], "source_path": str(self.root / "external-original.tif")},
            "final-rois.zip": "synthetic ROI archive bytes",
        }
        for name, value in records.items():
            (run / name).write_text(json.dumps(value), encoding="utf-8")
        (run / "display.bin").write_bytes(b"synthetic display")
        (run / "internal-link").symlink_to("display.bin")
        (self.old_config / "extra-user-setting.txt").write_bytes(b"preserve unknown configuration files")
        (current.home / "settings.json").write_text('{"language":"en"}')
        self.original_records = {name: (run / name).read_bytes() for name in records}
        self.record_inodes = {name: (run / name).stat().st_ino for name in records}
        self.external = self.root / "external-original.tif"
        self.external.write_bytes(b"synthetic original sentinel")
        return current

    def test_real_qt_lock_survives_upgrade_and_blocks_second_launch(self):
        from PySide6.QtCore import QLockFile
        self.legacy()
        current, first = storage.open_application_paths(lock_factory=QLockFile)
        self.addCleanup(first.unlock)
        self.assertTrue(first.isLocked())
        self.assertEqual(current.config_home, self.new_config)
        with self.assertRaises(storage.ApplicationAlreadyRunning):
            storage.open_application_paths(lock_factory=QLockFile)
        first.unlock()
        reopened, second = storage.open_application_paths(lock_factory=QLockFile)
        self.addCleanup(second.unlock)
        self.assertTrue(second.isLocked())
        self.assertEqual(reopened.home, self.new_home)

    def test_new_install_creates_only_new_names(self):
        current, _lock = self.open()
        self.assertEqual(current.home, self.new_home)
        self.assertEqual(current.config_home, self.new_config)
        self.assertFalse(self.old_home.exists())
        self.assertFalse(self.old_config.exists())
        self.assertFalse(self.journal.exists())

    def test_default_upgrade_preserves_records_inodes_links_and_sparse_storage(self):
        previous = self.legacy()
        sparse = previous.home / "cache/synthetic-sparse.bin"
        with sparse.open("wb") as stream:
            stream.truncate(32 * 1024 * 1024)
        allocation = sparse.stat().st_blocks
        old_data_inode = previous.home.stat().st_ino
        old_config_inode = self.old_config.stat().st_ino
        current, lock = self.open()
        self.assertEqual(current.home, self.new_home)
        self.assertEqual(current.config_home, self.new_config)
        self.assertEqual(current.home.stat().st_ino, old_data_inode)
        self.assertEqual(current.config_home.stat().st_ino, old_config_inode)
        self.assertEqual((current.cache / sparse.name).stat().st_blocks, allocation)
        self.assertFalse(self.old_home.exists())
        self.assertFalse(self.old_config.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(current.previous_homes, (str(self.old_home),))
        for name, value in self.original_records.items():
            migrated = current.runs / "saved run" / name
            self.assertEqual(migrated.read_bytes(), value)
            self.assertEqual(migrated.stat().st_ino, self.record_inodes[name])
        self.assertTrue((current.runs / "saved run/internal-link").is_symlink())
        self.assertEqual((current.config_home / "extra-user-setting.txt").read_bytes(), b"preserve unknown configuration files")
        self.assertEqual(current.resolve_managed_path(previous.runs / "saved run"), current.runs / "saved run")
        self.assertEqual(current.resolve_managed_path(self.external), self.external)
        self.assertEqual(self.external.read_bytes(), b"synthetic original sentinel")
        lock.unlock()
        reopened, _lock = self.open()
        self.assertEqual(reopened.home, current.home)

    def test_old_custom_pointer_keeps_data_at_the_custom_location(self):
        custom = self.root / "custom scientific data"
        previous = self.legacy(custom)
        identity = custom.stat().st_ino
        current, _lock = self.open()
        self.assertEqual(current.home, custom)
        self.assertEqual(custom.stat().st_ino, identity)
        self.assertEqual(current.config_home, self.new_config)
        self.assertEqual(current.previous_homes, ())
        self.assertFalse(self.new_home.exists())
        self.assertEqual(json.loads((custom / "application.json").read_text())["config_dir"], str(self.new_config))
        self.assertFalse(self.old_config.exists())
        self.assertEqual(previous.home, current.home)

    def test_migrated_staging_cleanup_uses_current_root_and_is_idempotent(self):
        self.legacy()
        old_staged = self.old_home / "updates/staged" / ("a" * 32)
        old_staged.mkdir(parents=True)
        plan = {"schema_version": 1, "id": old_staged.name, "staging_dir": str(old_staged)}
        current, _lock = self.open()
        staged = current.home / "updates/staged" / old_staged.name
        retained = {current.home / "keep": b"current data", staged.with_name("b" * 32) / "keep": b"other plan"}
        for path, content in retained.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        retained[self.external] = self.external.read_bytes()
        self.assertFalse(self.old_home.exists())
        for attempt in range(2):
            result = discard_staged_updates(current.home, plan)
            self.assertEqual(result["status"], "discarded", result)
            self.assertFalse(staged.exists())
            self.assertEqual({path: path.read_bytes() for path in retained}, retained)
            if attempt == 0:  # Reoccupation of the old path must not affect an idempotent retry.
                old_staged.mkdir(parents=True)
                (old_staged / "keep").write_bytes(b"new occupant")
                retained[old_staged / "keep"] = b"new occupant"

    def test_migrated_staging_cleanup_rejects_unsafe_aliases(self):
        self.legacy()
        current, _lock = self.open()
        relative = Path("updates/staged") / ("a" * 32)
        old_staged = self.old_home / relative
        plan = {"schema_version": 1, "id": relative.name, "staging_dir": str(old_staged)}
        custom = paths.ensure_app_home(self.root / "custom")
        cases = ((current.home, [], old_staged),
                 (current.home, str(self.old_home), old_staged),
                 (current.home, [str(self.old_home), None], old_staged),
                 (current.home, [str(self.old_home)], old_staged.with_name("b" * 32)),
                 (current.home, [str(self.old_home)], self.old_home / "other/.." / relative),
                 (current.home, [str(self.old_home)], Path(str(self.old_home) + " copy") / relative),
                 (custom, [str(self.old_home)], old_staged))
        for home, history, recorded in cases:
            with self.subTest(home=home, history=history, recorded=recorded):
                staged = home / relative
                staged.mkdir(parents=True, exist_ok=True)
                (staged / "keep").write_bytes(b"protected")
                marker_path = home / "application.json"
                paths.write_json(marker_path, {**json.loads(marker_path.read_text()), "previous_data_dirs": history})
                result = discard_staged_updates(home, dict(plan, staging_dir=str(recorded)))
                self.assertEqual(result["status"], "failed", result)
                self.assertEqual((staged / "keep").read_bytes(), b"protected")
        staged = current.home / relative
        protected = staged.with_name(staged.name + "-retained")
        staged.rename(protected)
        staged.symlink_to(protected, target_is_directory=True)
        result = discard_staged_updates(current.home, plan)
        self.assertEqual(result["status"], "failed", result)
        self.assertTrue(staged.is_symlink())
        self.assertEqual((protected / "keep").read_bytes(), b"protected")
        self.assertFalse(self.old_home.exists())

    def test_explicit_isolated_location_does_not_upgrade_default_installation(self):
        self.legacy()
        current, _lock = self.open(data_dir=self.root / "isolated data")
        self.assertTrue(current.is_isolated)
        self.assertTrue(self.old_home.exists())
        self.assertTrue(self.old_config.exists())
        self.assertFalse(self.new_config.exists())

    def test_explicit_legacy_configuration_is_redirected_after_upgrade(self):
        self.legacy()
        current, lock = self.open(config_dir=self.old_config)
        self.assertEqual(current.config_home, self.new_config)
        lock.unlock()
        current, _lock = self.open(config_dir=self.old_config)
        self.assertEqual(current.config_home, self.new_config)
        self.assertFalse(self.old_config.exists())

    def test_active_old_application_blocks_before_any_migration(self):
        self.legacy()
        lock = FixtureInstanceLock(str(self.old_config / "application.lock"))
        self.assertTrue(lock.tryLock(0))
        self.addCleanup(lock.unlock)
        with self.assertRaises(storage.ApplicationAlreadyRunning):
            self.open()
        self.assertTrue(self.old_home.exists())
        self.assertTrue(self.old_config.exists())
        self.assertFalse(self.new_home.exists())
        self.assertFalse(self.new_config.exists())
        self.assertFalse(self.journal.exists())

    def test_maintenance_and_legacy_worker_locks_block_upgrade(self):
        self.legacy()
        for lock_file in (self.old_config / "maintenance.lock", self.old_home / "components/project-leap-2d/component.lock"):
            lock_file.parent.mkdir(parents=True, exist_ok=True)
            with self.subTest(lock=lock_file), lock_file.open("a") as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(storage.ApplicationAlreadyRunning):
                    self.open()
                self.assertTrue(self.old_home.exists())
                self.assertFalse(self.journal.exists())

    def test_new_data_conflict_is_not_merged_or_replaced(self):
        self.legacy()
        self.new_home.mkdir()
        sentinel = self.new_home / "unknown-user-data"
        sentinel.write_bytes(b"do not touch")
        with self.assertRaises(ValueError):
            self.open()
        self.assertEqual(sentinel.read_bytes(), b"do not touch")
        self.assertTrue(self.old_home.exists())
        self.assertFalse(self.journal.exists())

    def test_new_configuration_conflict_is_not_merged(self):
        self.legacy()
        paths.ensure_config_home(self.new_config)
        with self.assertRaises(ValueError):
            self.open()
        self.assertTrue(self.old_config.exists())
        self.assertTrue(self.new_config.exists())
        self.assertFalse(self.journal.exists())

    def test_unowned_legacy_config_is_not_adopted(self):
        self.old_config.mkdir(parents=True)
        sentinel = self.old_config / "user-file"
        sentinel.write_text("leave unchanged")
        with self.assertRaises(ValueError):
            self.open()
        self.assertEqual(sentinel.read_text(), "leave unchanged")
        self.assertFalse(self.new_config.exists())

    def test_missing_custom_data_is_not_replaced_with_a_new_default(self):
        current = self.legacy(self.root / "custom data")
        current.home.rename(self.root / "temporarily disconnected data")
        with self.assertRaises(ValueError):
            self.open()
        self.assertFalse(current.home.exists())
        self.assertFalse(self.new_home.exists())
        self.assertFalse(self.new_config.exists())

    def test_links_that_would_break_relocation_are_rejected_without_touching_targets(self):
        self.legacy()
        link = self.old_home / "external-link"
        link.symlink_to(self.external)
        with self.assertRaises(ValueError):
            self.open()
        self.assertTrue(self.old_home.exists())
        self.assertFalse(self.new_home.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.external.read_bytes(), b"synthetic original sentinel")

    def test_active_current_instance_is_rejected_before_metadata_changes(self):
        current, _lock = self.open()
        marker = current.home / "application.json"
        before = marker.stat().st_mtime_ns
        with self.assertRaises(storage.ApplicationAlreadyRunning):
            self.open()
        self.assertEqual(marker.stat().st_mtime_ns, before)

    def test_interruption_after_each_rename_can_resume_without_rewriting_records(self):
        for failing_name in (paths.DEFAULT_DATA_NAME, paths.DEFAULT_CONFIG_NAME):
            with self.subTest(rename=failing_name):
                self.legacy()
                real_rename = storage._rename_directory_exclusive
                def interrupted(source, target):
                    real_rename(source, target)
                    if target.name == failing_name:
                        raise OSError("synthetic interruption after atomic rename")
                with mock.patch.object(storage, "_rename_directory_exclusive", side_effect=interrupted):
                    with self.assertRaises(OSError):
                        self.open()
                self.assertTrue(self.journal.exists())
                current, lock = self.open()
                self.assertFalse(self.journal.exists())
                for name, value in self.original_records.items():
                    self.assertEqual((current.runs / "saved run" / name).read_bytes(), value)
                lock.unlock()
                # Return only this disposable fixture to its initial old layout.
                import shutil
                shutil.rmtree(self.new_home)
                shutil.rmtree(self.new_config)

    def test_pointer_write_failure_is_recoverable(self):
        self.legacy()
        real_write = storage.write_json
        def interrupted(path, value):
            if Path(path).name == "storage.json":
                raise OSError("synthetic pointer interruption")
            return real_write(path, value)
        with mock.patch.object(storage, "write_json", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.open()
        current, _lock = self.open()
        self.assertEqual(current.home, self.new_home)
        self.assertFalse(self.journal.exists())

    def test_recovery_rejects_replaced_directory_identity(self):
        self.legacy()
        real_rename = storage._rename_directory_exclusive
        def interrupted(source, target):
            real_rename(source, target)
            raise OSError("synthetic interruption")
        with mock.patch.object(storage, "_rename_directory_exclusive", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.open()
        displaced = self.root / "retained migrated data"
        self.new_home.rename(displaced)
        self.new_home.mkdir()
        with self.assertRaises(ValueError):
            self.open()
        self.assertTrue((displaced / "runs/saved run/job.json").is_file())
        self.assertTrue(self.journal.exists())

    def test_no_replace_rename_preserves_an_existing_destination(self):
        source, destination = self.root / "source", self.root / "destination"
        source.mkdir()
        destination.mkdir()
        with self.assertRaises(OSError):
            storage._rename_directory_exclusive(source, destination)
        self.assertTrue(source.is_dir())
        self.assertTrue(destination.is_dir())


if __name__ == "__main__":
    unittest.main()
