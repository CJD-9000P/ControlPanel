import csv
from contextlib import closing
from datetime import datetime, timedelta, timezone
import gzip
import io
import json
from ipaddress import ip_address
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from cjd_panel import __version__
from cjd_panel.analysis import summarize
from cjd_panel.model import profile
from cjd_panel.modbus import CommunicationError, MEMORIES, SimulatedRTU
from cjd_panel.server import Application, CSV_FIELDS, csv_bytes, TailscaleProxyRequestHandler
from cjd_panel.store import Store, SCHEMA_VERSION
from cjd_panel.worker import Worker


def sample(name="Ensayo"):
    return {"name": name, "notes": "Prueba ficticia", "segments": [
        {"temperature": 25 if i == 0 else 100+i*5, "minutes": 0 if i == 19 else 10}
        for i in range(20)]}


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"cjd.sqlite3")
        self.adapter = SimulatedRTU(timeout=.15, segment_seconds=60)
        self.worker = Worker(self.adapter, self.store, interval=.05)
        self.worker.start()
        self.worker.submit('read').result(3)
        self.app = Application(self.worker, self.store)

    def tearDown(self):
        self.worker.close()
        self.store.close()
        self.temp.cleanup()

    def order(self, operation, **data):
        return self.worker.submit(operation, data).result(5)

    def request(self, path, method='GET', body=None, headers=None):
        if isinstance(body, dict):
            raw=json.dumps(body).encode()
            content_type='application/json'
        else:
            raw=body if isinstance(body,bytes) else (body or '').encode()
            content_type='text/csv'
        env={'REQUEST_METHOD':method,'PATH_INFO':path if path.startswith('/') else '/api/'+path,
             'HTTP_HOST':'127.0.0.1:8080','CONTENT_TYPE':content_type,
             'CONTENT_LENGTH':str(len(raw)),'wsgi.input':io.BytesIO(raw),
             'HTTP_X_CJD_REQUEST':'1',**(headers or {})}
        result={}
        def start(status, h): result.update(status=int(status.split()[0]),headers=dict(h))
        response = self.app(env, start)
        try:
            result['body'] = b''.join(response)
        finally:
            if hasattr(response, 'close'):
                response.close()
        if 'application/json' in result['headers'].get('Content-Type',''):
            body = result['body']
            if result['headers'].get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
            result['json']=json.loads(body)
        return result

    def test_supported_registers_and_invalid_batch_never_writes(self):
        view = self.order('read_configuration', mode_generation=0)
        data = dict(token=view['token'], confirmed=True, mode_generation=0)
        self.assertEqual(len(view['limits']), 27)
        invalid = [{'A3': 1}, {'C4': 1}, {'BF': 1}, {'C0': 4}, {'BC': 0},
                   {'C1': 1020}, {'C2': 3113}, {'B8': 1}, {'A6': True}, {'A6': 1.5},
                   {'A4': 1200}, {'AD': 500, 'AE': 490}, {'C3': 1, 'B7': 9}]
        for key, (_, low, high, *_) in view['limits'].items():
            invalid.extend([{key: low-1}, {key: high+1}])
        with patch.object(self.adapter, 'write') as write:
            for settings in invalid:
                with self.subTest(settings=settings), self.assertRaises(ValueError):
                    self.order('apply_configuration', **data, settings=settings)
            write.assert_not_called()
        target = {'A7': -4, 'B8': 2, 'A4': 1300, 'A5': 1500, 'B7': 7}
        with patch.object(self.adapter, 'write', wraps=self.adapter.write) as write:
            after = self.order('apply_configuration', **data, settings=target)
            self.assertEqual(write.call_args_list[0].args[0], 0xA5)
        self.assertEqual({k: after['registers'][k] for k in target}, target)

    def test_action_key_is_checked_before_enqueue_and_not_forwarded(self):
        from cjd_panel.auth import action_record
        key = 'demo-only'
        (self.store.path.parent/'.action-auth.json').write_text(json.dumps(action_record(key)))
        app = self.app = Application(self.worker, self.store)
        headers = {'REMOTE_ADDR': '127.0.0.1'}
        with patch.object(self.worker, 'mode', 'physical'), patch.object(app, '_worker_result', return_value={}) as send:
            for op in ('run', 'run_library', 'repeat_firing', 'schedule_start', 'reschedule_start',
                       'resume', 'apply_configuration'):
                payload = {'operation': op, '_permit': True}
                self.assertEqual(self.request('commands', 'POST', payload, headers)['status'], 403)
            send.assert_not_called()
            for op in ('run', 'apply_configuration'):
                payload = {'operation': op, 'action_password': key}
                self.assertEqual(self.request('commands', 'POST', payload, headers)['status'], 200)
                body = send.call_args.args[1]
                self.assertIs(body['_permit'], self.worker.action_permit)
                self.assertNotIn('action_password', body)
            for _ in range(5):
                self.assertEqual(self.request('commands', 'POST', {'operation':'run', 'action_password':'bad'})['status'], 403)
            self.assertEqual(self.request('commands', 'POST', payload, headers)['status'], 403)
            self.assertEqual(self.request('commands', 'POST', {'operation':'stop'})['status'], 200)
            for op in ('run', 'resume'):
                with self.assertRaisesRegex(ValueError, 'clave'):
                    self.worker._execute(op, {}, origin='mqtt')

    def test_protected_simulator_settings_and_unrestricted_simulated_start(self):
        from cjd_panel.auth import action_record
        key = 'test-key'
        (self.store.path.parent/'.action-auth.json').write_text(json.dumps(action_record(key)))
        self.app = Application(self.worker, self.store)
        view = self.order('read_configuration', mode_generation=0)
        payload = dict(operation='apply_configuration', token=view['token'], confirmed=True,
                       settings={'A6':7}, mode_generation=0)
        headers = {'REMOTE_ADDR':'127.0.0.1'}
        self.assertEqual(self.request('commands', 'POST', payload, headers)['status'], 403)
        response = self.request('commands', 'POST', dict(payload, action_password=key), headers)
        self.assertEqual(response['json']['registers']['A6'], 7)
        with patch.object(self.app, '_worker_result', return_value={}):
            self.assertEqual(self.request('commands', 'POST', {'operation':'run'})['status'], 200)

    def test_configuration_csv_download_and_review_before_import(self):
        self.app = Application(self.worker, self.store, oven_name='Esmaltes, norte')
        view = self.order('read_configuration', mode_generation=0)
        path = 'profiles/cjd-' + view['export_id'] + '/csv'
        addr = {'REMOTE_ADDR':'127.0.0.1'}
        self.assertNotEqual(view['token'], view['export_id'])
        csv = self.request(path)
        self.assertEqual(csv['status'], 200, csv.get('json'))
        self.assertIn("filename*=UTF-8''Configuraci",csv['headers']['Content-Disposition'])
        text = csv['body'].decode('utf-8-sig')
        self.assertIn(',simulador', text)
        self.assertIn('0xC2,run,0000', text)
        for field in ('0xBF','0xC0','0xA3',view['token'],view['export_id']):
            self.assertNotIn(field,text)
        payload = dict(operation='import_configuration',csv=text,token=view['token'],mode_generation=0)
        with patch.object(self.adapter, 'write') as write:
            result = self.request('commands','POST',payload,addr)
            self.assertEqual(result['status'],200,result.get('json'))
            self.assertEqual(result['json']['name'],'Esmaltes, norte')
            self.assertEqual(len(result['json']['registers']),27)
            self.assertFalse(self.store.controller_presets(self.worker._memory_source()))
            payload['confirmed']=True
            self.assertEqual(self.request('commands','POST',payload,{'REMOTE_ADDR':'203.0.113.1'})['status'],403)
            saved=self.request('commands','POST',payload,addr)['json']
            self.assertTrue(saved['added'])
            self.assertEqual(saved['presets'][0]['kind'],'import-simulador')
            self.assertFalse(self.request('commands','POST',payload,addr)['json']['added'])
            self.assertEqual(len(self.store.controller_presets(self.worker._memory_source())),1)
            self.assertEqual(self.request('profiles/cjd-'+view['token']+'/csv')['status'],400)
            write.assert_not_called()

    def test_configuration_profile_backup_and_restore(self):
        view = self.order('read_configuration', mode_generation=0)
        data = dict(mode_generation=0, token=view['token'])
        backup = self.order('save_configuration', **data, kind='backup')[0]
        self.assertEqual(backup['registers'], view['registers'])
        profile = self.order('save_configuration', **data, kind='profile', name='Prueba', al4=4, run=3111)[0]
        self.assertEqual(profile['registers'], {'B7': 4, 'C2': 3111})
        self.assertEqual(self.adapter.furnace.registers[0xC2], 0)
        self.assertFalse(self.store.controller_presets('otro puerto'))
        result = self.order('apply_configuration', **data, confirmed=True, al4=4, run=3111)
        self.assertEqual(result['registers']['C2'], 3111)
        self.assertEqual(result['presets'][0]['kind'], 'automatic')
        self.assertEqual(result['presets'][0]['registers'], backup['registers'])
        with self.assertRaises(ValueError):
            self.order('apply_configuration', **data, confirmed=True, al4=9, run=1000)
        result = self.order('apply_configuration', mode_generation=0, token=result['token'],
                            confirmed=True, al4=backup['registers']['B7'], run=backup['registers']['C2'])
        self.assertEqual(result['registers'], view['registers'])
        self.assertEqual(self.adapter.furnace.registers[0xCA], 0)
        path = Path(self.temp.name)/'backup.db'
        self.store.backup(path)
        self.order('delete_configuration', mode_generation=0, token=result['token'], id=profile['id'])
        self.store.restore_backup(path)
        self.assertEqual(len(self.store.controller_presets(self.worker._memory_source())), 4)

    def test_configuration_rejects_bad_digits_changes_and_unconfirmed_writes(self):
        view = self.order('read_configuration', mode_generation=0)
        data = dict(mode_generation=0, token=view['token'], al4=1, run=3111, confirmed=True)
        for override in ({'run': 3113}, {'run': 3120}, {'run': 3300}, {'al4': -1},
                         {'confirmed': False}, {'mode_generation': 2}):
            with self.assertRaises(ValueError):
                self.order('apply_configuration', **(data | override))
        self.adapter.furnace.registers[0xB7] = 8
        with self.assertRaises(ValueError):
            self.order('apply_configuration', **data)
        self.assertEqual(self.adapter.furnace.registers[0xB7], 8)
        self.assertFalse(self.store.controller_presets(self.worker._memory_source()))

    def test_capture_once_per_firing(self):
        self.adapter.furnace.registers[0xB7] = 4
        with patch.object(self.worker, '_configuration_block', wraps=self.worker._configuration_block) as read:
            self.order('run', memory=1)
            self.adapter.furnace.registers[0xB7] = 8
            self.order('pause')
            self.order('resume')
            self.order('stop')
            read.assert_called_once()
        saved = self.store.firings()[0]
        self.assertNotIn('configuration', saved)
        capture = self.store.firing(saved['id'], compact=True)['configuration']
        self.assertEqual(capture['registers']['B7'], 4)
        self.assertIn('AF', capture['registers'])
        self.assertIn('C2', capture['registers'])
        backup = Path(self.temp.name)/'copy.sqlite3'
        self.store.backup(backup)
        self.store.delete_firing(saved['id'])
        self.assertFalse(self.store.db.execute('SELECT * FROM firing_configurations').fetchall())
        self.store.restore_backup(backup)
        self.assertEqual(self.store.firing(saved['id'])['configuration'], capture)
        with closing(sqlite3.connect(backup)) as old:
            old.execute('DROP TABLE firing_configurations')
            old.commit()
        self.store.restore_backup(backup)
        self.assertIsNone(self.store.firing(saved['id'])['configuration'])

    def test_capture_failure_keeps_firing(self):
        with patch.object(self.worker, '_configuration_block', side_effect=CommunicationError('offline')) as read:
            self.order('run', memory=1)
            self.order('read')
            self.order('stop')
            read.assert_called_once()
        detail = self.store.firing(self.store.firings()[0]['id'])
        self.assertIsNone(detail['configuration'])
        self.assertTrue(detail['readings'])
        self.assertIn('configuration_missing', [e['kind'] for e in detail['events']])

    def test_configuration_blocked_during_firing(self):
        view = self.order('read_configuration', mode_generation=0)
        self.order('run', memory=1)
        with self.assertRaises(ValueError):
            self.order('apply_configuration', mode_generation=0, token=view['token'], confirmed=True, al4=4, run=3111)
        self.assertEqual(self.adapter.furnace.registers[0xC2], 0)

    def test_monitor_state_excludes_history_and_keeps_alert_inputs(self):
        normal = self.request('state')['json']
        compact = self.request('state', headers={'QUERY_STRING': 'view=monitor'})
        self.assertEqual(compact['status'], 200)
        self.assertNotIn('recent', compact['json'])
        self.assertNotIn('segment_run_seconds', compact['json'])
        for key in ('online', 'pv', 'sv', 'memories', 'completed_memory', 'active_firing', 'mqtt'):
            self.assertEqual(compact['json'][key], normal[key], key)

    def test_local_oven_switch_is_advertised_only_on_enabled_local_web_access(self):
        web = {'QUERY_STRING': 'view=web'}
        self.assertNotIn('local_oven_switch', self.request('state', headers=web)['json'])
        self.app = Application(self.worker, self.store, host="0.0.0.0", local_oven_switch=True)
        for host in ('localhost:8080', '127.0.0.1:8080'):
            self.assertTrue(self.request('state', headers={**web, 'HTTP_HOST': host})['json']['local_oven_switch'])
        remote = self.request('state', headers={**web, 'HTTP_HOST': '100.81.107.89:8080'})['json']
        self.assertNotIn('local_oven_switch', remote)
        proxy = self.request('state', headers={**web, 'HTTP_HOST': 'localhost:8080',
                                               'cjd.tailscale_peer': '100.71.214.17'})['json']
        self.assertNotIn('local_oven_switch', proxy)

    def test_web_state_keeps_controls_without_recent_samples(self):
        full = self.request('state')['json']
        web = self.request('state', headers={'QUERY_STRING': 'view=web'})['json']
        self.assertTrue(full['recent'])
        self.assertEqual(full.keys() - web.keys(), {'recent'})
        for key in ('memories', 'serial_ports', 'segment_run_seconds', 'memory_proposals'):
            self.assertEqual(web[key], full[key])

    def test_oven_settings_persist_and_validate_before_replacing_link(self):
        self.app = Application(self.worker, self.store, oven_name='Horno inicial')
        web = {'QUERY_STRING': 'view=web', 'REMOTE_ADDR': '127.0.0.1'}
        initial = self.request('state', headers=web)['json']
        self.assertTrue(initial['oven_settings_allowed'])
        self.assertEqual(initial['oven']['name'], 'Horno inicial')
        legacy = {'name': 'Casa', 'peer_name': 'Taller', 'peer_url': 'https://taller.example/'}
        self.app.oven_settings_file.write_text(json.dumps(legacy))
        self.app = Application(self.worker, self.store)
        first = {'name': 'Taller', 'url': 'https://taller.example/'}
        self.assertEqual(self.request('state', headers=web)['json']['oven'], {'name': 'Casa', 'peers': [first]})
        oven = {'name': 'Casa', 'peers': [first, {'name': 'Simulador', 'url': 'http://localhost:8082'}]}
        self.assertEqual(self.request('oven-settings', 'PUT', oven, web)['json'], oven)
        invalid = {'name': 'Casa', 'peers': [first, {'name': 'Duplicado', 'url': 'https://taller.example:443'}]}
        self.assertEqual(self.request('oven-settings', 'PUT', invalid, web)['status'], 400)
        self.app = Application(self.worker, self.store)
        self.assertEqual(self.request('state', headers=web)['json']['oven'], oven)
        one_oven = {'name': 'Casa', 'peers': []}
        self.assertEqual(self.request('oven-settings', 'PUT', one_oven, web)['json'], one_oven)
        self.app = Application(self.worker, self.store, oven_name='Anterior',
                               peer_name='Anterior remoto', peer_url='https://anterior.example/')
        self.assertEqual(self.request('state', headers=web)['json']['oven'], one_oven)

    def test_dedicated_physical_configuration_keeps_explicit_usb_port(self):
        from cjd_panel.config import PanelConfig
        config = PanelConfig(dedicated_mode='physical', fixed_serial_port='/dev/ttyUSB1')
        self.assertEqual(config.fixed_serial_port, '/dev/ttyUSB1')
        with self.assertRaises(ValueError):
            PanelConfig(dedicated_mode='physical')
        with self.assertRaises(ValueError):
            PanelConfig(fixed_serial_port='/dev/ttyUSB1')

    def test_dedicated_simulator_cannot_change_to_usb(self):
        self.worker.dedicated = True
        self.assertTrue(self.request('state')['json']['dedicated_oven'])
        result = self.request('commands', 'POST', {'operation': 'set_mode', 'mode': 'physical'})
        self.assertEqual(result['status'], 400)
        self.assertEqual(self.request('state')['json']['mode'], 'simulator')

    def test_oven_settings_write_requires_private_access_or_password(self):
        public = {'REMOTE_ADDR': '203.0.113.5', 'HTTP_HOST': 'cjd.example'}
        self.app = Application(self.worker, self.store, host='0.0.0.0')
        data = {'name': 'Casa', 'peer_name': '', 'peer_url': ''}
        self.assertEqual(self.request('oven-settings', 'PUT', data, public)['status'], 403)
        local = {'REMOTE_ADDR': '127.0.0.1', 'HTTP_ORIGIN': 'https://otro.example'}
        self.assertEqual(self.request('oven-settings', 'PUT', data, local)['status'], 403)
        self.assertFalse(self.app.oven_settings_file.exists())

    def test_static_gzip_revalidates_per_representation(self):
        compressed = self.request('/app.js', headers={'HTTP_ACCEPT_ENCODING': 'gzip'})
        plain = self.request('/app.js')
        self.assertEqual(gzip.decompress(compressed['body']), plain['body'])
        self.assertEqual(compressed['headers']['Vary'], 'Accept-Encoding')
        self.assertNotEqual(compressed['headers']['ETag'], plain['headers']['ETag'])
        self.assertEqual(compressed['headers']['Cache-Control'], 'private, no-cache')
        seen = {'HTTP_IF_NONE_MATCH': compressed['headers']['ETag']}
        revalidated = self.request('/app.js', headers={**seen, 'HTTP_ACCEPT_ENCODING': 'gzip'})
        self.assertEqual((revalidated['status'], revalidated['body']), (304, b''))
        self.assertEqual(self.request('/app.js', headers=seen)['status'], 200)
        compact = self.request('/movil')
        self.assertIn(b'<body class="compact-panel">', compact['body'])
        self.assertNotEqual(compact['headers']['ETag'], self.request('/')['headers']['ETag'])

    def test_events_after_cursor_and_older_pages(self):
        for number in range(3):
            self.store.event('test', 'app', str(number))
        newest, middle, oldest = self.request('events')['json'][:3]
        def page(query):
            return self.request('events', headers={'QUERY_STRING': query})
        self.assertEqual(page(f'after={oldest["id"]}')['json'], [middle, newest])
        self.assertEqual(page(f'after={newest["id"]}')['json'], [])
        self.assertIn(oldest, page('after=0')['json'])
        self.assertEqual(page(f'before={newest["id"]}')['json'][:2], [middle, oldest])
        self.assertEqual(page('before=2&after=1')['status'], 400)

    def test_live_readings_uses_selected_window_and_preserves_gaps(self):
        self.worker.close()
        now = int(time.time())
        with self.worker.lock:
            self.worker.live_samples.clear()
            self.worker.live_samples.extend(
                {'second': now - age, 'pv': pv, 'sv': 120, 'group': group}
                for age, pv, group in [(46790, 40, 0), (43210, 55, 1), (32500, 60, 1),
                                      (10000, 70, 1), (600, 90, 2), (40, 110, 3), (0, 115, 3)]
            )
        for minutes, expected in [(1, [110, 115]), (3, [110, 115]), (20, [90, 110, 115]),
                                  (180, [70, 90, 110, 115]), (720, [60, 70, 90, 110, 115]),
                                  (780, [40, 55, 60, 70, 90, 110, 115])]:
            result = self.request('live-readings', headers={'QUERY_STRING': f'minutes={minutes}'})
            self.assertEqual(result['status'], 200)
            points = result['json']['points']
            self.assertEqual([p[1] for p in points], expected)
            self.assertTrue(all(0 <= p[0] <= minutes * 60 for p in points))
            self.assertEqual(points[-1][3], 3)
        for invalid in [0, -1, 781]:
            result = self.request('live-readings', headers={'QUERY_STRING': f'minutes={invalid}'})
            self.assertEqual(result['status'], 400)

    def test_full_cycle_snapshot_and_export_import(self):
        saved=self.store.save_profile(sample())
        self.order('load',memory=3,profile_id=saved['id'])
        self.assertEqual(self.adapter.furnace.segments(3)[1][0],105)
        self.order('run',memory=3)
        self.order('pause');self.assertEqual(self.worker.snapshot()['state'],2)
        self.order('resume');self.order('stop')
        firing=self.store.firings()[0]
        self.assertEqual(firing['status'],'ended')
        self.assertGreater(firing['samples'],3)
        self.store.delete_profile(saved['id'])
        detail=self.store.firing(firing['id'])
        self.assertEqual(len(detail['snapshot']),20)
        exported=self.request('firings/'+firing['id']+'/csv')
        imported=self.request('firings/import','POST',exported['body'].decode('utf-8-sig'))
        self.assertEqual(imported['status'],201)
        self.assertEqual(imported['json']['samples'],firing['samples'])
        restored = self.store.firing(imported['json']['id'])
        rows = restored['readings']
        self.assertEqual([r['pv'] for r in rows], [r['pv'] for r in detail['readings']])
        self.assertEqual(restored['snapshot'], detail['snapshot'])
        self.assertEqual(restored['configuration'], detail['configuration'])
        self.assertEqual(restored['statistics']['segments'], detail['statistics']['segments'])
        csv_rows = list(csv.DictReader(io.StringIO(exported['body'].decode('utf-8-sig'))))
        self.assertEqual(json.loads(csv_rows[0]['cjd_program']), detail['snapshot'])
        fields = ('memory', 'step', 'observed_seconds')
        self.assertEqual(json.loads(csv_rows[0]['cjd_segment_times']),
                         [{k: row[k] for k in fields} for row in detail['statistics']['segments']])
        self.assertTrue(all(not row['cjd_program'] and not row['cjd_segment_times'] for row in csv_rows[1:]))

    def test_import_invalid_firing_program_does_not_save_readings(self):
        fieldnames = CSV_FIELDS + ['cjd_program']
        fields = dict(timestamp='2026-11-15T10:00:00+00:00', pv=25, sv=30,
                      state=1, step=1, minutes=0, memory=1, cjd_program='[{"temperature":300}]')
        invalid = csv_bytes(fieldnames, [fields]).decode('utf-8-sig')
        self.assertEqual(self.request('firings/import', 'POST', invalid)['status'], 400)
        self.assertEqual(self.store.firings(), [])

    def test_import_legacy_firing_with_and_without_utc(self):
        header = "fecha;hora;PV;SV;segmento;estado;estado_texto;tiempo_CJD"
        row = "2026-01-02;15:00:00;70;75;0;0;PARADO;2"
        for suffix, values in (("", ""), (";timestamp_utc", ";2026-01-02T14:00:00+00:00")):
            with self.subTest(utc=bool(suffix)):
                result = self.request('firings/import', 'POST', f'\ufeff{header}{suffix}\n{row}{values}\n')
                self.assertEqual(result['status'], 201)
                ident = result['json']['id']
                imported = self.store.firing(ident)
                self.assertEqual(imported['snapshot'], [])
                reading = imported['readings'][0]
                self.assertEqual((reading['pv'], reading['step'], reading['memory']), (70, 0, 0))
                if suffix:
                    self.assertEqual(reading['timestamp'], "2026-01-02T14:00:00.000+00:00")
                exported = self.request(f'firings/{ident}/csv')['body'].decode('utf-8-sig')
                self.assertEqual(self.request('firings/import', 'POST', exported)['status'], 201)

    def test_scheduled_start_and_cancellation(self):
        saved = self.store.save_profile(sample())
        self.order('load', memory=3, profile_id=saved['id'])
        future = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        self.order('schedule_start', memory=3, start_at=future)
        self.assertEqual(self.worker.snapshot()['scheduled_start']['memory'], 3)
        self.assertEqual(self.worker.snapshot()['state'], 0)
        with self.assertRaisesRegex(ValueError, 'Cancela primero'):
            self.order('run', memory=3)
        self.order('cancel_start')
        monitor = self.request('state', headers={'QUERY_STRING': 'view=monitor'})['json']
        self.assertEqual(monitor['schedule_results'][-1]['result'], 'cancelled')
        self.assertIsNone(self.worker.snapshot()['scheduled_start'])

        due = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
        self.order('schedule_start', memory=3, start_at=due)
        limit = time.monotonic() + 5
        while self.worker.snapshot()['state'] == 0 and time.monotonic() < limit:
            time.sleep(.05)
        snapshot = self.worker.snapshot()
        self.assertIsNone(snapshot['scheduled_start'])
        self.assertEqual((snapshot['state'], snapshot['memory']), (1, 3))

    def test_rescheduling_preserves_program_and_checks_current_selection(self):
        profile_id = self.store.save_profile(sample())['id']
        self.order('load', memory=3, profile_id=profile_id)
        now = datetime.now(timezone.utc)
        first = self.order('schedule_start', memory=3, start_at=(now + timedelta(minutes=5)).isoformat())
        original = first['state']['scheduled_start']
        old_program = self.worker.scheduled['segments']
        writes = len(self.adapter.furnace.write_log)
        with self.assertRaisesRegex(ValueError, 'hora futura'):
            self.order('reschedule_start', schedule_id=original['id'], start_at=now.isoformat())
        self.assertEqual(self.worker.snapshot()['scheduled_start'], original)

        new_time = (now + timedelta(minutes=15)).isoformat()
        updated = self.order('reschedule_start', schedule_id=original['id'], start_at=new_time)['state']['scheduled_start']
        self.assertEqual((updated['memory'], updated['start_at']), (3, new_time))
        self.assertIs(self.worker.scheduled['segments'], old_program)
        self.assertEqual(len(self.adapter.furnace.write_log), writes)
        with self.assertRaisesRegex(ValueError, 'programación ha cambiado'):
            self.order('reschedule_start', schedule_id=original['id'], start_at=new_time)
        with self.assertRaisesRegex(ValueError, 'programación ha cambiado'):
            self.order('cancel_start', schedule_id=original['id'])
        self.assertEqual(self.worker.snapshot()['scheduled_start'], updated)
        self.order('cancel_start', schedule_id=updated['id'])
        self.assertIsNone(self.worker.snapshot()['scheduled_start'])

    def test_c01_adaptation_does_not_edit_library(self):
        p=sample();p['segments'][0]['temperature']=50
        p=self.store.save_profile(p)
        self.order('load',memory=2,profile_id=p['id'])
        self.assertEqual(self.adapter.furnace.segments(2)[0][0],25)
        self.assertEqual(self.store.get_profile(p['id'])['segments'][0]['temperature'],50)
        self.assertEqual(self.worker.snapshot()['state'],0)

    def test_active_program_matches_the_recorded_firing(self):
        state = self.order('run', memory=1)['state']
        program = self.store.firing(state['active_firing'])['snapshot']
        self.assertEqual(state['active_program'], program)
        state['active_program'][0]['temperature'] = 999
        self.assertEqual(self.order('pause')['state']['active_program'], program)
        self.assertNotIn('active_program', self.worker.snapshot(compact=True))
        self.assertIsNone(self.order('stop')['state']['active_program'])

    def test_no_memory_writes_while_running(self):
        p=self.store.save_profile(sample())
        self.order('run',memory=1)
        before=len(self.adapter.furnace.write_log)
        with self.assertRaises(ValueError): self.order('load',memory=1,profile_id=p['id'])
        with self.assertRaises(ValueError): self.order('select',memory=2)
        self.assertEqual(len(self.adapter.furnace.write_log),before)

    def test_lost_ack_confirms_without_repeating_command(self):
        self.order('run',memory=1)
        self.order('simulate',action='lost_ack')
        self.order('pause')
        writes=[v for addr,v,_ in self.adapter.furnace.write_log if addr==0xC4 and v==[3]]
        self.assertEqual(len(writes),1)
        self.assertEqual(self.worker.snapshot()['state'],2)
        self.assertTrue(any(e['kind']=='ack_recovered' for e in self.store.events()))

    def test_offline_does_not_record_fake_samples_and_recovers(self):
        self.order('run',memory=1)
        self.order('simulate',action='offline')
        time.sleep(.4)
        self.assertFalse(self.worker.snapshot()['online'])
        count=self.store.firings()[0]['samples']
        time.sleep(.2)
        self.assertEqual(self.store.firings()[0]['samples'],count)
        self.order('simulate',action='online')
        self.order('read')
        self.assertTrue(self.worker.snapshot()['online'])
        self.assertEqual(len(self.store.firings()),1)

    def test_external_buttons_observed_not_attributed(self):
        self.order('simulate',action='run')
        self.order('read')
        self.assertEqual(self.store.firings()[0]['origin'],'observed')
        self.order('simulate',action='pause')
        self.order('read')
        self.assertEqual(self.worker.snapshot()['state'],2)
        self.order('simulate',action='stop')
        self.order('read')
        events=self.store.events(self.store.firings()[0]['id'])
        self.assertTrue(all(e['origin']=='observed' for e in events if e['kind']=='state'))

    def test_single_worker_owns_all_rtu_requests(self):
        threads=set()
        read=self.adapter.read
        def traced(*args):
            threads.add(threading.get_ident());return read(*args)
        self.adapter.read=traced
        futures=[self.worker.submit('read') for _ in range(8)]
        for future in futures: future.result(4)
        self.assertEqual(threads,{self.worker.thread.ident})

    def test_invalid_decimal_scale_blocks_writes(self):
        read=self.adapter.read
        def decimal(address,count=1): return [1] if address==0xA3 else read(address,count)
        self.adapter.read=decimal
        before=len(self.adapter.furnace.write_log)
        with self.assertRaises(CommunicationError): self.order('run',memory=1)
        self.assertEqual(len(self.adapter.furnace.write_log),before)

    def test_bad_full_readback_blocks_run(self):
        p=self.store.save_profile(sample())
        read=self.adapter.read
        calls=0
        def corrupt(address,count=1):
            nonlocal calls
            values=read(address,count)
            if address==0 and count==40:
                calls+=1
                # Después del sondeo y lectura inicial de _load, corromper la verificación.
                if calls>=3: values[2]+=1
            return values
        self.adapter.read=corrupt
        with self.assertRaises(CommunicationError): self.order('load',memory=1,profile_id=p['id'])
        self.assertFalse(any(a==0xC4 and v==[1] for a,v,_ in self.adapter.furnace.write_log))

    def test_api_profiles_csv_roundtrip_and_validation(self):
        result=self.request('profiles','POST',sample('Ámbar / Fusión'))
        self.assertEqual(result['status'],201)
        ident=result['json']['id']
        response=self.request('profiles/'+ident+'/csv')
        self.assertEqual(response['headers']['Content-Disposition'],
                         "attachment; filename=\"Ambar - Fusion.csv\"; filename*=UTF-8''%C3%81mbar%20-%20Fusi%C3%B3n.csv")
        exported=response['body'].decode('utf-8-sig')
        self.assertEqual(self.request('profiles/import','POST',exported)['json']['skipped'], 1)
        self.store.delete_profile(ident)
        imported=self.request('profiles/import','POST',exported)
        self.assertEqual(imported['status'],201)
        self.assertEqual(imported['json']['name'], 'Ámbar / Fusión')
        self.assertEqual(imported['json']['segments'],result['json']['segments'])
        invalid=sample();invalid['segments'][0]['temperature']=1201
        self.assertEqual(self.request('profiles','POST',invalid)['status'],400)
        invalid=sample();invalid['segments'][0]['temperature']=True
        self.assertEqual(self.request('profiles','POST',invalid)['status'],400)
        self.assertEqual(self.request('profiles', 'POST', 'nombre=Ámbar')['status'], 400)

    def test_library_csv_preserves_profiles_with_the_same_name_and_imports_atomically(self):
        first = self.store.save_profile({**sample('Ámbar'), 'notes': 'Dos líneas\ncon, comas'})
        second_data = sample('Temporal')
        second_data['segments'][1]['temperature'] = 320
        second = self.store.save_profile(second_data)
        # Reproduce a library created before profile names were enforced.
        with self.store.lock, self.store.db:
            self.store.db.execute('UPDATE profiles SET name=? WHERE id=?', ('Ámbar', second['id']))
        second = self.store.get_profile(second['id'])
        first = self.store.set_favorite(first['id'], True)
        exported = self.request('profiles/csv')
        self.assertEqual(exported['headers']['Content-Disposition'], 'attachment; filename="biblioteca-curvas.csv"')
        malformed = exported['body'].decode('utf-8-sig').splitlines(keepends=True)
        result = self.request('profiles/import', 'POST', ''.join(malformed[:-1]))
        self.assertEqual(result['status'], 400)
        self.assertEqual(len(self.store.profiles()), 2)

        result = self.request('profiles/import', 'POST', exported['body'])
        self.assertEqual((result['status'], result['json']), (201, {'count': 0, 'replaced': 0, 'skipped': 2}))
        self.store.delete_profile(first['id'])
        self.store.delete_profile(second['id'])
        csv_text = exported['body'].decode('utf-8-sig')
        preview = self.request('profiles/import', 'POST', csv_text)['json']['conflict']
        self.assertEqual(self.store.profiles(), [])
        self.assertEqual(preview['suggested_name'], 'Ámbar (1)')
        decisions = {str(preview['index']): {'token': preview['token'], 'target': None, 'name': 'Ámbar'}}
        retry = self.request('profiles/import', 'POST', {'csv': csv_text, 'decisions': decisions})
        self.assertEqual(retry['json']['conflict']['rejected_name'], 'Ámbar')
        self.assertEqual(self.store.profiles(), [])
        decisions[str(preview['index'])]['name'] = 'Ámbar · rampa lenta'
        result = self.request('profiles/import', 'POST', {'csv': csv_text, 'decisions': decisions})
        self.assertEqual((result['status'], result['json']), (201, {'count': 2, 'replaced': 0, 'skipped': 0}))
        for actual, expected in zip(self.store.profiles(), [first, {**second, 'name': 'Ámbar · rampa lenta'}]):
            for field in ('name', 'notes', 'segments', 'favorite'):
                self.assertEqual(actual[field], expected[field])

    def test_profile_import_can_replace_a_homonym_and_rechecks_modified_targets(self):
        existing = self.store.save_profile(sample('Ámbar'))
        csv_text = self.request('profiles/'+existing['id']+'/csv')['body'].decode('utf-8-sig')
        csv_text = csv_text.replace('Ámbar,Prueba ficticia,1,', 'ámbar,Nueva descripción,1,')
        conflict = self.request('profiles/import', 'POST', csv_text)['json']['conflict']
        self.assertEqual([p['id'] for p in conflict['candidates']], [existing['id']])
        body = {'csv': csv_text, 'decisions': {'0': {'token': conflict['token'], 'target': existing['id']}}}
        self.store.save_profile({**sample('Ámbar'), 'notes': 'Cambiada desde otro cliente'}, ident=existing['id'])
        changed = self.request('profiles/import', 'POST', body)['json']['conflict']
        self.assertNotEqual(changed['token'], conflict['token'])
        body['decisions']['0']['token'] = changed['token']
        replaced = self.request('profiles/import', 'POST', body)['json']
        self.assertEqual(replaced['name'], 'Ámbar')
        self.assertEqual((replaced['id'], replaced['notes'], replaced['replaced']),
                         (existing['id'], 'Nueva descripción', 1))
        self.assertEqual(len(self.store.profiles()), 1)

    def replacement_batch(self, saved, library):
        batch = {'csv': library, 'decisions': {}, 'memory_choices': {}}
        for item in saved:
            conflict = self.request('profiles/import', 'POST', batch)['json']['conflict']
            self.assertEqual(conflict['candidates'][0]['id'], item['id'])
            batch['decisions'][str(conflict['index'])] = dict(token=conflict['token'], target=item['id'])
        return batch

    def test_import_offers_only_matching_memories_and_verifies_selected_one(self):
        saved = self.store.save_profile(sample())
        for memory in (2, 3):
            self.order('load', memory=memory, profile_id=saved['id'])
        single = self.request('profiles/'+saved['id']+'/csv')['body'].decode('utf-8-sig')
        batch = self.replacement_batch([saved], single.replace(',1,25,10', ',1,36,35'))
        before = len(self.adapter.furnace.write_log)
        offer = self.request('profiles/import', 'POST', batch)['json']['memory_offer']
        self.assertTrue(offer['available'])
        self.assertEqual([t['memory'] for t in offer['targets']], [2, 3])
        self.assertEqual(self.store.get_profile(saved['id']), saved)
        choice = batch['memory_choices'][saved['id']] = dict(token=offer['token'], slots=[1])
        self.assertEqual(self.request('profiles/import', 'POST', batch)['status'], 400)
        self.assertEqual(self.store.get_profile(saved['id']), saved)
        choice['slots'] = [2]
        result = self.request('profiles/import', 'POST', batch)['json']
        self.assertEqual(result['segments'][0]['minutes'], 35)
        self.assertEqual(len(self.adapter.furnace.write_log), before)
        proposal, = result['queued_memory_updates']
        self.assertEqual(proposal['memory'], 2)
        state = self.order('apply_memory_proposal', id=proposal['id'], generation=result['generation'],
                           expected=proposal['expected'])['state']
        self.assertEqual(state['state'], 0)
        self.assertEqual(state['memories'][2][0]['minutes'], 35)
        self.assertEqual(state['memories'][3][0]['minutes'], 10)
        self.assertEqual(state['memory_proposals'], [])

    def test_library_import_collects_all_choices_before_saving_and_can_omit_one(self):
        a = self.store.save_profile(sample('A'))
        other = sample('B')
        other['segments'][1]['temperature'] = 150
        b = self.store.save_profile(other)
        self.order('load', memory=1, profile_id=a['id'])
        self.order('load', memory=4, profile_id=b['id'])
        library = self.request('profiles/csv')['body'].decode('utf-8-sig')
        batch = self.replacement_batch([a, b], library.replace(',1,25,10', ',1,25,40'))
        offer = self.request('profiles/import', 'POST', batch)['json']['memory_offer']
        batch['memory_choices'][a['id']] = dict(token=offer['token'], slots=[1])
        second = self.request('profiles/import', 'POST', batch)['json']['memory_offer']
        self.assertEqual(second['id'], b['id'])
        self.assertEqual(self.store.profiles(), [a, b])
        self.assertEqual(self.worker.snapshot()['memory_proposals'], [])
        batch['memory_choices'][b['id']] = dict(token=second['token'], omit=True)
        result = self.request('profiles/import', 'POST', batch)['json']
        self.assertEqual((result['replaced'], result['conflicts_skipped']), (1, 1))
        self.assertEqual(self.store.get_profile(b['id']), b)
        self.assertEqual([p['memory'] for p in result['queued_memory_updates']], [1])

    def test_import_rechecks_memories_before_accepting_a_choice(self):
        saved = self.store.save_profile(sample())
        self.order('load', memory=2, profile_id=saved['id'])
        library = self.request('profiles/csv')['body'].decode('utf-8-sig')
        batch = self.replacement_batch([saved], library.replace(',1,25,10', ',1,25,35'))
        offer = self.request('profiles/import', 'POST', batch)['json']['memory_offer']
        batch['memory_choices'][saved['id']] = dict(token=offer['token'], slots=[2])
        self.order('load', memory=3, profile_id=saved['id'])
        again = self.request('profiles/import', 'POST', batch)['json']['memory_offer']
        self.assertNotEqual(again['token'], offer['token'])
        self.assertEqual([t['memory'] for t in again['targets']], [2, 3])
        self.assertEqual(self.store.get_profile(saved['id']), saved)
        self.assertEqual(self.worker.snapshot()['memory_proposals'], [])

    def test_import_library_only_and_no_memory_prompt_for_notes(self):
        saved = self.store.save_profile(sample())
        self.order('load', memory=2, profile_id=saved['id'])
        library = self.request('profiles/csv')['body'].decode('utf-8-sig').replace('Prueba ficticia', 'Notas')
        result = self.request('profiles/import', 'POST', self.replacement_batch([saved], library))['json']
        self.assertEqual(result['replaced'], 1)
        batch = self.replacement_batch([saved], library.replace(',1,25,10', ',1,25,42'))
        offer = self.request('profiles/import', 'POST', batch)['json']['memory_offer']
        batch['memory_choices'][saved['id']] = dict(token=offer['token'], slots=[])
        result = self.request('profiles/import', 'POST', batch)['json']
        self.assertEqual(result['segments'][0]['minutes'], 42)
        self.assertNotIn('queued_memory_updates', result)
        self.assertEqual(self.worker.snapshot()['memories'][2][0]['minutes'], 10)

    def test_curve_names_are_unique_for_edits_and_creation(self):
        base = self.store.save_profile(sample('Templado'))
        self.store.save_profile(sample('Templado (1)'))
        duplicate = self.request('profiles', 'POST', sample(' templado '))
        self.assertEqual((duplicate['status'], duplicate['json']['suggested_name']), (409, 'templado (2)'))
        rename = self.request('profiles/'+base['id'], 'PUT', sample('TEMPLADO (1)'))
        self.assertEqual((rename['status'], rename['json']['suggested_name']), (409, 'TEMPLADO (2)'))
        self.assertEqual(self.store.get_profile(base['id'])['name'], 'Templado')
        unchanged = self.request('profiles/'+base['id'], 'PUT', sample('Templado'))
        self.assertEqual(unchanged['status'], 200)

    def test_skip_pending_profile_conflicts_imports_the_rest_of_the_file(self):
        stored = [self.store.save_profile(sample(name)) for name in ('Ámbar', 'Vidrio')]
        changes = [self.store.save_profile({**sample(p['name']+' temporal'), 'notes': 'Del archivo'}) for p in stored]
        unique = self.store.save_profile(sample('Nueva'))
        library = self.request('profiles/csv')['body'].decode('utf-8-sig').replace(' temporal,', ',')
        for item in [*changes, unique]:
            self.store.delete_profile(item['id'])
        first = self.request('profiles/import', 'POST', library)['json']['conflict']
        self.assertEqual(len(self.store.profiles()), 2)

        payload = {'csv': library, 'skip_conflicts': True}
        result = self.request('profiles/import', 'POST', payload)
        self.assertEqual((result['status'], result['json']),
                         (201, {'count': 1, 'replaced': 0, 'skipped': 2, 'conflicts_skipped': 2}))
        self.assertEqual([self.store.get_profile(p['id']) for p in stored], stored)
        self.assertIn('Nueva', [p['name'] for p in self.store.profiles()])
        self.assertNotIn('conflict', result['json'])
        self.assertIsNotNone(first['token'])

    def test_offline_physical_memories_are_in_a_separate_read_only_snapshot(self):
        self.worker.close()
        simulator = self.worker._memory_source()
        self.worker.mode = 'physical'
        source = self.worker._memory_source()
        points = sample()['segments']
        stamp = '2026-12-24T17:51:04+00:00'
        self.store.observe_memories(source, {2: points}, stamp)
        self.store.observe_memories(simulator, {1: points}, stamp)
        state = self.request('state', headers={'QUERY_STRING': 'view=web'})['json']
        self.assertFalse(state['online'])
        self.assertEqual(state['last_memory_reads'], {'2': {'segments': points, 'read_at': stamp}})
        self.assertNotIn('last_memory_reads', self.worker.snapshot(compact=True))

    def test_retrying_a_profile_draft_keeps_one_curve_and_the_edited_name(self):
        segments = self.worker.snapshot()['memories'][4]
        draft = {'name': 'Copia de memoria 4', 'segments': segments, 'creation_id': 'a' * 32}
        first = self.request('profiles', 'POST', draft)
        self.assertEqual(first['status'], 201)
        draft['name'] = ' Zz '
        retried = self.request('profiles', 'POST', draft)
        self.assertEqual(retried['status'], 201)
        self.assertEqual(retried['json']['name'], 'Zz')
        self.assertEqual(retried['json']['id'], first['json']['id'])
        self.assertEqual(self.request('profiles')['json'], [retried['json']])

        edited = self.request('profiles/' + first['json']['id'], 'PUT', {'name': 'Renombrada', 'segments': segments})
        self.assertEqual(self.request('profiles')['json'], [edited['json']])
        invalid = self.request('profiles', 'POST', {**draft, 'creation_id': 'inválido'})
        self.assertEqual(invalid['status'], 400)
        separate = self.request('profiles', 'POST', {'name': 'Zz', 'segments': segments})
        self.assertNotEqual(first['json']['id'], separate['json']['id'])
        self.assertEqual(len(self.request('profiles')['json']), 2)

    def test_import_invalid_rows_is_atomic(self):
        data='timestamp,pv,sv,state,step,minutes,memory\n2026-11-15T10:00:00+00:00,25,30,1,1,0,1\n2026-11-15T10:01:00,26,30,1,1,1,1\n'
        self.assertEqual(self.request('firings/import','POST',data)['status'],400)
        self.assertEqual(self.store.firings(),[])
        self.assertEqual(self.request('firings/import','POST','wrong,header\n1,2')['status'],400)

    def test_auth_csrf_host_and_versions(self):
        self.assertEqual(self.request('state')['json']['version'],__version__)
        self.assertEqual(self.request('profiles','POST',sample(),{'HTTP_X_CJD_REQUEST':''})['status'],403)
        self.assertEqual(self.request('profiles','POST',sample(),{'HTTP_ORIGIN':'https://example.org'})['status'],403)
        self.assertEqual(self.request('state',headers={'HTTP_HOST':'attacker.example'})['status'],403)
        self.app.token='test-token-1234567890123456789'
        self.assertEqual(self.request('state')['status'],401)
        self.assertEqual(self.request('state',headers={'HTTP_AUTHORIZATION':'Bearer '+self.app.token})['status'],200)

    def test_backup_settings_access_and_validation(self):
        private = {'REMOTE_ADDR': '127.0.0.1'}
        public = {'REMOTE_ADDR': '203.0.113.1'}
        route = 'backup/settings'
        policy = dict(days=7, keep=3, updates=14)
        self.assertEqual(self.request(route, headers=public)['status'], 403)
        self.assertEqual(self.request(route, 'PUT', policy, public)['status'], 403)
        self.assertEqual(self.request(route, 'PUT', policy, {**private, 'HTTP_ORIGIN':'http://example.org'})['status'], 403)
        self.assertEqual(self.request('backup/latest', headers=private)['status'], 404)
        self.assertEqual(self.request(route, 'PUT', policy, private)['json'], policy)
        for bad in [{}, dict(policy, days=True), dict(policy, keep=-1), dict(policy, updates='0'),
                    dict(policy, path='/tmp'), dict(policy, days=4)]:
            self.assertEqual(self.request(route, 'PUT', bad, private)['status'], 400)
        info = self.request(route, headers=private)['json']
        self.assertGreater(info['database'], 0)
        self.assertGreaterEqual(info['total'], info['free'])
        self.assertEqual(info['policy'], policy)

    def test_backup_selection_never_removes_active_database_or_symlinks(self):
        private = {'REMOTE_ADDR': '127.0.0.1'}
        public = {'REMOTE_ADDR': '203.0.113.1'}
        directory = Path(self.temp.name)
        name = 'cjd.pre-update-20261230T120000000000Z.bak'
        other = 'cjd.auto-20261230T120000000000Z.sqlite3'
        link = 'cjd.pre-update-20261230T120001000000Z.bak'
        self.store.backup(directory/name)
        self.store.backup(directory/other)
        (directory/link).symlink_to(self.store.path)
        listed = self.request('backup/files', headers=private)
        self.assertEqual({row['name'] for row in listed['json']}, {name,other})
        for forbidden in ('cjd.sqlite3', '../cjd.sqlite3', link):
            self.assertEqual(self.request('backup/files','DELETE',{'files':[name,forbidden]},private)['status'],400)
            self.assertTrue((directory/name).exists())
        self.assertEqual(self.request('backup/files','DELETE',{'files':[name]},public)['status'],403)
        report = self.request('backup/files','DELETE',{'files':[name]},private)
        self.assertEqual(report['json'], {'removed':[name],'failed':[]})
        self.assertTrue((directory/other).exists())
        self.assertTrue(self.store.path.exists())

    def test_peer_origin_only_allows_summary_and_updates(self):
        peer = 'http://127.0.0.1:8090'
        self.app.oven = {'name':'Actual','peers':[{'name':'Otro','url':peer+'/'}]}
        private = {'REMOTE_ADDR':'127.0.0.1','HTTP_ORIGIN':peer}
        summary = self.request('oven-summary', headers=private)
        self.assertEqual(summary['headers']['Access-Control-Allow-Origin'],peer)
        self.assertNotIn('memories',summary['json'])
        self.assertIsNotNone(summary['json']['timestamp'])
        self.assertIn(summary['json']['step'], range(1,21))
        self.assertIn(summary['json']['memory'], range(1,5))
        self.assertNotIn('Access-Control-Allow-Origin',self.request('state',headers=private)['headers'])
        preflight = self.request('update/check','OPTIONS',headers={**private,'HTTP_ACCESS_CONTROL_REQUEST_METHOD':'POST'})
        self.assertEqual(preflight['status'],200)
        self.assertEqual(preflight['headers']['Access-Control-Allow-Origin'],peer)
        rejected = self.request('update/check','POST',{},headers={**private,'HTTP_ORIGIN':'http://external.example'})
        self.assertEqual(rejected['status'],403)
        self.assertNotIn('Access-Control-Allow-Origin',rejected['headers'])
        delete = self.request('backup/files','DELETE',{'files':['cjd.sqlite3']},private)
        self.assertEqual(delete['status'],403)

    def test_panel_serves_distinct_mp3_alerts(self):
        policy = self.request('/')['headers']['Content-Security-Policy']
        self.assertIn(" media-src 'self' blob:;", policy)
        names = ('cjd-temperature', 'cjd-notice', 'cjd-voice-panel', 'cjd-voice-modbus',
                 'cjd-voice-mqtt', 'cjd-voice-schedule', 'cjd-voice-finished',
                 'cjd-voice-power-lost', 'cjd-voice-interruption')
        recordings = set()
        for name in names:
            response = self.request(f'/{name}.mp3')
            self.assertEqual(response['status'], 200, name)
            self.assertEqual(response['headers']['Content-Type'], 'audio/mpeg', name)
            recordings.add(response['body'])
        self.assertEqual(len(recordings), len(names))
        self.assertEqual(self.request('/cjd-voice-unknown.mp3')['status'], 404)

    def test_periodic_backup_download_includes_photos(self):
        from datetime import datetime, timezone
        private = {'REMOTE_ADDR': '127.0.0.1'}
        saved = self.store.start('Foto', 1, sample()['segments'], 'app')
        self.store.finish(saved)
        jpeg = bytes.fromhex('ffd8 ffc0 000b 08 0001 0001 01 011100 ffd9')
        self.request('firings/'+saved+'/photo', 'PUT', jpeg, {'CONTENT_TYPE':'image/jpeg'})
        self.app.backups.save(dict(days=1, keep=3, updates=0))
        self.app.backups.run_due(datetime.now(timezone.utc))
        info = self.request('backup/settings', headers=private)['json']
        self.assertEqual((info['photos'], info['photo_bytes']), (1, len(jpeg)))
        self.assertEqual(info['periodic']['count'], 1)
        self.assertEqual(self.request('backup/latest', headers={'REMOTE_ADDR':'203.0.113.1'})['status'], 403)
        download = self.request('backup/latest', headers=private)
        self.assertEqual(download['status'], 200)
        backup = Path(self.temp.name)/'download.sqlite3'
        backup.write_bytes(download['body'])
        with closing(sqlite3.connect(backup)) as copied:
            self.assertEqual(copied.execute('SELECT photo FROM firing_photos').fetchone()[0], jpeg)
        self.store.restore_backup(backup)
        self.assertEqual(self.request('firings/'+saved+'/photo')['body'], jpeg)

    def test_backup_is_consistent(self):
        p=self.store.save_profile(sample())
        self.order('run',memory=1)
        response=self.request('backup')
        backup=Path(self.temp.name)/'backup.sqlite3';backup.write_bytes(response['body'])
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(db.execute('SELECT id FROM profiles').fetchone()[0],p['id'])
            self.assertEqual(db.execute('SELECT count(*) FROM firings').fetchone()[0],1)

    def test_backup_restore_preserves_previous_database_and_restores_history(self):
        original = self.store.save_profile(sample('Curva de la copia'))
        firing = self.store.start('Cocción de la copia', 1, original['segments'], 'app')
        self.store.finish(firing)
        backup = self.request('backup')['body']
        self.store.update_firing(firing, {'name': 'Edición posterior', 'notes': ''})
        self.store.save_profile(sample('Curva añadida después'))
        headers = {'CONTENT_TYPE': 'application/vnd.sqlite3'}
        result = self.request('backup', 'POST', backup, headers)
        self.assertEqual(result['status'], 200, result['json'])
        self.assertEqual([p['name'] for p in self.store.profiles()], ['Curva de la copia'])
        self.assertEqual(self.store.firing(firing)['name'], 'Cocción de la copia')
        previous = self.store.path.parent / result['json']['previous_backup']
        with closing(sqlite3.connect(previous)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM profiles').fetchone()[0], 2)
        # A Modbus reconnection may be recorded immediately after the restore.
        self.assertEqual(sum(event['kind'] == 'backup_restored' for event in self.store.events()), 1)

    def test_backup_restore_rejects_invalid_files_and_active_firings(self):
        original = self.store.save_profile(sample('Conservar'))
        headers = {'CONTENT_TYPE': 'application/vnd.sqlite3'}
        self.assertEqual(self.request('backup', 'POST', b'archivo invalido', headers)['status'], 400)
        backup = self.request('backup')['body']
        self.order('run', memory=1)
        self.assertEqual(self.request('backup', 'POST', backup, headers)['status'], 400)
        self.assertEqual(self.store.profiles()[0]['id'], original['id'])

    def test_backup_restore_reloads_simulator_memories(self):
        self.worker.adapter_factory = lambda mode: SimulatedRTU(store=self.store)
        segments = [(25 + index, 10 if index < 19 else 0) for index in range(20)]
        self.store.save_simulator_memory(1, segments)
        backup = self.request('backup')['body']
        self.store.save_simulator_memory(1, [(50, 0)] * 20)
        result = self.request('backup', 'POST', backup, {'CONTENT_TYPE': 'application/vnd.sqlite3'})
        self.assertEqual(result['status'], 200, result['json'])
        self.order('read')
        self.assertEqual(self.worker.snapshot()['memories'][1][0], {'temperature': 25, 'minutes': 10})

    def test_favorite_changes_order_and_survives_profile_edits(self):
        first = self.store.save_profile(sample('Alfa'))
        last = self.store.save_profile(sample('Zeta'))
        path = 'profiles/' + last['id'] + '/favorite'
        response = self.request(path, 'PUT', {'favorite': True})
        self.assertTrue(response['json']['favorite'])
        self.assertEqual(self.store.profiles()[0]['id'], last['id'])
        saved = self.store.save_profile(sample('Zeta editada'), last['id'])
        self.assertTrue(saved['favorite'])
        self.assertFalse(self.request(path, 'PUT', {'favorite': False})['json']['favorite'])
        self.assertEqual(self.store.profiles()[0]['id'], first['id'])

    def test_firing_photo_is_separate_and_included_in_backup(self):
        saved = self.store.start('Foto', 1, sample()['segments'], 'app')
        path = 'firings/'+saved+'/photo'
        jpeg = bytes.fromhex('ffd8 ffc0 000b 08 0001 0001 01 011100 ffd9')
        request = {'CONTENT_TYPE': 'image/jpeg'}
        self.assertEqual(self.request(path, 'PUT', jpeg, request)['status'], 400)
        self.store.finish(saved)
        self.assertEqual(self.request(path, 'PUT', jpeg, request)['status'], 200)
        detail = self.request('firings/'+saved, headers={'QUERY_STRING':'view=chart'})['json']
        self.assertTrue(detail['has_photo'])
        self.assertNotIn('photo', detail)
        self.assertEqual(self.request(path)['body'], jpeg)
        backup = Path(self.temp.name)/'backup.sqlite3'
        self.store.backup(backup)
        with closing(sqlite3.connect(backup)) as copied:
            self.assertEqual(copied.execute('SELECT photo FROM firing_photos').fetchone()[0], jpeg)
        self.assertEqual(self.request(path, 'PUT', b'bad', request)['status'], 400)
        self.assertEqual(self.request(path, 'PUT', b'x'*500001, request)['status'], 413)
        self.assertEqual(self.request(path, 'DELETE')['status'], 200)
        self.assertEqual(self.request(path)['status'], 404)

    def test_create_profile_from_memory_queues_only_selected_slot_once(self):
        state = self.worker.snapshot()
        baseline = state['memories'][2]
        body = dict(name='Nueva copia', creation_id='a'*32, segments=[dict(s) for s in baseline],
                    memory_updates=[2], mode_generation=state['mode_generation'],
                    memory_origin=dict(memory=2, baseline=baseline, source=state['memory_source']))
        body['segments'][0]['minutes'] = 35
        result = self.request('profiles', 'POST', body)
        self.assertEqual(result['status'], 201)
        proposal, = result['json']['queued_memory_updates']
        self.assertEqual(proposal['memory'], 2)
        self.assertEqual(self.request('profiles', 'POST', body)['json']['id'], result['json']['id'])
        pending, = self.worker.snapshot()['memory_proposals']
        self.assertEqual(pending['id'], proposal['id'])
        self.assertEqual(self.worker.snapshot()['memories'][2], baseline)
        self.assertEqual(pending['program'], body['segments'])

    def test_edit_can_update_a_matching_memory_without_starting_the_oven(self):
        saved = self.store.save_profile(sample("Curva enlazada"))
        self.order('load', memory=2, profile_id=saved['id'])
        path = 'profiles/'+saved['id']
        options = self.request(path+'/memory-targets')['json']
        self.assertTrue(options['available'])
        self.assertIn(2, [item['memory'] for item in options['targets']])
        modified = sample('Curva enlazada')
        modified['segments'][0]['minutes'] = 35
        edited = self.request(path, 'PUT', dict(modified, memory_updates=[2],
                             expected_profile_version=options['version'], mode_generation=options['generation']))
        self.assertEqual(edited['status'], 200)
        item = edited['json']['queued_memory_updates'][0]
        self.assertEqual(self.worker.snapshot()['memories'][2][0]['minutes'], 10)
        result = self.request('commands', 'POST', dict(operation='apply_memory_proposal', id=item['id'],
                              generation=options['generation'], expected=item['expected']))
        self.assertEqual(result['status'], 200)
        state = result['json']['state']
        self.assertEqual(state['state'], 0)
        self.assertEqual(state['memories']['2'][0]['minutes'], 35)
        self.assertEqual(state['memory_proposals'], [])

    def test_terminal_point_and_empty_curve_rejected(self):
        p=sample();p['segments'][-1]['minutes']=1
        with self.assertRaises(ValueError): profile(p)
        p=sample()
        for s in p['segments']:s['minutes']=0
        with self.assertRaises(ValueError): profile(p)

    def test_run_requires_explicit_memory_and_separate_load(self):
        before=len(self.adapter.furnace.write_log)
        self.assertEqual(self.request('commands','POST',{'operation':'run'})['status'],400)
        p=self.store.save_profile(sample())
        self.assertEqual(self.request('commands','POST',{'operation':'run','memory':1,'profile_id':p['id']})['status'],400)
        self.assertEqual(len(self.adapter.furnace.write_log),before)

    def test_library_run_checks_destination_and_records_selected_profile(self):
        saved = self.store.save_profile(sample("Curva elegida"))
        state = self.worker.snapshot()
        selection = dict(memory=3, profile_id=saved['id'], expected_program=saved['segments'],
                         expected_memory=state['memories'][3], mode_generation=state['mode_generation'])
        writes = len(self.adapter.furnace.write_log)
        with self.assertRaisesRegex(ValueError, 'destino cambió'):
            self.order('run_library', **{**selection, 'expected_memory': state['memories'][3][1:]})
        self.assertEqual(len(self.adapter.furnace.write_log), writes)
        self.order('run_library', **selection)
        firing = self.store.firing(self.worker.active)
        self.assertEqual(firing['name'], saved['name'])
        self.assertEqual(firing['snapshot'][1:], saved['segments'][1:])
        self.assertEqual(self.store.get_profile(saved['id'])['segments'], saved['segments'])

    def test_repeat_runs_the_historical_snapshot_and_adapts_c01(self):
        saved = self.store.save_profile(sample("Curva original"))
        ident = self.store.start("Hornada anterior", 1, saved['segments'], 'app')
        self.store.finish(ident)
        self.store.delete_profile(saved['id'])
        current = self.worker.snapshot()
        selection = dict(memory=4, firing_id=ident, expected_program=saved['segments'],
                         expected_memory=current['memories'][4], mode_generation=current['mode_generation'])
        writes = len(self.adapter.furnace.write_log)
        with self.assertRaisesRegex(ValueError, 'programa elegido cambió'):
            self.order('repeat_firing', **{**selection, 'expected_program': []})
        self.assertEqual(len(self.adapter.furnace.write_log), writes)
        self.order('repeat_firing', **selection)
        fired = self.store.firing(self.worker.active)
        self.assertEqual(fired['name'], 'Hornada anterior')
        self.assertEqual(fired['snapshot'][1:], saved['segments'][1:])
        self.assertEqual(fired['snapshot'][0]['temperature'], current['pv'])
        self.assertEqual(self.store.firing(ident)['snapshot'], saved['segments'])
        self.assertEqual(self.store.profiles(), [])

    def test_repeat_schedule_keeps_the_historical_program(self):
        program = sample()['segments']
        ident = self.store.start("Programa histórico", 1, program, 'app')
        current = self.worker.snapshot()
        selection = dict(memory=4, firing_id=ident, expected_program=program,
                         expected_memory=current['memories'][4], mode_generation=current['mode_generation'])
        start = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        with self.assertRaisesRegex(ValueError, 'cocción cerrada'):
            self.order('schedule_start', **selection, start_at=start)
        self.store.finish(ident)
        pending = self.order('schedule_start', **selection, start_at=start)['state']['scheduled_start']
        self.assertEqual(pending['program'], program)
        self.assertEqual(pending['profile_name'], 'Programa histórico')

    def test_android_access_records_once_and_uses_only_the_actual_peer(self):
        options = dict(REMOTE_ADDR='100.72.33.44', HTTP_X_FORWARDED_FOR='100.11.22.33')
        body = {'session': 'a' * 32, 'alias': 'Marta'}
        with patch('cjd_panel.server.subprocess.check_output',
                   return_value=b'{"Node":{"Name":"dodo-phone.example.ts.net."}}') as whois:
            for _ in range(2):
                response = self.request('access/android', 'POST', body, options)
                self.assertEqual(response['status'], 200)
            self.assertEqual(self.request('access/android', 'POST', {'session': 'b' * 32},
                             {**options, 'REMOTE_ADDR': '127.0.0.1'})['status'], 200)
            whois.assert_called_once()
            self.assertEqual(whois.call_args.args[0][-1], '100.72.33.44')
        accesses = [event['message'] for event in self.store.events() if event['kind']=='android_access']
        self.assertEqual(accesses, ['Acceso desde la app Android.', 'Acceso desde la app Android · Marta · dodo-phone (100.72.33.44).'])

    def test_loopback_panel_accepts_only_validated_proxy_for_remote_hosts(self):
        headers = {'HTTP_HOST': '100.81.107.89:8080', 'REMOTE_ADDR': '127.0.0.1'}
        self.app = Application(self.worker, self.store, token='clave')
        for metadata in ({}, {'HTTP_X_FORWARDED_FOR': '100.72.33.44'},
                         {'cjd.tailscale_peer': '192.168.1.7'}):
            self.assertEqual(self.request('/healthz', headers={**headers, **metadata})['status'], 403)
        validated = {**headers, 'cjd.tailscale_peer': '100.72.33.44'}
        self.assertEqual(self.request('/healthz', headers=validated)['status'], 200)
        self.assertEqual(self.request('state', headers=validated)['status'], 401)

    def test_browser_access_records_only_tailscale_sessions(self):
        path = 'access/browser'
        normal = {'REMOTE_ADDR': '127.0.0.1', 'HTTP_X_FORWARDED_FOR': '100.72.33.44'}
        forwarded = {**normal, 'cjd.tailscale_peer': '100.72.33.44'}
        self.assertFalse(self.request('state', headers={**normal, 'QUERY_STRING': 'view=web'})['json']['tailscale_client'])
        self.assertTrue(self.request('state', headers={**forwarded, 'QUERY_STRING': 'view=web'})['json']['tailscale_client'])
        self.assertFalse(self.request(path, 'POST', {'session': 'a' * 32}, normal)['json']['registered'])
        with patch('cjd_panel.server.subprocess.check_output',
                   return_value=b'{"Node":{"Name":"portatil.example.ts.net."}}') as whois:
            for _ in range(2):
                response = self.request(path, 'POST', {'session': 'a' * 32}, forwarded)
                self.assertTrue(response['json']['registered'])
            whois.assert_called_once()
        with patch('cjd_panel.server.subprocess.check_output', side_effect=OSError):
            self.request(path, 'POST', {'session': 'b' * 32}, {'REMOTE_ADDR': '100.72.33.45'})
        accesses = [event['message'] for event in self.store.events() if event['kind'] == 'browser_access']
        self.assertEqual(accesses, ['Acceso desde navegador · 100.72.33.45.',
                                    'Acceso desde navegador · portatil (100.72.33.44).'])

    def test_android_access_from_proxy_uses_the_forwarded_socket_address(self):
        server = Mock(base_environ={
            'SERVER_NAME': 'localhost', 'SERVER_PORT': '8082', 'SCRIPT_NAME': '',
        })
        server.get_app.return_value = self.app

        def post(header, session):
            body = json.dumps({'session': session}).encode()
            request = (f'POST /api/access/android HTTP/1.1\r\nHost: localhost\r\n'
                       f'Content-Type: application/json\r\nContent-Length: {len(body)}\r\n'
                       f'X-CJD-Request: 1\r\nX-Forwarded-For: 100.11.22.33\r\n\r\n').encode()
            client = Mock()
            client.makefile.return_value = io.BytesIO(header + request + body)
            TailscaleProxyRequestHandler(client, ('127.0.0.1', 12345), server)
            return b''.join(call.args[0] for call in client.sendall.call_args_list)

        def proxy_header(family, ip):
            address = ip_address(ip).packed
            payload = address * 2 + b'\x1f\x90' * 2
            return b'\r\n\r\n\0\r\nQUIT\n!' + bytes([family]) + len(payload).to_bytes(2, 'big') + payload

        self.assertEqual(post(b'', 'c' * 32), b'')
        self.assertEqual(post(proxy_header(0x11, '192.168.10.1'), 'd' * 32), b'')
        with patch('cjd_panel.server.subprocess.check_output',
                   return_value=b'{"Node":{"Name":"dodo-phone.example.ts.net."}}') as whois:
            response = post(proxy_header(0x11, '100.72.33.44'), 'e' * 32)
            self.assertIn(b'200 OK', response)
            self.assertEqual(whois.call_args.args[0][-1], '100.72.33.44')
        with patch('cjd_panel.server.subprocess.check_output', side_effect=OSError):
            self.assertIn(b'200 OK', post(proxy_header(0x21, 'fd7a:115c:a1e0::44'), 'f' * 32))
        accesses = [event['message'] for event in self.store.events() if event['kind'] == 'android_access']
        self.assertEqual(accesses, ['Acceso desde la app Android · fd7a:115c:a1e0::44.',
                                    'Acceso desde la app Android · dodo-phone (100.72.33.44).'])

    def test_update_without_password_on_private_network_only(self):
        class Updater:
            def snapshot(self, state):
                return {"version": "0.7.99"}

            def start(self, version, *, offline_id=None):
                self.started = version
                self.offline_id = offline_id

            def check_now(self):
                return {"version": "0.7.99", "update_idle": True}

        self.app = Application(self.worker, self.store, host="0.0.0.0", updater=Updater())
        request = {'HTTP_HOST': '100.81.107.89:8081', 'REMOTE_ADDR': '127.0.0.1'}
        self.assertEqual(self.request('state', headers=request)['json']['update']['version'], '0.7.99')
        result = self.request('update', 'POST', {'version': '0.7.99'},
                              {**request, 'HTTP_ORIGIN': 'http://100.81.107.89:8081'})
        self.assertEqual(result['status'], 200)
        self.assertEqual(self.request('update/check', 'POST', {}, request)['json']['version'], '0.7.99')
        for invalid in (True, '', None, 'invalido'):
            self.assertEqual(self.request('update', 'POST', {'version': '0.7.99', 'confirm_offline': invalid}, request)['status'], 400)
        confirmed = {'version': '0.7.99', 'confirm_offline':'a'*32}
        self.assertEqual(self.request('update', 'POST', confirmed, request)['status'], 200)
        self.assertEqual(self.app.updater.offline_id, confirmed['confirm_offline'])
        for headers in [
            {**request, 'HTTP_HOST': 'panel.example.com'},
            {**request, 'REMOTE_ADDR': '8.8.8.8'},
            {**request, 'HTTP_ORIGIN': 'https://otro.example.com'},
            {**request, 'HTTP_X_CJD_REQUEST': ''},
        ]:
            self.assertEqual(self.request('update', 'POST', {'version': '0.7.99'}, headers)['status'], 403)
            self.assertEqual(self.request('update', 'POST', confirmed, headers)['status'], 403)
            self.assertEqual(self.request('update/check', 'POST', {}, headers)['status'], 403)

    def test_firing_metadata_and_deletion(self):
        self.order('run',memory=1)
        ident=self.store.firings()[0]['id']
        self.assertEqual(self.request('firings/'+ident,'DELETE')['status'],400)
        result=self.request('firings/'+ident,'PUT',{'name':'Prueba azul','notes':'Superficie homogénea'})
        self.assertEqual(result['status'],200)
        original=self.store.firing(ident)['curve_name']
        self.order('stop')
        result=self.request('firings/'+ident)['json']
        self.assertEqual(result['notes'],'Superficie homogénea')
        self.assertEqual(result['curve_name'],original)
        self.assertEqual(self.request('firings/'+ident,'PUT',{'name':'','notes':''})['status'],400)
        self.assertEqual(self.request('firings/'+ident,'DELETE')['status'],200)
        self.assertEqual(self.store.firings(),[])
        with self.store.lock:
            self.assertEqual(self.store.db.execute('SELECT count(*) FROM readings').fetchone()[0],0)
            self.assertEqual(self.store.db.execute('SELECT count(*) FROM events WHERE firing_id=?',(ident,)).fetchone()[0],0)

    def test_metrics_use_all_readings_before_chart_reduction(self):
        from datetime import datetime,timedelta,timezone
        ident=self.store.start('Histórico',1,sample()['segments'],'import')
        base=datetime(2026,11,15,tzinfo=timezone.utc)
        rows=[(ident,(base+timedelta(seconds=i)).isoformat(timespec='milliseconds'),1200 if i==1 else 25,25,1,1,0,1) for i in range(4001)]
        with self.store.lock,self.store.db:
            self.store.db.executemany('INSERT INTO readings(firing_id,timestamp,pv,sv,state,step,minutes,memory) VALUES(?,?,?,?,?,?,?,?)',rows)
        data=self.store.firing(ident,chart=True)
        self.assertLess(len(data['readings']),2002)
        self.assertEqual(max(r['pv'] for r in data['readings']),25)
        self.assertEqual(data['statistics']['pv_max'],1200)
        self.assertAlmostEqual(data['statistics']['mean_abs_deviation'],1175/4001)
        self.assertEqual(data['statistics']['duration_seconds'],4000)
        self.assertEqual(data['statistics']['continuity_percent'],100)
        compressed = self.request('firings/'+ident, headers={'HTTP_ACCEPT_ENCODING':'br, gzip;q=0.8'})
        self.assertEqual(compressed['headers']['Content-Encoding'], 'gzip')
        self.assertEqual(compressed['headers']['Vary'], 'Accept-Encoding')
        self.assertEqual(compressed['json'], data)
        identity = self.request('firings/'+ident, headers={'HTTP_ACCEPT_ENCODING':'gzip;q=0'})
        self.assertNotIn('Content-Encoding', identity['headers'])
        self.assertEqual(identity['json'], data)
        self.assertLess(len(compressed['body']), len(identity['body']))

    def test_compact_chart_caches_closed_data_and_keeps_metadata_current(self):
        header = ','.join(CSV_FIELDS)
        source = f'{header}\n2026-11-15T00:00:00+00:00,25,30,1,1,0,1\n2026-11-15T00:00:01+00:00,27,32,1,1,7,1\n'
        ident = self.request('firings/import', 'POST', source)['json']['id']
        path = 'firings/' + ident
        query = {'QUERY_STRING': 'view=chart'}
        with patch('cjd_panel.store.summarize', wraps=summarize) as calculate:
            first = self.request(path, headers=query)['json']
            self.assertEqual(first['points'], [[0, 25, 30, 0, 0], [1, 27, 32, 0, 7]])
            self.assertNotIn('readings', first)
            self.assertEqual(first['statistics']['samples'], 2)
            self.request(path, 'PUT', {'name': 'Curva recuperada', 'notes': 'Observaciones'})
            self.store.event('review', 'app', 'Revisada', ident)
            reopened = self.request(path, headers=query)['json']
            self.assertEqual(reopened['name'], 'Curva recuperada')
            self.assertEqual(reopened['events'][0]['message'], 'Revisada')
            self.assertEqual(reopened['points'], first['points'])
            calculate.assert_called_once()
        self.assertEqual(len(self.request(path)['json']['readings']), 2)
        self.assertEqual(len(list(csv.DictReader(io.StringIO(self.request(path+'/csv')['body'].decode('utf-8-sig'))))), 2)
        self.request(path, 'DELETE')
        self.assertEqual(self.request(path, headers=query)['status'], 404)

    def test_compact_chart_updates_a_firing_still_in_progress(self):
        ident = self.store.start('En curso', 1, sample()['segments'], 'app')
        path = 'firings/' + ident
        query = {'QUERY_STRING': 'view=chart'}
        stamp = self.request(path, headers=query)['json']['started_at']
        state = {'timestamp': stamp, 'pv': 25, 'sv': 30, 'state': 1, 'step': 1, 'minutes': 0, 'memory': 1}
        self.store.record(ident, state)
        self.assertEqual(self.request(path, headers=query)['json']['points'], [[0, 25, 30, 0, 0]])
        next_stamp = (datetime.fromisoformat(stamp) + timedelta(seconds=1)).isoformat()
        self.store.record(ident, {**state, 'timestamp': next_stamp, 'pv': 26})
        updated = self.request(path, headers=query)['json']
        self.assertEqual(updated['points'], [[0, 25, 30, 0, 0], [1, 26, 30, 0, 0]])
        self.assertEqual(updated['statistics']['samples'], 2)

    def test_unknown_command_writes_nothing(self):
        before=len(self.adapter.furnace.write_log)
        self.assertEqual(self.request('commands','POST',{'operation':'destroy'})['status'],400)
        self.assertEqual(len(self.adapter.furnace.write_log),before)


class RecoveryTest(unittest.TestCase):
    def test_restart_preserves_library_and_marks_session_interrupted(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'test.sqlite3'
            s=Store(path);p=s.save_profile(sample());ident=s.start('Ensayo',1,p['segments'],'app');s.close()
            s=Store(path)
            try:
                self.assertEqual(s.get_profile(p['id'])['name'],'Ensayo')
                f=s.firing(ident)
                self.assertEqual(f['status'],'interrupted')
                self.assertIsNotNone(f['ended_at'])
                self.assertEqual(f['events'][0]['kind'],'interrupted')
            finally:s.close()

    def test_restart_restores_simulator_memories_and_their_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.sqlite3'
            backup = Path(directory) / 'backup.sqlite3'
            with closing(Store(path)) as store:
                adapter = SimulatedRTU(store=store)
                with closing(Worker(adapter, store, interval=.05)) as worker:
                    worker.start()
                    worker.submit('read').result(3)
                    default_memories = worker.snapshot()['memories']
                    curve = store.save_profile(sample())
                    adapter.simulate('lost_ack')
                    worker.submit('load', {'profile_id': curve['id'], 'memory': 2}).result(5)
                    custom_segments = sample()['segments']
                    custom_segments[1] = {'temperature': 555, 'minutes': 23}
                    worker.submit('load_segments', {'segments': custom_segments, 'memory': 4}).result(5)
                    # A later C01-only write must also be included in the saved registers.
                    self.assertEqual(worker.snapshot()['memories'][2], curve['segments'])
                with closing(SimulatedRTU(store=store)) as adapter:
                    adapter.write(MEMORIES[2], [178])
                    self.assertEqual(adapter.read(MEMORIES[2]), [178])
                store.backup(backup)

            expected = {**default_memories,
                        2: [{'temperature': 178, 'minutes': curve['segments'][0]['minutes']}, *curve['segments'][1:]],
                        4: custom_segments}
            for database in (path, backup):
                with self.subTest(database=database.name), closing(Store(database)) as store:
                    with closing(Worker(SimulatedRTU(store=store), store, interval=.05)) as worker:
                        worker.start()
                        worker.submit('read').result(3)
                        state = worker.snapshot()
                        self.assertEqual(state['memories'], expected)
                        self.assertEqual(state['state'], 0)
                        self.assertEqual(store.get_profile(curve['id']), curve)

    def test_simulator_rejects_memory_write_when_persistence_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            with closing(Store(Path(directory) / 'test.sqlite3')) as store:
                with closing(SimulatedRTU(store=store)) as adapter:
                    address = MEMORIES[1]
                    previous = adapter.read(address, 40)
                    with store.db:
                        store.db.execute('''CREATE TRIGGER fail_write BEFORE INSERT ON simulator_memories
                                          BEGIN SELECT RAISE(ABORT, 'Simulated storage error'); END''')
                    with self.assertLogs('cjd_panel.modbus', level='ERROR'):
                        with self.assertRaisesRegex(CommunicationError, 'Excepción Modbus 4'):
                            adapter.write(address, [178])
                    self.assertEqual(adapter.read(address, 40), previous)
                    self.assertEqual(store.simulator_memories(), {})
                    with store.db:
                        store.db.execute('DROP TRIGGER fail_write')
                    adapter.write(address, [178])
                    self.assertEqual(adapter.read(address, 40), [178, *previous[1:]])


class AnalysisTest(unittest.TestCase):
    def test_timestamp_offsets_are_compared_as_instants(self):
        times = ('2026-11-15T10:00:00+01:00', '2026-11-15T09:00:02+00:00',
                 '2026-11-15T05:00:04-04:00')
        rows = [dict(timestamp=stamp, pv=100, sv=100, memory=1, step=1) for stamp in times]
        result = summarize(rows)
        self.assertEqual(result['duration_seconds'], 4)
        self.assertEqual(result['duplicate_or_reversed'], 0)
        self.assertEqual(result['segments'][0]['observed_seconds'], 4)

    def test_clock_rollback_does_not_count_observed_seconds_twice(self):
        from cjd_panel.analysis import segment_observed_times
        rows = [{'timestamp': f'2026-11-15T00:00:{second:02d}+00:00',
                 'pv': 100, 'sv': 100, 'memory': 1, 'step': 1}
                for second in (0, 5, 0, 5, 15, 14)]
        result = summarize(rows)
        self.assertEqual(result['duration_seconds'], 15)
        self.assertEqual(result['duplicate_or_reversed'], 2)
        self.assertEqual(result['gaps'], 1)
        self.assertAlmostEqual(result['continuity_percent'], 100 * 5 / 15)
        self.assertEqual(result['segments'][0]['observed_seconds'], 5)
        self.assertEqual(segment_observed_times(rows)[0]['observed_seconds'], 5)

    def test_gaps_and_steps_are_not_invented(self):
        from cjd_panel.analysis import summarize,curve_key
        rows=[{'timestamp':f'2026-11-15T00:00:{second:02d}+00:00','pv':pv,'sv':100,'memory':1,'step':step}
              for second,pv,step in [(0,90,1),(1,100,1),(11,110,1),(12,100,2)]]
        result=summarize(rows)
        self.assertEqual(result['gaps'],1)
        self.assertEqual(result['duration_seconds'],12)
        self.assertAlmostEqual(result['continuity_percent'],100*2/12)
        self.assertEqual(result['segments'][0]['observed_seconds'],1)
        self.assertEqual(result['segments'][1]['observed_seconds'],0)
        a=sample()['segments'];b=sample()['segments'];b[0]['temperature']=200
        self.assertEqual(curve_key(a),curve_key(b))
        b[1]['temperature']+=1
        self.assertNotEqual(curve_key(a),curve_key(b))

    def test_schema_migration_preserves_old_data(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'old.sqlite3'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE firings(id TEXT PRIMARY KEY,name TEXT NOT NULL,started_at TEXT NOT NULL,ended_at TEXT,status TEXT NOT NULL,memory INTEGER NOT NULL,snapshot TEXT NOT NULL,origin TEXT NOT NULL)')
                db.execute('INSERT INTO firings VALUES(?,?,?,?,?,?,?,?)',('old','Histórica','2026-11-01T10:00:00+00:00','2026-11-01T11:00:00+00:00','ended',1,json.dumps(sample()['segments']),'app'))
                db.execute('PRAGMA user_version=1')
            store=Store(path)
            try:
                f=store.firing('old')
                self.assertEqual(f['name'],'Histórica')
                self.assertEqual(f['notes'],'')
                self.assertEqual(f['curve_name'],'Histórica')
                self.assertEqual(len(f['snapshot']),20)
                self.assertEqual(store.db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
                backup=path.with_name(path.name+f'.pre-schema-{SCHEMA_VERSION}.bak')
                self.assertTrue(backup.exists())
                with closing(sqlite3.connect(backup)) as old:
                    self.assertEqual(old.execute('PRAGMA user_version').fetchone()[0],1)
            finally:store.close()


if __name__=='__main__': unittest.main()
