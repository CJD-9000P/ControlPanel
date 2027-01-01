from contextlib import closing
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from cjd_panel.modbus import SimulatedRTU, CommunicationError
from test_scheduled_reconnection import MemoryProgrammer
from cjd_panel.store import Store
from cjd_panel.worker import Worker
from cjd_panel.updater import ProgramUpdater, download_archive
from scripts import apply_update


class DownloadTests(unittest.TestCase):
    def test_interrupted_and_short_downloads_restart_from_zero(self):
        interrupted = Mock(headers={})
        interrupted.read1.side_effect = [b'partial', IncompleteRead(b'')]
        interrupted.__enter__ = Mock(return_value=interrupted)
        interrupted.__exit__ = Mock(return_value=False)
        short = BytesIO(b'short')
        short.headers = {'Content-Length': '10'}
        complete = BytesIO(b'complete')
        complete.headers = {'Content-Length': '8'}

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'release.tar.gz'
            with patch('cjd_panel.updater.urllib.request.urlopen',
                       side_effect=[interrupted, short, complete]) as request:
                download_archive('1.2.3', target)
            self.assertEqual(target.read_bytes(), b'complete')
            self.assertEqual(request.call_count, 3)

    def test_repeated_interruptions_report_readable_error(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'release.tar.gz'
            with patch('cjd_panel.updater.urllib.request.urlopen',
                       side_effect=IncompleteRead(b'')) as request:
                with self.assertRaisesRegex(RuntimeError, 'La descarga de la actualización se interrumpió'):
                    download_archive('1.2.3', target)
            self.assertEqual(request.call_count, 3)

    def test_wrapped_connection_timeout_retries_but_missing_release_does_not(self):
        complete = BytesIO(b'complete')
        complete.headers = {}
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'release.tar.gz'
            with patch('cjd_panel.updater.urllib.request.urlopen',
                       side_effect=[URLError(TimeoutError()), complete]) as request:
                download_archive('1.2.3', target)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(target.read_bytes(), b'complete')
            missing = HTTPError('https://example.invalid', 404, 'Not Found', {}, None)
            with patch('cjd_panel.updater.urllib.request.urlopen', side_effect=missing) as request:
                with self.assertRaises(HTTPError):
                    download_archive('1.2.3', target)
                request.assert_called_once()


class UpdateWorkerTests(unittest.TestCase):
    def test_snapshot_reports_available_version_during_firing(self):
        with tempfile.TemporaryDirectory() as folder:
            updater = ProgramUpdater(None, Path(folder), 8080, SimpleNamespace())
            updater.version = '1.0.0'
            updater.next_check = time.monotonic() + 300
            state = {'update_idle': False, 'update_pending': False, 'communication_status': 'online'}
            snapshot = updater.snapshot(state)
            self.assertEqual(snapshot['available_version'], '1.0.0')
            self.assertIsNone(snapshot['version'])

    def test_explicit_check_refreshes_cached_version_and_respects_idle(self):
        idle = False
        worker = SimpleNamespace(snapshot=lambda **_: {'update_idle': idle}, store=Mock())
        updater = ProgramUpdater(None, None, 8080, worker)
        updater.version = '0.7.49'
        with patch('cjd_panel.updater.published_version', return_value='0.7.50') as published:
            self.assertEqual(updater.check_now(), {'version': '0.7.50', 'update_idle': False})
            published.assert_called_once_with(fresh=True)
            idle = True
            self.assertEqual(updater.check_now(), {'version': '0.7.50', 'update_idle': True})
            published.assert_called_once()
            worker.store.record_available_update.assert_called_once_with('0.7.50')

    def test_detected_version_is_logged_once_even_after_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / 'cjd.sqlite3')
            worker = SimpleNamespace(snapshot=lambda **_: {'update_idle': False}, store=store)
            try:
                with patch('cjd_panel.updater.published_version', return_value='1.2.3'):
                    for _ in range(2):
                        ProgramUpdater(None, None, 8080, worker).check_now()
                events = store.events()
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]['message'], 'Nueva versión del panel disponible: 1.2.3.')
            finally:
                store.close()

    def test_update_requires_idle_and_blocks_new_starts(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / 'cjd.sqlite3')
            adapter = SimulatedRTU()
            worker = Worker(adapter, store, interval=0.1)
            worker.start()
            try:
                worker.submit('read').result(3)
                self.assertTrue(worker.snapshot()['update_idle'])
                worker.submit('run', {'memory': 1}).result(3)
                self.assertFalse(worker.snapshot()['update_idle'])
                launches = []
                request = {'launch': lambda: launches.append(True)}
                with self.assertRaises(ValueError):
                    worker.submit('prepare_update', request).result(3)
                worker.submit('pause').result(3)
                self.assertFalse(worker.snapshot()['update_idle'])
                worker.submit('stop').result(3)
                worker.submit('prepare_update', request).result(3)
                self.assertEqual(launches, [True])
                self.assertTrue(worker.snapshot()['update_pending'])
                with self.assertRaisesRegex(ValueError, 'Actualización'):
                    worker.submit('run', {'memory': 1}).result(3)
            finally:
                worker.close()
                store.close()


class OfflineUpdateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = Store(self.root/'cjd.sqlite3')
        self.addCleanup(self.db.close)
        self.device = MemoryProgrammer()
        self.device.port = 'usb-test'
        self.worker = self.start_worker()
        self.worker.submit('read').result(3)
        self.updater = ProgramUpdater(self.root, self.root, 8080, self.worker)
        self.enterContext(patch('cjd_panel.updater.published_version', return_value='1.0.0'))

    def start_worker(self):
        worker = Worker(self.device, self.db, interval=5)
        worker.start()
        self.addCleanup(worker.close)
        return worker

    def disconnect(self, worker=None):
        self.device.connected = False
        worker = worker or self.worker
        with self.assertRaises(CommunicationError):
            worker.submit('read').result(3)
        return worker.offline_update_offer()

    def test_confirmed_offline_launch_is_manual_only(self):
        offer = self.disconnect()
        self.assertFalse(self.worker.snapshot()['update_idle'])
        self.assertEqual(self.updater.check_now(), {'version':'1.0.0', 'update_idle':False, 'offline_update':offer})
        self.assertEqual(self.updater.snapshot(self.worker.snapshot())['offline_update'], offer)
        with self.assertRaises(ValueError):
            self.updater.start('1.0.0')
        with self.assertRaises(ValueError):
            self.updater.start('1.0.0', offline_id='f'*32)
        launch = Mock()
        with self.assertRaises(ValueError):
            self.worker.submit('restore_backup', {'restore':launch}).result(3)
        with self.assertRaises(ValueError):
            self.worker.submit('prepare_update', {'launch':launch}).result(3)
        launch.assert_not_called()
        self.worker.submit('prepare_update', {'launch':launch, 'offline_id':offer['id']}).result(3)
        launch.assert_called_once()
        self.assertTrue(self.worker.snapshot()['update_pending'])
        self.assertNotIn('offline_update', self.updater.check_now())
        self.assertFalse(self.device.writes)

    def test_unavailable_if_database_has_open_firing_or_schedule(self):
        offer = self.disconnect()
        self.db.save_start(('physical','other'), {'id':'pending'})
        self.assertNotIn('offline_update', self.updater.check_now())
        self.db.save_start(('physical','other'), None)
        self.db.start('Abierta', 1, self.worker.memories[1], 'app')
        self.assertNotIn('offline_update', self.updater.check_now())
        with self.assertRaises(ValueError):
            self.worker.check_update(offer['id'])

    def test_active_paused_pending_finish_and_simulator_are_excluded(self):
        for state in (1, 2):
            self.device.connected = True
            self.device.registers[0xCA] = state
            self.worker.submit('read').result(3)
            self.assertIsNone(self.disconnect())
        self.worker.close()
        self.device.connected = True
        self.device.registers[0xCA] = 0
        worker = self.start_worker()
        worker.submit('read').result(3)
        worker.completed_firing = {'id':'pending'}
        self.assertIsNone(self.disconnect(worker))
        worker.close()
        self.device.mode = 'simulator'
        self.device.connected = True
        sim = self.start_worker()
        sim.submit('read').result(3)
        self.assertIsNone(self.disconnect(sim))

    def test_reconnect_during_download_then_another_outage_requires_new_consent(self):
        first = self.disconnect()
        self.device.connected = True
        self.device.registers[0xCA] = 1
        launch = Mock()
        with self.assertRaises(ValueError):
            self.worker.submit('prepare_update', {'offline_id':first['id'], 'launch':launch}).result(3)
        launch.assert_not_called()
        self.assertIsNotNone(self.worker.active)
        self.device.registers[0xCA] = 0
        self.worker.submit('read').result(3)
        self.assertNotEqual(first['id'], self.disconnect()['id'])
        with self.assertRaises(ValueError):
            self.worker.check_update(first['id'])

    def test_offline_restart_retains_only_observation_for_same_port(self):
        first = self.disconnect()
        self.worker.close()
        other = self.start_worker()
        second = self.disconnect(other)
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(first['stopped_at'], second['stopped_at'])
        self.assertFalse(other.snapshot()['online'])
        other.close()
        self.device.port='usb-different'
        self.assertIsNone(self.disconnect(self.start_worker()))

    def test_partial_reconnect_or_uncertain_run_invalidates_stop(self):
        first = self.disconnect()
        self.device.connected = True
        self.device.on_memory_read = lambda: setattr(self.device,'connected',False)
        launch = Mock()
        with self.assertRaises(ValueError):
            self.worker.submit('prepare_update', {'offline_id':first['id'], 'launch':launch}).result(3)
        launch.assert_not_called()
        self.assertIsNone(self.worker.offline_update_offer())
        self.device.connected = True
        self.worker.submit('read').result(3)
        write = self.device.write
        def drop_after_run(address, values):
            write(address, values)
            if address == 0xC4:
                self.device.connected = False
        with patch.object(self.device, 'write', side_effect=drop_after_run):
            with self.assertRaises(CommunicationError):
                self.worker.submit('run', {'memory':1}).result(3)
        self.assertIn((0xC4, [1]), self.device.writes)
        self.assertIsNone(self.worker.offline_update_offer())


class InitialUpdateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(closing(Store(self.root/'cjd.sqlite3')))
        self.device = MemoryProgrammer()
        self.device.port = str(self.root/'missing-usb')
        self.device.connection_issue = 'usb_missing'
        self.device.connected = False
        self.enterContext(patch('cjd_panel.updater.published_version', return_value='1.0.0'))

    def start_worker(self):
        worker = Worker(self.device, self.db, interval=5)
        worker.start()
        self.addCleanup(worker.close)
        return worker

    def read_offline(self, worker):
        with self.assertRaises(CommunicationError):
            worker.submit('read').result(3)

    def test_initial_offer_requires_explicit_confirmation(self):
        worker = self.start_worker()
        self.read_offline(worker)
        updater = ProgramUpdater(self.root, self.root, 8080, worker)
        offer = updater.check_now()['unconnected_update']
        self.assertEqual(offer.get('kind'), 'unconnected')
        self.assertNotIn('stopped_at', offer)
        self.assertNotIn('offline_update', updater.check_now())
        launch = Mock()
        with self.assertRaises(ValueError):
            worker.submit('prepare_update', {'launch': launch}).result(3)
        worker.submit('prepare_update', {'launch': launch, 'offline_id': offer['id']}).result(3)
        launch.assert_called_once()
        self.assertFalse(self.device.writes)

    def test_connection_or_programming_invalidates_initial_offer(self):
        worker = self.start_worker()
        self.read_offline(worker)
        first = worker.offline_update_offer()
        Path(self.device.port).touch()
        with self.assertRaises(ValueError):
            worker.check_update(first['id'])
        Path(self.device.port).unlink()
        second = worker.offline_update_offer()
        self.assertNotEqual(first['id'], second['id'])
        launch = Mock()
        self.device.connected = True
        with self.assertRaises(ValueError):
            worker.submit('prepare_update', {'launch': launch, 'offline_id': second['id']}).result(3)
        launch.assert_not_called()
        self.assertTrue(self.db.has_physical_reference())
        worker.close()
        self.device.connected = False
        self.device.port = str(self.root/'another-usb')
        restarted = self.start_worker()
        self.read_offline(restarted)
        self.assertIsNone(restarted.offline_update_offer())

    def test_no_initial_offer_without_usb_diagnosis_or_with_open_firing(self):
        self.device.connection_issue = 'no_response'
        worker = self.start_worker()
        self.read_offline(worker)
        self.assertIsNone(worker.offline_update_offer())
        self.device.connection_issue = 'usb_missing'
        self.read_offline(worker)
        self.assertIsNotNone(worker.offline_update_offer())
        with patch.object(self.db, 'update_clear', return_value=False):
            self.assertIsNone(worker.offline_update_offer())


