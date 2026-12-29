"""The adapter is an in-memory register map. No device or serial port is opened."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cjd_panel.controller_settings import LIMITS, configuration_csv, parse_configuration_csv
from cjd_panel.modbus import CommunicationError
from cjd_panel.store import Store
from cjd_panel.worker import Worker
from test_scheduled_reconnection import MemoryProgrammer


class OfflineConfigurationTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.adapter = MemoryProgrammer()
        self.adapter.port = '/dev/test-a'
        self.adapter.registers.update({0xB7: 3, 0xC2: 1110, 0xC3: 712, 0xA9: 2})
        self.restart()
        self.worker._poll()
        self.source = self.worker._memory_source()

    def restart(self):
        if hasattr(self, 'store'):
            self.store.close()
        self.store = Store(self.root / 'db.sqlite3')
        self.addCleanup(self.store.close)
        self.worker = Worker(self.adapter, self.store, dedicated=True)
        self.enterContext(patch.object(self.worker.thread, 'is_alive', return_value=True))

    def command(self, operation, view=None, **data):
        if view:
            data.update(token=view['token'], proposal_id=(view.get('proposal') or {}).get('id'))
        return self.worker._execute(operation, dict(mode_generation=0, **data))

    def read(self):
        return self.command('read_configuration', allow_cached=True)

    def offline(self):
        self.adapter.connected = False
        self.worker._offline(CommunicationError('prueba'))

    def reconnect(self):
        self.adapter.connected = True
        self.worker._poll(refresh_memories=False)

    def propose(self, view, **settings):
        return self.command('queue_configuration', view, confirmed=True, settings=settings)

    def apply(self, view, **settings):
        return self.command('apply_configuration', view, confirmed=True, settings=settings)

    def test_auto_backup_and_verified_events_bootstrap_without_writing(self):
        before = self.read()['registers']
        # Reproduce an older database before the observation table existed.
        with self.store.db:
            self.store.db.execute('DELETE FROM configuration_observations')
        stamp = '2026-01-02T03:04:05.001+00:00'
        self.store.save_controller_preset(self.source, 'automatic', 'Antes del cambio', before, stamp)
        self.store.save_controller_preset(self.source, 'profile', 'Borrador', {'B7': 8, 'C2': 3110},stamp)
        with self.store.db:
            for sec, message in [(5,'run verificado: 1110 → 2110.'),(6,'AL4 verificado: 7 → 10.'),
                                 (49,'AL4 verificado: 3 → 9.')]:
                self.store.db.execute("INSERT INTO events(timestamp,kind,origin,message) VALUES (?,'configuration','app',?)",
                                      (f'2026-01-02T03:04:{sec:02}.100+00:00', message))
        self.offline()
        view = self.read()
        self.assertTrue(view['reconstructed'])
        self.assertFalse(view['confirmed'])
        self.assertEqual(view['registers'], before | {'C2':2110})
        self.assertEqual(self.store.controller_presets(self.source)[1]['registers'],before)
        self.assertFalse(self.adapter.writes)

    def test_offline_edit_restart_compare_and_confirm(self):
        baseline = self.read()['registers']
        self.offline()
        old = self.read()
        self.assertFalse(old['confirmed'])
        queued = self.propose(old, B7=7, C2=1110)
        self.assertEqual(queued['proposal']['settings'], {'B7':7})
        self.assertEqual(self.read()['registers'],baseline)
        self.assertEqual(self.worker.snapshot()['configuration_pending'],queued['proposal']['id'])
        self.assertNotIn('configuration_pending',self.worker.snapshot(compact=True))
        self.restart()
        cached = self.read()
        self.assertEqual(cached['proposal'],queued['proposal'])
        self.adapter.registers.update({0xB7:5, 0xC2:2110})
        with patch.object(self.worker,'_configuration_block',wraps=self.worker._configuration_block) as block:
            self.reconnect()
            self.worker._poll(refresh_memories=False)
            block.assert_called_once_with()
        with self.assertRaises(ValueError):
            self.apply(cached,B7=7)
        current = self.read()
        self.assertTrue(current['confirmed'])
        self.assertEqual(current['proposal']['baseline'],baseline)
        self.assertEqual(current['registers']['B7'],5)
        self.assertFalse(self.adapter.writes)
        with self.assertRaises(ValueError):
            self.apply(current,B7=7,C2=1110)
        final = self.apply(current,B7=7,C2=2110)
        self.assertEqual(self.adapter.writes,[(0xB7,[7])])
        self.assertIsNone(final['proposal'])
        self.offline()
        self.assertEqual(self.read()['registers'],baseline | {'B7':7,'C2':2110})

    def test_change_during_review_or_busy_rejects_apply(self):
        original = self.read()
        self.offline()
        self.propose(original, B7=7)
        self.reconnect()
        fresh = self.read()
        self.adapter.registers[0xB7] = 9
        with self.assertRaisesRegex(ValueError, 'cambió'):
            self.apply(fresh,B7=7)
        for field,value in [('active','f'), ('completed_firing',{'id':'f'}), ('_schedules', {('x',None):{}})]:
            with patch.object(self.worker,field,value),self.assertRaises(ValueError):
                self.apply(self.read(),B7=7)
        self.assertFalse(self.adapter.writes)
        self.assertIsNotNone(self.read()['proposal'])

    def test_concurrent_edit_discard_and_wrong_port(self):
        self.read()
        self.offline()
        queued = self.propose(self.read(), B7=8)
        updated = self.propose(queued, B7=9)
        with self.assertRaises(ValueError):
            self.propose(queued,B7=6)
        with self.assertRaises(ValueError):
            self.command('discard_configuration',queued,confirmed=True)
        self.adapter.port = '/dev/test-b'
        self.assertIsNone(self.read())
        self.assertIsNone(self.worker.snapshot()['configuration_pending'])
        with self.assertRaises(ValueError):
            self.propose(updated,B7=1)
        self.adapter.port = '/dev/test-a'
        result = self.command('discard_configuration',updated,confirmed=True)
        self.assertIsNone(result['proposal'])
        self.assertFalse(self.adapter.writes)

    def test_no_reading_or_invalid_input_never_writes(self):
        self.offline()
        self.assertIsNone(self.read())
        self.reconnect()
        self.read()
        self.offline()
        view=self.read()
        for settings in ({'B7':-1},{'C2':9999},{'C4':1},{'A3':0},{'A2':5,'B7':1},{'B7':3}):
            with self.assertRaises(ValueError):
                self.propose(view,**settings)
        with self.assertRaises(ValueError):
            self.command('save_configuration',view,kind='backup')
        self.assertFalse(self.adapter.writes)

    def test_already_matching_after_reconnection_is_resolved_without_writes(self):
        self.read()
        self.offline()
        self.propose(self.read(), B7=7)
        self.adapter.registers[0xB7]=7
        self.reconnect()
        self.assertIsNone(self.worker.snapshot()['configuration_pending'])
        self.assertFalse(self.adapter.writes)

    def test_backup_carries_data_but_no_write_authorization(self):
        self.read()
        self.offline()
        saved=self.propose(self.read(), B7=7)
        path=self.root/'copy.sqlite3'
        self.store.backup(path)
        self.command('discard_configuration',saved,confirmed=True)
        self.store.restore_backup(path)
        self.assertEqual(self.read()['proposal'],saved['proposal'])
        self.assertFalse(self.adapter.writes)

    def test_disconnect_invalidates_live_permission_even_if_same_adapter_returns(self):
        view = self.read()
        self.offline()
        self.reconnect()
        with self.assertRaisesRegex(ValueError, 'Vuelve a leer'):
            self.apply(view, B7=7)
        self.assertFalse(self.adapter.writes)

    def test_missing_confirmation_and_mqtt_cannot_queue(self):
        view = self.read()
        payload = dict(token=view['token'], mode_generation=0, settings={'B7':7})
        with self.assertRaises(ValueError):
            self.worker._execute('queue_configuration',payload)
        with self.assertRaises(ValueError):
            self.worker._execute('queue_configuration',dict(payload,confirmed=True), origin='mqtt')
        self.assertIsNone(self.store.configuration_proposal(self.source))
        self.assertFalse(self.adapter.writes)

    def test_firing_capture_is_an_offline_reference(self):
        self.adapter.registers[0xCA] = 1
        self.worker._poll()
        self.offline()
        self.assertEqual(self.read()['registers']['C2'],1110)
        self.assertFalse(self.adapter.writes)

    def portable_csv(self):
        values = {k:max(0,low) for k,(_,low,*_) in LIMITS.items()}
        values.update(A3=0, A5=1100, A4=-50, C2=110, B7=5, C3=712, BF=8)
        return configuration_csv('Taller', dict(registers=values, timestamp='2026-01-02T03:04:05+00:00',
                                                origin='reconstruida')).decode('utf-8')

    def test_import_without_first_reading_stays_separate_across_restart(self):
        self.offline()
        def empty_view():
            return self.command('read_configuration',allow_cached=True,include_presets=True)
        view=empty_view()
        self.assertIsNone(view['registers'])
        csv=self.portable_csv()
        with self.assertRaises(ValueError):
            self.command('export_configuration',id=None)
        saved=self.command('import_configuration',view,csv=csv,confirmed=True)
        preset=saved['presets'][0]
        self.assertEqual(preset['registers']['C2'],110)
        self.assertEqual(preset['registers']['A4'],-50)
        self.assertNotIn('BF',preset['registers'])
        self.assertEqual(preset['kind'],'import-reconstruida')
        self.assertIsNone(self.store.last_configuration(self.source))
        with self.assertRaises(ValueError):
            self.propose(view,B7=8)
        with self.assertRaises(ValueError):
            self.apply(view,B7=8)
        self.restart()
        self.assertEqual(empty_view()['presets'],[preset])
        self.assertIsNone(self.store.configuration_proposal(self.source))
        self.reconnect()
        live=self.read()
        self.assertEqual(live['registers']['B7'],3)
        self.assertEqual(live['presets'][0]['registers']['B7'],5)
        self.assertFalse(self.adapter.writes)

    def test_invalid_configuration_csv_and_wrong_source_rejected(self):
        csv=self.portable_csv()
        view=self.read()
        for bad in (csv.replace('0110','1119'),csv.replace('0xB7','0xC4'),csv.replace('0xB7','0xBF'),
                    csv.replace('AL4,5','run,5'),csv+'0xB7,AL4,1',csv.replace('-50','1100'),
                    csv.replace('configuracion-v1','desconocido'),csv[:-18],csv*500,'abc',''):
            with self.subTest(sample=bad[-18:]),self.assertRaises(ValueError):
                self.command('import_configuration',view,csv=bad,confirmed=True)
        with self.assertRaises(ValueError):
            self.worker._execute('import_configuration',dict(csv=csv,confirmed=True,mode_generation=0,
                                                            token=view['token']),origin='mqtt')
        self.adapter.port='/dev/other'
        with self.assertRaises(ValueError):
            self.command('import_configuration',view,csv=csv,confirmed=True)
        with self.assertRaises(ValueError):
            self.command('export_configuration',id=view['export_id'])
        self.assertFalse(self.store.controller_presets(self.source))
        self.assertFalse(self.adapter.writes)

    def test_export_uses_snapshot_without_draft_or_serial_reads(self):
        values=parse_configuration_csv(self.portable_csv())['registers']
        self.adapter.registers.update({int(k,16):v for k,v in values.items()})
        view=self.read()
        self.offline()
        proposal=self.propose(view,B7=8)['proposal']
        with patch.object(self.adapter,'read',side_effect=AssertionError):
            snapshot=self.command('export_configuration',id=view['export_id'])
            self.assertEqual(snapshot['origin'],'sin-confirmar')
            self.assertEqual(snapshot['registers']['B7'],5)
            self.command('import_configuration',view,csv=self.portable_csv(),confirmed=True)
        self.assertEqual(self.store.configuration_proposal(self.source),proposal)
        self.assertFalse(self.adapter.writes)
