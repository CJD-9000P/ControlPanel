from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, current_thread
import unittest
from unittest.mock import patch

from cjd_panel.modbus import CommunicationError, MEMORIES
from cjd_panel.store import Store
from cjd_panel.worker import Worker
from test_scheduled_reconnection import MemoryProgrammer


class WorkerPreflightTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.store = self.enterContext(closing(Store(directory / 'panel.sqlite3')))
        self.adapter = MemoryProgrammer()
        self.worker = Worker(self.adapter, self.store, interval=60)

    def test_bad_schedule_time_never_reads_modbus(self):
        self.worker.action_permit = object()
        data = {'memory': 2, 'mode_generation': self.worker.generation,
                '_permit': self.worker.action_permit}
        for operation in ('schedule_start', 'reschedule_start'):
            for value in ('invalid', '2035-01-01T22:00:00', '2000-01-01T22:00:00+00:00', None):
                with self.subTest(operation=operation, value=value), patch.object(self.adapter, 'read') as read:
                    with self.assertRaisesRegex(ValueError, 'fecha y hora'):
                        self.worker._execute(operation, {**data, 'start_at': value})
                    read.assert_not_called()
        self.assertEqual(self.adapter.writes, [])

    def test_invalid_program_cannot_change_selection(self):
        for segment in range(20):
            self.adapter.registers[MEMORIES[2] + segment * 2 + 1] = 0
        with self.assertRaises(ValueError):
            self.worker._execute('run', {'memory': 2})
        self.assertEqual(self.adapter.registers[0xA0], 1)
        self.assertEqual(self.adapter.writes, [])

    def test_changed_expected_memory_cannot_change_selection(self):
        self.worker._poll()
        expected = self.worker.memories[2]
        self.adapter.registers[MEMORIES[2] + 2] += 5
        with self.assertRaisesRegex(ValueError, 'memoria de destino cambió'):
            self.worker._execute('run', {'memory': 2, 'expected_memory': expected})
        self.assertEqual(self.adapter.writes, [])

    def test_decimal_scale_and_active_controller_still_block_selection(self):
        self.adapter.registers[0xA3] = 1
        with self.assertRaises(CommunicationError):
            self.worker._execute('run', {'memory': 2})
        self.adapter.registers[0xA3] = 0
        self.adapter.registers[0xCA] = 1
        with self.assertRaisesRegex(ValueError, 'PARADO'):
            self.worker._execute('run', {'memory': 2})
        self.assertEqual(self.adapter.writes, [])

    def test_stale_consumption_preserves_the_replacement(self):
        start = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        self.worker._execute('schedule_start', {'memory': 2, 'start_at': start})
        old = self.worker.scheduled
        self.worker._execute('reschedule_start', {'schedule_id': old['id'], 'start_at': start})
        new = self.worker.scheduled
        self.assertFalse(self.worker._consume_start(old, 'attempting'))
        self.assertIs(self.worker.scheduled, new)
        with self.store.lock:
            row = self.store.db.execute('SELECT payload FROM scheduled_starts').fetchone()
        self.assertIn(new['id'], row[0])
        self.assertTrue(self.worker._consume_start(new, 'cancelled'))
        self.assertFalse(self.worker._consume_start(new, 'cancelled'))

    def test_schedule_and_queued_cancel_publish_only_after_sqlite_commits(self):
        saving, release_save = Event(), Event()
        cancelling, release_cancel = Event(), Event()
        save_start = self.store.save_start
        consume_start = self.store.consume_start

        def delayed_save(*args):
            with self.store.lock:
                saving.set()
                self.assertTrue(release_save.wait(5))
                save_start(*args)

        def delayed_cancel(*args):
            with self.store.lock:
                cancelling.set()
                self.assertTrue(release_cancel.wait(5))
                consume_start(*args)

        start = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with patch.object(self.store, 'save_start', side_effect=delayed_save), \
                patch.object(self.store, 'consume_start', side_effect=delayed_cancel), ThreadPoolExecutor(1) as pool:
            self.worker.start()
            try:
                request = self.worker.submit('schedule_start', {'memory': 2, 'start_at': start})
                self.assertTrue(saving.wait(2))
                cancel = self.worker.submit('cancel_start')
                snapshot = pool.submit(self.worker.snapshot, compact=True).result(2)
                self.assertIsNone(snapshot['scheduled_start'])
                self.assertFalse(cancel.done())
                release_save.set()
                schedule = request.result(2)['state']['scheduled_start']
                self.assertEqual(schedule['memory'], 2)

                self.assertTrue(cancelling.wait(2))
                snapshot = pool.submit(self.worker.snapshot, compact=True).result(2)
                self.assertEqual(snapshot['scheduled_start']['id'], schedule['id'])
                release_cancel.set()
                self.assertIsNone(cancel.result(2)['state']['scheduled_start'])
            finally:
                release_save.set()
                release_cancel.set()
                self.worker.close()
        self.assertEqual(self.store.recover_starts(datetime.now(timezone.utc).timestamp()), {})
        self.assertEqual([(row['id'], row['result']) for row in self.store.start_results()],
                         [(schedule['id'], 'cancelled')])
        self.assertEqual(self.adapter.writes, [])

    def test_full_snapshot_uses_the_captured_source_without_holding_state_lock(self):
        source = self.worker._memory_source()
        reading, release = Event(), Event()

        def read_proposals(captured_source):
            self.assertEqual(captured_source, source)
            with self.store.lock:
                reading.set()
                self.assertTrue(release.wait(5))
            return []

        def change_origin():
            with self.worker.lock:
                self.worker.mode = 'simulator'
                self.worker.generation += 1
            return self.worker.snapshot(compact=True)

        with patch.object(self.store, 'memory_proposals', side_effect=read_proposals), \
                patch.object(self.store, 'configuration_notice', return_value=None) as notice, \
                patch.object(self.store, 'memory_observations', return_value=[]) as observations, \
                ThreadPoolExecutor(2) as pool:
            full = pool.submit(self.worker.snapshot)
            try:
                self.assertTrue(reading.wait(2))
                current = pool.submit(change_origin).result(2)
                self.assertEqual(current['mode_generation'], 1)
            finally:
                release.set()
            snapshot = full.result(2)
        self.assertEqual(snapshot['mode_generation'], 0)
        self.assertEqual(snapshot['memory_source'], source)
        notice.assert_called_once_with(source)
        observations.assert_called_once_with(source)

    def test_shutdown_interrupts_control_confirmation_without_replaying_write(self):
        read = self.adapter.read

        def read_without_confirmation(address, count=1):
            if self.adapter.writes:
                self.worker.stop_event.set()
                return [0]
            return read(address, count)

        with patch.object(self.adapter, 'read', side_effect=read_without_confirmation) as reads:
            with self.assertRaisesRegex(CommunicationError, 'Servicio detenido antes de confirmar CAH'):
                self.worker._control('run')
        self.assertEqual(reads.call_count, 2)
        self.assertEqual(self.adapter.writes, [(0xC4, [1])])

    def test_offline_snapshot_is_consistent_when_event_is_recorded(self):
        self.worker._poll()
        states = []
        with patch.object(self.store, 'event', side_effect=lambda *args: states.append(self.worker.snapshot(compact=True))):
            self.worker._offline(CommunicationError('offline'))
            self.worker._offline(CommunicationError('offline'))
        self.assertEqual(len(states), 1)
        self.assertFalse(states[0]['online'])
        self.assertEqual(states[0]['communication_status'], 'offline')

    def test_queue_accounts_for_cancelled_successful_and_drained_entries(self):
        cancelled = self.worker.submit('read')
        self.assertTrue(cancelled.cancel())
        completed = self.worker.submit('read')
        self.worker.start()
        try:
            self.assertTrue(completed.result(3)['online'])
        finally:
            self.worker.close()
        self.assertEqual(self.worker.queue.unfinished_tasks, 0)

        stopped = Worker(self.adapter, self.store)
        abandoned = stopped.submit('read')
        stopped.stop_event.set()
        stopped.start()
        stopped.close()
        with self.assertRaisesRegex(RuntimeError, 'Servicio detenido'):
            abandoned.result(3)
        self.assertEqual(stopped.queue.unfinished_tasks, 0)

    def test_close_drains_full_queue_after_inflight_read_and_worker_closes_port(self):
        reading, release = Event(), Event()
        read = self.adapter.read
        close_threads = []

        def delayed_read(*args):
            reading.set()
            self.assertTrue(release.wait(5))
            return read(*args)

        with patch.object(self.adapter, 'read', side_effect=delayed_read), \
                patch.object(self.adapter, 'close', side_effect=lambda: close_threads.append(current_thread())), \
                ThreadPoolExecutor(1) as pool:
            self.worker.start()
            try:
                self.assertTrue(reading.wait(2))
                pending = [self.worker.submit('read') for _ in range(self.worker.queue.maxsize)]
                self.assertTrue(pending[0].cancel())
                with self.assertRaisesRegex(ValueError, 'demasiadas órdenes pendientes'):
                    self.worker.submit('read')
                closing = pool.submit(self.worker.close)
                self.assertTrue(self.worker.stop_event.wait(2))
                self.assertFalse(closing.done())
                self.assertEqual(close_threads, [])
                with self.assertRaisesRegex(ValueError, 'Servicio detenido'):
                    self.worker.submit('read')
            finally:
                release.set()
                self.worker.close()
            closing.result(2)
        self.assertTrue(pending[0].cancelled())
        for request in pending[1:]:
            with self.assertRaisesRegex(RuntimeError, 'Servicio detenido'):
                request.result(0)
        self.assertEqual(self.worker.queue.unfinished_tasks, 0)
        self.assertEqual(close_threads, [self.worker.thread])
        self.assertEqual(self.adapter.writes, [])