class ApplyUpdateTests(unittest.TestCase):
    def test_failed_pre_update_backup_leaves_no_copy_or_empty_active_database(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaises(sqlite3.OperationalError):
            apply_update.backup_before_update(root)
        self.assertEqual(list(root.iterdir()), [])

        with closing(sqlite3.connect(root / 'cjd.sqlite3')) as active:
            active.execute('CREATE TABLE curves (name TEXT)')
        connection = Mock()
        connection.backup.side_effect = sqlite3.OperationalError('copia interrumpida')
        connect = sqlite3.connect
        with patch.object(apply_update.sqlite3, 'connect',
                          side_effect=lambda *args, **kwargs: connection if kwargs.get('uri') else connect(*args, **kwargs)):
            with self.assertRaisesRegex(sqlite3.OperationalError, 'copia interrumpida'):
                apply_update.backup_before_update(root)
        self.assertEqual(list(root.iterdir()), [root / 'cjd.sqlite3'])

    def test_health_check_uses_configured_address(self):
        for host, address in (('100.117.54.73', '100.117.54.73'), ('0.0.0.0', '127.0.0.1')):
            with self.subTest(host=host), patch.object(apply_update.urllib.request, 'build_opener') as build:
                opener = build.return_value
                response = Mock()
                response.__enter__ = Mock(return_value=BytesIO(b'{"status":"ok","version":"0.7.77"}'))
                response.__exit__ = Mock(return_value=False)
                opener.open.return_value = response
                apply_update.wait_for_version(8080, '0.7.77', host)
                opener.open.assert_called_once_with(f'http://{address}:8080/healthz', timeout=2)

    def test_restart_failure_restores_sources_and_preserves_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workspace = root / '.cjd-update'
            prepared = workspace / 'prepared'
            prepared.mkdir(parents=True)
            data = root / 'data'
            data.mkdir()
            settings = root / '.panel.json'
            settings.write_text('private')
            (root / 'program.py').write_text('old')
            (prepared / 'program.py').write_text('new')
            (prepared / 'new.py').write_text('added')
            db = sqlite3.connect(data / 'cjd.sqlite3')
            db.execute('CREATE TABLE curves (name TEXT)')
            db.execute("INSERT INTO curves VALUES ('Test curve')")
            db.commit()
            db.close()
            with (
                patch.object(apply_update, 'systemctl', side_effect=[str(root), '', '', '', subprocess.CalledProcessError(1, 'reset-failed'), '']) as service,
                patch.object(apply_update, 'wait_for_version', side_effect=RuntimeError('health failure')),
                self.assertRaisesRegex(RuntimeError, 'health failure'),
            ):
                apply_update.apply(root, data, 8081, '0.7.11', workspace, service='cjd-panel-taller.service')
            self.assertEqual([call.args[0] for call in service.call_args_list],
                             ['show', 'stop', 'start', 'stop', 'reset-failed', 'start'])
            self.assertTrue(all(call.args[1] == 'cjd-panel-taller.service' for call in service.call_args_list))
            self.assertEqual((root / 'program.py').read_text(), 'old')
            self.assertFalse((root / 'new.py').exists())
            self.assertEqual(settings.read_text(), 'private')
            backup, = data.glob('cjd.pre-update-*.bak')
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
            db = sqlite3.connect(backup)
            self.assertEqual(db.execute('SELECT name FROM curves').fetchone(), ('Test curve',))
            db.close()
