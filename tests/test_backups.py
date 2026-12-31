from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from cjd_panel.backups import (BackupManager, DEFAULT, POLICY, STAMP, copies,
                               prune_update_backups, read_policy)
from cjd_panel.store import Store


class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.store = Store(self.directory / 'cjd.sqlite3')
        self.addCleanup(self.store.close)
        self.worker = Mock()
        self.worker.snapshot.return_value = {'state': 0}
        self.manager = BackupManager(self.store, self.worker, None)
        self.now = datetime(2026, 12, 12, 8, 30, tzinfo=timezone.utc)

    def update_copies(self, count):
        files = []
        for i in range(count):
            stamp = (self.now + timedelta(days=i)).strftime(STAMP)
            files.append(self.directory / f'cjd.pre-update-{stamp}.bak')
            self.store.backup(files[-1])
        return files

    def test_default_does_not_copy_or_remove_files(self):
        files = self.update_copies(5)
        self.manager.run_due(self.now)
        prune_update_backups(self.directory, files[-1])
        self.assertEqual(self.manager.stats()['policy'], DEFAULT)
        self.assertFalse((self.directory / POLICY).exists())
        self.assertEqual(len(copies(self.directory, 'updates')), 5)
        self.assertFalse(copies(self.directory, 'periodic'))

    def test_weekly_across_restart_and_opt_in_retention(self):
        self.manager.save(dict(days=7, keep=0, updates=0))
        self.manager.run_due(self.now)
        manager = BackupManager(self.store, self.worker, None)
        manager.run_due(self.now + timedelta(days=6, hours=23))
        self.assertEqual(len(copies(self.directory, 'periodic')), 1)
        for i in range(1, 4):
            manager.run_due(self.now + timedelta(weeks=i))
        self.assertEqual(len(copies(self.directory, 'periodic')), 4)
        manager.save(dict(days=7, keep=3, updates=0))
        self.assertEqual(len(copies(self.directory, 'periodic')), 4)
        manager.run_due(self.now + timedelta(weeks=4))
        files = copies(self.directory, 'periodic')
        self.assertEqual(len(files), 3)
        self.assertEqual(files[-1].stat().st_mode & 0o777, 0o600)
        self.assertEqual(manager.stats()['latest'], (self.now + timedelta(weeks=4)).isoformat())

    def test_only_verified_latest_update_can_prune_its_group(self):
        files = self.update_copies(5)
        self.manager.save(dict(days=1, keep=3, updates=3))
        self.manager.run_due(self.now)
        keep = ['cjd.pre-restore-'+'1'*32+'.sqlite3', 'cjd.sqlite3.pre-schema-1.bak',
                'cjd.pre-install-20261201T143222000123Z.bak', 'cjd.pre-service-20261201T143222Z.bak',
                'cjd.pre-update-20261233T083000000000Z.bak', 'manual.bak']
        for name in keep:
            (self.directory / name).touch()
        link = self.directory / 'cjd.pre-update-20251010T000000000000Z.bak'
        link.symlink_to(self.store.path)
        prune_update_backups(self.directory, files[2])
        self.assertEqual(len(copies(self.directory, 'updates')), 5)
        prune_update_backups(self.directory, files[-1])
        self.assertEqual(copies(self.directory, 'updates'), files[-3:][::-1])
        self.assertTrue(link.is_symlink())
        self.assertTrue(all((self.directory / name).exists() for name in keep))
        self.assertEqual(len(copies(self.directory, 'periodic')), 1)
        self.assertEqual(self.manager.stats()['other']['count'], 4)

    def test_damaged_backup_or_invalid_policy_never_prunes(self):
        files = self.update_copies(5)
        self.manager.save(dict(days=0, keep=0, updates=3))
        files[-1].write_bytes(b'bad backup')
        with self.assertRaises((sqlite3.Error, ValueError)):
            prune_update_backups(self.directory, files[-1])
        (self.directory / POLICY).write_text('{"updates": -1}')
        with self.assertRaises(ValueError):
            read_policy(self.directory)
        self.assertEqual(len(copies(self.directory, 'updates')), 5)

    def test_low_disk_or_verification_failure_keeps_previous_files(self):
        self.manager.save(dict(days=1, keep=3, updates=0))
        for i in range(3):
            self.manager.run_due(self.now + timedelta(days=i))
        before = copies(self.directory, 'periodic')
        due = self.now + timedelta(days=3)
        with patch('cjd_panel.backups.shutil.disk_usage', return_value=Mock(free=0)):
            with self.assertRaises(OSError):
                self.manager.run_due(due)
        with patch('cjd_panel.backups.verify', side_effect=ValueError):
            with self.assertRaises(ValueError):
                self.manager.run_due(due)
        self.assertEqual(copies(self.directory, 'periodic'), before)
        self.assertFalse(list(self.directory.glob('.copy-*')))

    def test_deferred_when_busy_or_schedule_still_persisted(self):
        self.manager.save(dict(days=1, keep=3, updates=0))
        for state in [{'state':1}, {'state':2}, {'active_firing':'a'}, {'finish_pending':True},
                      {'scheduled_start':{'memory':1}}, {'update_pending':True}]:
            self.worker.snapshot.return_value = state
            self.manager.run_due(self.now)
        self.worker.snapshot.return_value = {'online':False}
        with patch.object(self.store, 'update_clear', return_value=False):
            self.manager.run_due(self.now)
        self.assertFalse(copies(self.directory, 'periodic'))
        self.manager.run_due(self.now)
        self.assertEqual(len(copies(self.directory, 'periodic')), 1)

    def test_clock_rollback_keeps_future_backup_without_blocking_new_copies(self):
        self.manager.save(dict(days=1, keep=3, updates=0))
        future = self.now + timedelta(days=30)
        self.manager.run_due(future)
        future_copy = copies(self.directory, 'periodic')[0]
        self.manager.run_due(self.now)
        self.manager.run_due(self.now + timedelta(hours=12))
        self.assertEqual(len(copies(self.directory, 'periodic')), 2)
        self.manager.run_due(self.now + timedelta(days=1))
        self.assertEqual(len(copies(self.directory, 'periodic')), 3)
        self.assertTrue(future_copy.exists())
