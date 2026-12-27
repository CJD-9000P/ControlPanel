from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cjd_panel.power import PowerMonitor, read_power
from cjd_panel.store import Store
from cjd_panel.worker import Worker
from test_scheduled_reconnection import MemoryProgrammer, ManualClock


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root/'cjd.sqlite3')
        self.addCleanup(self.store.close)
        self.clock = ManualClock()
        self.enterContext(patch('cjd_panel.worker.time', self.clock))
        self.adapter = MemoryProgrammer()
        self.adapter.port = '/dev/ttyUSB1'
        self.worker = Worker(self.adapter, self.store)

    def test_supply(self):
        self.assertIsNone(read_power(self.root))
        ac, bat = self.root/'ADP1', self.root/'BATC'
        ac.mkdir()
        bat.mkdir()
        (ac/'type').write_text('Mains')
        (bat/'type').write_text('Battery')
        (bat/'capacity').write_text('95')
        (bat/'status').write_text('Not charging')
        (ac/'online').write_text('1')
        monitor = PowerMonitor(self.worker)
        monitor.observe(read_power(self.root))
        self.assertEqual(self.worker.snapshot(compact=True)['server_power'], dict(external=True,battery_percent=95))
        (ac/'online').write_text('?')
        monitor.observe(read_power(self.root))
        self.assertFalse(self.store.events())
        (ac/'online').write_text('0')
        for level in (95,20,19,10,12,10):
            (bat/'capacity').write_text(str(level))
            monitor.observe(read_power(self.root))
        (ac/'online').write_text('1')
        monitor.observe(read_power(self.root))
        self.assertEqual([e['kind'] for e in self.store.events()], ['power_restored','battery_low','battery_low','power_lost'])
        self.assertFalse(self.adapter.writes)

    def schedule(self):
        self.worker._execute('schedule_start', dict(memory=1,start_at='2026-12-01T21:01:00+00:00'))
        self.store.close()
        self.store = Store(self.root/'cjd.sqlite3')
        self.addCleanup(self.store.close)
        self.worker = Worker(self.adapter, self.store)
        self.worker._poll()
        self.worker._start_if_due()
        self.assertTrue(self.worker.snapshot()['scheduled_start']['needs_confirmation'])

    def test_unconfirmed_start_expires(self):
        self.schedule()
        self.clock.advance(60)
        self.worker._start_if_due()
        self.assertIsNone(self.worker.scheduled)
        self.assertFalse(self.store.recover_starts(self.clock.time()))
        self.assertFalse(self.adapter.writes)

    def test_reconfirm_then_run_once(self):
        self.schedule()
        s = self.worker.scheduled
        self.worker._execute('reschedule_start', dict(schedule_id=s['id'],start_at=s['start_at']))
        self.clock.advance(60)
        self.worker._start_if_due()
        self.worker._start_if_due()
        self.assertEqual(self.adapter.writes.count((0xC4,[1])),1)
        self.assertFalse(self.store.recover_starts(self.clock.time()))

    def test_recovered_memory_changed(self):
        self.schedule()
        s = self.worker.scheduled
        self.adapter.registers[2] += 1
        with self.assertRaises(ValueError):
            self.worker._execute('reschedule_start', dict(schedule_id=s['id'],start_at=s['start_at']))
        self.worker._start_if_due()
        self.assertIsNone(self.worker.scheduled)
        self.assertFalse(self.adapter.writes)

    def test_gap_and_restart(self):
        self.adapter.registers.update({0xCA:1, 0xC9:10, 0xCC:5})
        self.worker._poll()
        first = self.worker.active
        self.worker._offline(Exception('USB'))
        self.worker._poll()
        self.assertEqual(self.worker.active, first)
        self.worker._offline(Exception('USB'))
        self.adapter.registers.update({0xC9:1, 0xCC:0})
        self.worker._poll()
        self.assertNotEqual(self.worker.active, first)
        self.assertEqual(self.store.db.execute('SELECT status FROM firings WHERE id=?',(first,)).fetchone()[0], 'interrupted')
        self.assertIn('possible_restart',[e['kind'] for e in self.store.events(first)])
        self.assertFalse(self.adapter.writes)
