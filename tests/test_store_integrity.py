from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cjd_panel.modbus import MEMORIES, SimulatedRTU
from cjd_panel.model import memory_pairs, profile
from cjd_panel.store import SQLITE_TIMEOUT_SECONDS, Store


def program():
    return [{'temperature':25,'minutes':10}] + [{'temperature':100,'minutes':0}] * 19


class StoreIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory())) / 'copias % #?'
        self.directory.mkdir()
        self.store = self.enterContext(closing(Store(self.directory/'panel #1?.sqlite3')))

    def test_restore_accepts_both_simulator_memory_formats_and_normalizes(self):
        segments = program()
        segments[0]['temperature'] = -32768
        segments[-1] = {'temperature': 32767, 'minutes': 1}
        pairs = memory_pairs(segments)
        self.store.save_simulator_memory(1, pairs)
        backup = self.directory/'backup.sqlite3'
        self.store.backup(backup)
        with closing(sqlite3.connect(backup)) as source, source:
            source.execute('INSERT INTO simulator_memories VALUES (?,?)', (2,json.dumps(segments)))
        self.store.restore_backup(backup)
        self.assertEqual(self.store.simulator_memories(), {1:pairs,2:pairs})
        with self.store.lock:
            row = self.store.db.execute('SELECT segments FROM simulator_memories WHERE memory=2').fetchone()
        self.assertEqual(json.loads(row[0]), pairs)
        expected = [register for point in pairs for register in point]
        with closing(SimulatedRTU(store=self.store)) as simulator:
            for memory in (1, 2):
                with self.subTest(memory=memory):
                    self.assertEqual(simulator.read(MEMORIES[memory], 40), expected)

    def test_invalid_memory_is_rejected_without_touching_original(self):
        self.store.save_simulator_memory(1, program())
        backup = self.directory/'backup.sqlite3'
        self.store.backup(backup)
        invalid = program()
        invalid[0]['minutes'] = True
        with closing(sqlite3.connect(backup)) as source, source:
            source.execute('UPDATE simulator_memories SET segments=?', (json.dumps(invalid),))
        with self.assertRaisesRegex(ValueError, 'memoria del simulador no válida'):
            self.store.restore_backup(backup)
        self.assertEqual(self.store.simulator_memories()[1], memory_pairs(program()))
        self.assertFalse(list(self.directory.glob('cjd.pre-restore-*.sqlite3')))

    def test_failed_restore_rolls_back_and_removes_only_its_staged_backup(self):
        existing = self.store.save_profile({'name':'Original','segments':program()})
        backup = self.directory/'backup.sqlite3'
        self.store.backup(backup)
        self.store.save_profile({'name':'Posterior','segments':program()}, existing['id'])
        other = self.directory/('cjd.pre-restore-'+'1'*32+'.sqlite3')
        self.store.backup(other)
        with self.store.lock, self.store.db:
            self.store.db.execute("""CREATE TRIGGER reject_restore BEFORE INSERT ON profiles
                WHEN NEW.name='Original' BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        with self.assertRaisesRegex(ValueError, 'No se pudo restaurar'):
            self.store.restore_backup(backup)
        self.assertEqual(self.store.get_profile(existing['id'])['name'], 'Posterior')
        self.assertEqual(list(self.directory.glob('cjd.pre-restore-*.sqlite3')), [other])

    def test_repeated_capture_and_delete_clean_up_references_keep_outbox(self):
        self.store.enable_mqtt_history()
        ident = self.store.start('Prueba',1,program(),'app')
        self.store.capture_configuration(ident, {'B7':2,'C2':3110})
        last = {'B7':4,'C2':3110}
        self.store.capture_configuration(ident,last)
        self.assertEqual(self.store.firing(ident)['configuration']['registers'],last)
        self.store.finish(ident)
        with self.store.lock, self.store.db:
            self.store.db.execute("INSERT INTO start_results VALUES ('prueba','fecha',1,'started',?)", (ident,))
        self.store.firing(ident, compact=True)
        before = self.store.mqtt_history_batch()
        self.store.delete_firing(ident)
        self.assertEqual(self.store.mqtt_history_batch(), before)
        self.assertNotIn(ident, self.store._closed_charts)
        with self.store.lock:
            self.assertIsNone(self.store.db.execute('SELECT firing_id FROM start_results').fetchone()[0])
            self.assertFalse(self.store.db.execute('SELECT 1 FROM mqtt_history_runs').fetchone())
            self.assertFalse(self.store.db.execute('SELECT 1 FROM firing_configurations').fetchone())

    def test_connection_timeouts_and_uri_with_special_characters(self):
        self.assertEqual(self.store.db.execute('PRAGMA busy_timeout').fetchone()[0], SQLITE_TIMEOUT_SECONDS*1000)
        with self.store._read_snapshot() as db:
            self.assertEqual(db.execute('PRAGMA busy_timeout').fetchone()[0], SQLITE_TIMEOUT_SECONDS*1000)
            self.assertEqual(db.execute('SELECT count(*) FROM profiles').fetchone()[0], 0)

    def test_event_id_is_never_reused_after_upgrading_an_old_database(self):
        path = self.directory / 'old.sqlite3'
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript('''PRAGMA user_version=6;
                CREATE TABLE events (id INTEGER PRIMARY KEY, firing_id TEXT REFERENCES firings(id),
                    timestamp TEXT NOT NULL, kind TEXT NOT NULL, origin TEXT NOT NULL, message TEXT NOT NULL);
                INSERT INTO events VALUES (41,NULL,'2026-12-01T12:00:00+00:00','test','system','antiguo');''')
        with closing(Store(path)) as upgraded:
            self.assertEqual(upgraded.events()[0]['id'], 41)
            self.assertEqual(upgraded.mqtt_event_cursor('broker'), 41)
            upgraded.event('test', 'system', 'confirmado')
            confirmed = upgraded.events(after=41)[0]['id']
            self.assertTrue(upgraded.acknowledge_mqtt_event('broker', 41, confirmed))
            with upgraded.lock, upgraded.db:
                upgraded.db.execute('DELETE FROM events')
        with closing(Store(path)) as restarted:
            restarted.event('test', 'system', 'nuevo')
            self.assertEqual(restarted.mqtt_event_cursor('broker'), confirmed)
            events = restarted.events(after=confirmed)
            self.assertEqual([(event['id'], event['message']) for event in events], [(confirmed + 1, 'nuevo')])

    def test_restore_keeps_local_cursor_and_only_exports_new_events(self):
        backup = self.directory / 'events.sqlite3'
        with closing(Store(self.directory / 'other.sqlite3')) as other:
            other.event('test', 'system', 'importado')
            other.mqtt_event_cursor('otro broker')
            other.backup(backup)
        cursor = self.store.mqtt_event_cursor('broker')
        self.store.event('test', 'system', 'pendiente antes de restaurar')
        previous = self.store.events(after=cursor)[0]['id']
        self.store.restore_backup(backup)
        advanced = self.store.mqtt_event_cursor('broker')
        self.assertGreaterEqual(advanced, previous)
        self.assertFalse(self.store.acknowledge_mqtt_event('broker', cursor, previous))
        self.assertEqual([event['kind'] for event in self.store.events(after=advanced)], ['backup_restored'])
        self.assertIsNone(self.store.db.execute(
            "SELECT event_id FROM mqtt_event_cursors WHERE destination='otro broker'").fetchone())


class ModelIntegrityTests(unittest.TestCase):
    def test_capture_can_keep_residual_registers_but_profile_cannot_run_them(self):
        segments = program()
        segments[-1]['minutes'] = 1
        self.assertEqual(memory_pairs(segments)[-1], [100,1])
        with self.assertRaisesRegex(ValueError, 't20'):
            profile({'name':'Curva','segments':segments})

    def test_optional_temperature_limit_only_makes_validation_stricter(self):
        item = {'name':'Curva','segments':program()}
        self.assertEqual(profile(item,max_temperature=100)['segments'], item['segments'])
        with self.assertRaisesRegex(ValueError, 'C02'):
            profile(item,max_temperature=99)
        with self.assertRaisesRegex(ValueError, 'Temperatura máxima'):
            profile(item,max_temperature=1201)

    def test_normalizes_name_and_keeps_legitimate_multiline_notes(self):
        data = {'name': ' ' + 'c'*120 + ' ', 'notes':'Una\nsegunda\tlínea','segments':program()}
        cleaned = profile(data)
        self.assertEqual(cleaned['name'], 'c'*120)
        self.assertEqual(cleaned['notes'], data['notes'])
        for field in ('name','notes'):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'control'):
                profile({**data,field:'texto\x00'})
