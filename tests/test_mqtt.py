"""Contrato MQTT histórico sobre simulador; sin broker ni horno físico."""
from concurrent.futures import Future
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cjd_panel.mqtt_bridge import MQTTBridge, MQTTConfig, CommandJournal, decode_command
from cjd_panel.modbus import SimulatedRTU
from cjd_panel.store import Store, SQLITE_TIMEOUT_SECONDS
from cjd_panel.worker import Worker


class FakeClient:
    def __init__(self):
        self.messages = []
        self.subscriptions = []
    def publish(self, topic, payload, qos=0, retain=False):
        self.messages.append((topic,payload,qos,retain))
        return SimpleNamespace(rc=0,wait_for_publish=lambda **kw:None,is_published=lambda:True)
    def subscribe(self, topics):
        self.subscriptions = topics
        return 0, 1
    def disconnect(self):pass
    def loop_stop(self):pass


def envelope(command, **extra):
    return dict(command=command, command_id='test-'+str(time.monotonic_ns()),
                issued_at=datetime.now(timezone.utc).isoformat(),ttl_seconds=30,**extra)


class MQTTTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.tmp.name)/'app.sqlite3')
        self.adapter=SimulatedRTU(timeout=.1,segment_seconds=60)
        self.worker=Worker(self.adapter,self.store,interval=.05)
        self.worker.start()
        self.worker.submit('read').result(3)
        self.client=FakeClient()
        self.config=MQTTConfig(host='127.0.0.1')
        self.bridge=MQTTBridge(self.worker,self.store,self.config,Path(self.tmp.name)/'commands.sqlite3',self.client)
        self.bridge._set_connection(True)
        self.bridge.ready=True

    def tearDown(self):
        self.worker.close()
        self.bridge.close()
        self.store.close()
        self.tmp.cleanup()

    def send(self,suffix,data,retain=False):
        message=SimpleNamespace(topic=self.config.topic_prefix+'/'+suffix,
                                payload=json.dumps(data).encode(),retain=retain)
        self.bridge._on_message(self.client,None,message)
        for f in list(self.bridge.pending.values()):
            try:f.result(4)
            except Exception:pass
        self.bridge._drain_results()

    def results(self):
        return [json.loads(payload) for topic,payload,_,_ in self.client.messages if topic.endswith('/event')]

    def test_cycle_commands_and_observed_origins(self):
        for suffix,cmd,expected,extra in [('run/set','run',1,{'memoria':2}),
             ('pause/set','pause',2,{}),('resume/set','resume',1,{}),('stop/set','stop',0,{})]:
            data=envelope(cmd,**extra)
            self.send(suffix,data)
            self.assertEqual(self.worker.snapshot()['state'],expected)
            self.assertTrue(any(r['command_id']==data['command_id'] and r['status']=='succeeded' for r in self.results()))
        firing=self.store.firings()[0]
        self.assertEqual(firing['origin'],'mqtt')
        self.assertEqual(firing['status'],'ended')
        self.assertTrue(all(e['origin']=='mqtt' for e in self.store.events(firing['id']) if e['kind']=='state'))

    def test_duplicate_does_not_write_again(self):
        data=envelope('run',memoria=1)
        self.send('run/set',data)
        count=len(self.adapter.furnace.write_log)
        self.send('run/set',data)
        self.assertEqual(len(self.adapter.furnace.write_log),count)
        self.assertEqual(self.results()[-1]['status'],'duplicate')

    def test_invalid_replay_preserves_the_original_journal_result(self):
        data = envelope('run', memoria=1)
        self.send('run/set', data)
        self.send('run/set', {**data, 'ttl_seconds': True})
        self.assertEqual(self.results()[-1]['status'], 'rejected')
        row = self.bridge.journal.db.execute('SELECT status FROM commands WHERE id=?', (data['command_id'],)).fetchone()
        self.assertEqual(row[0], 'succeeded')

    def test_journal_failure_or_connection_change_prevents_enqueue(self):
        with patch.object(self.bridge.journal, 'claim', side_effect=sqlite3.OperationalError('registro ocupado')), \
                self.assertLogs('cjd_panel.mqtt_bridge'):
            self.send('run/set', envelope('run', memoria=1))
        self.assertEqual(self.results()[-1]['code'], 'journal_unavailable')

        claim = self.bridge.journal.claim

        def claim_during_reconnect(ident):
            claimed = claim(ident)
            self.bridge._set_connection(False)
            self.bridge._set_connection(True)
            self.bridge.ready = True
            return claimed

        with patch.object(self.bridge.journal, 'claim', side_effect=claim_during_reconnect):
            self.send('run/set', envelope('run', memoria=1))
        self.assertEqual(self.results()[-1]['status'], 'rejected')
        self.assertFalse(self.adapter.furnace.write_log)

    def test_completed_commands_stay_pending_until_all_results_are_drained(self):
        requests = [envelope('run', memoria=1) for _ in range(32)]
        futures = [Future() for _ in requests]
        with patch.object(self.worker, 'submit', side_effect=futures) as submit:
            for data in requests:
                message = SimpleNamespace(topic=self.config.topic_prefix + '/run/set',
                                          payload=json.dumps(data).encode(), retain=False)
                self.bridge._on_message(self.client, None, message)
            for future in futures:
                future.set_result({})
            self.assertEqual(len(self.bridge.pending), 32)
            self.send('run/set', envelope('run', memoria=1))
            self.assertEqual(submit.call_count, 32)
        succeeded = [event['command_id'] for event in self.results() if event['status'] == 'succeeded']
        self.assertEqual(succeeded, [data['command_id'] for data in requests])
        self.assertFalse(self.bridge.pending)
        self.assertEqual(self.bridge.journal.db.execute('PRAGMA busy_timeout').fetchone()[0],
                         SQLITE_TIMEOUT_SECONDS * 1000)

    def test_event_burst_resumes_in_order_after_backpressure_and_disconnect(self):
        for index in range(230):
            self.store.event('test_burst', 'system', str(index))
        publish = self.client.publish
        blocked = True

        def pressure(topic, payload, **kwargs):
            if blocked and json.loads(payload)['mensaje'] == '18':
                return SimpleNamespace(rc=15)
            return publish(topic, payload, **kwargs)

        with patch.object(self.client, 'publish', side_effect=pressure):
            self.bridge._publish_events('simulator')
            self.assertEqual([event['mensaje'] for event in self.results()], [str(i) for i in range(18)])
            cursor = self.bridge.event_cursor
            self.bridge._set_connection(False)
            self.bridge._publish_events('simulator')
            self.assertEqual(self.bridge.event_cursor, cursor)
            self.bridge._set_connection(True)
            self.bridge.ready = True
            blocked = False
            for _ in range(3):
                self.bridge._publish_events('simulator')
        self.assertEqual([event['mensaje'] for event in self.results()], [str(i) for i in range(230)])
        self.assertFalse(self.store.events(after=self.bridge.event_cursor))

    def test_event_cursor_waits_for_puback_before_sending_next_event(self):
        self.store.event('mqtt_test', 'system', 'primero')
        self.store.event('mqtt_test', 'system', 'segundo')
        cursor = self.bridge.event_cursor
        publish = self.client.publish
        acknowledged = False

        def delayed(*args, **kwargs):
            info = publish(*args, **kwargs)
            info.is_published = lambda: acknowledged
            return info

        with patch.object(self.client, 'publish', side_effect=delayed):
            self.bridge._publish_events('simulator')
            self.bridge._publish_events('simulator')
            self.assertEqual(self.store.mqtt_event_cursor(self.bridge.event_destination), cursor)
            self.assertEqual([event['mensaje'] for event in self.results()], ['primero'])
            acknowledged = True
            self.bridge._publish_events('simulator')
        self.assertEqual([event['mensaje'] for event in self.results()], ['primero', 'segundo'])
        self.assertFalse(self.store.events(after=self.bridge.event_cursor))

    def test_rejected_retained_expired_missing_memory_mismatch(self):
        cases=[(envelope('run',memoria=1),True),
               ({**envelope('run',memoria=1),'issued_at':'2000-01-01T00:00:00Z'},False),
               (envelope('run'),False),(envelope('stop'),False),
               (envelope('run',memoria=1,segmentos=[]),False),
               ({**envelope('run',memoria=1),'ttl_seconds':True},False)]
        for data,retained in cases:
            self.send('run/set',data,retained)
            r=self.results()[-1]
            self.assertEqual(r['status'],'rejected')
            self.assertEqual(r['command_id'],data['command_id'])
        self.assertEqual(self.adapter.furnace.write_log,[])

    def test_curve_load_is_verified_and_does_not_run_or_add_profile(self):
        segments=[dict(segmento=i+1,temperatura=25+i*10,tiempo=10 if i<19 else 0) for i in range(20)]
        self.send('curva/set',envelope('escritura_curva',memoria_destino=3,segmentos=segments))
        self.assertEqual(self.results()[-1]['status'],'succeeded')
        self.assertEqual(self.worker.snapshot()['state'],0)
        self.assertEqual(self.worker.snapshot()['memories'][3][1]['temperature'],35)
        self.assertEqual(self.store.profiles(),[])

    def test_cannot_load_while_running(self):
        self.send('run/set',envelope('run',memoria=1))
        count=len(self.adapter.furnace.write_log)
        segments=[dict(temperatura=100,tiempo=10 if i<19 else 0) for i in range(20)]
        self.send('curva/set',envelope('escritura_curva',memoria=1,segmentos=segments))
        self.assertEqual(self.results()[-1]['status'],'rejected')
        self.assertEqual(len(self.adapter.furnace.write_log),count)

    def test_get_forces_memories_response_and_uses_only_worker(self):
        self.bridge.publish_state()
        self.client.messages.clear()
        self.send('curvas/get',{})
        topic,payload,_,retain=next(m for m in self.client.messages if m[0].endswith('/curva'))
        self.assertTrue(retain)
        curve=json.loads(payload)
        self.assertEqual(len(curve['memorias']),4)
        self.assertEqual(curve['memorias']['1'][0]['segmento'],1)

    def test_curve_publication_retries_if_paho_could_not_enqueue_it(self):
        publish = self.client.publish

        def queue_full(topic, *args, **kwargs):
            if topic == self.config.topic_prefix + '/curva':
                return SimpleNamespace(rc=15)
            return publish(topic, *args, **kwargs)

        with patch.object(self.client, 'publish', side_effect=queue_full):
            self.bridge.publish_state()
        self.assertIsNone(self.bridge.last_memories)
        self.bridge.publish_state()
        self.assertTrue(any(topic.endswith('/curva') for topic, *_ in self.client.messages))
        self.assertIsNotNone(self.bridge.last_memories)

    def test_offline_rejects_actions_without_writes(self):
        self.adapter.simulate('offline')
        with self.assertRaises(Exception):self.worker.submit('read').result(2)
        self.send('run/set',envelope('run',memoria=1))
        self.assertEqual(self.results()[-1]['status'],'rejected')
        self.assertEqual(self.adapter.furnace.write_log,[])
        self.assertFalse(self.worker.snapshot()['online'])

    def test_deadline_and_generation_guard_before_write(self):
        for kwargs in [dict(deadline=time.monotonic()-1),dict(guard=lambda:False)]:
            with self.assertRaises(ValueError):
                self.worker.submit('run',{'memory':1},origin='mqtt',**kwargs).result(2)
        self.assertEqual(self.adapter.furnace.write_log,[])

    def test_all_requests_run_on_single_rtu_thread(self):
        import threading
        callers=set()
        read=self.adapter.read
        def traced(*args):callers.add(threading.get_ident());return read(*args)
        self.adapter.read=traced
        self.send('run/set',envelope('run',memoria=1))
        self.worker.submit('pause').result(2)
        self.send('resume/set',envelope('resume'))
        self.assertEqual(callers,{self.worker.thread.ident})

    def test_discovery_has_templates_fresh_ids_and_no_credentials(self):
        self.bridge._discovery()
        configs=[json.loads(m[1]) for m in self.client.messages if m[0].endswith('/config')]
        buttons=[c for c in configs if 'command_topic' in c]
        self.assertEqual(len(buttons),7)
        for b in buttons:
            self.assertIn('now()',b['command_template'])
            self.assertIn('ttl_seconds',b['command_template'])
            self.assertFalse(b['retain'])
            self.assertEqual(b['availability_mode'],'all')
        self.assertTrue(all(c['device']['identifiers']==['cjd9000p_local'] for c in configs))

    def test_reconnect_requires_subscription_ack(self):
        self.bridge._on_disconnect(self.client,None,None,0,None)
        self.assertFalse(self.bridge.ready)
        self.bridge._on_connect(self.client,None,None,0,None)
        self.assertFalse(self.bridge.ready)
        self.bridge._on_subscribe(self.client,None,2,[0]*8,None)
        self.assertFalse(self.bridge.ready)
        self.bridge._on_subscribe(self.client,None,1,[0]*8,None)
        self.assertTrue(self.bridge.ready)
        self.assertIn(('horno/cjd9000p/run/set',1),self.client.subscriptions)

    def test_publication_is_historical_format_and_current_version(self):
        from cjd_panel import __version__
        self.bridge.publish_state()
        state=json.loads(next(m[1] for m in self.client.messages if m[0]=='horno/cjd9000p/state'))
        for key in ('pv','sv','segmento','estado','estado_texto','tiempo_cjd','timestamp'):
            self.assertIn(key,state)
        self.assertEqual(state['version'],__version__)
        self.assertEqual(state['mode'],'simulator')
        config=json.loads(next(m[1] for m in self.client.messages if m[0]=='horno/cjd9000p/config'))
        self.assertEqual(config['spc'],1)
        self.assertEqual(config['dp'],0)
        self.assertIn('cyc',config)

    def test_disconnect_cancels_waiting_command_without_writing(self):
        import threading
        entered, release = threading.Event(), threading.Event()
        execute = self.worker._execute
        def blocked(operation, data, **kwargs):
            if operation == 'read':
                entered.set()
                release.wait(2)
            return execute(operation,data,**kwargs)
        self.worker._execute = blocked
        blocking = self.worker.submit('read')
        self.assertTrue(entered.wait(1))
        data = envelope('run',memoria=1)
        try:
            self.bridge._on_message(self.client,None,SimpleNamespace(
                topic=self.config.topic_prefix+'/run/set',payload=json.dumps(data).encode(),retain=False))
            self.bridge._on_disconnect(self.client,None,None,0,None)
        finally:
            release.set()
        blocking.result(3)
        self.bridge._drain_results()
        self.assertEqual(self.adapter.furnace.write_log,[])
        row=self.bridge.journal.db.execute('SELECT status FROM commands WHERE id=?',(data['command_id'],)).fetchone()
        self.assertEqual(row[0],'cancelled')

    def test_api_reports_mqtt_without_credentials(self):
        from cjd_panel.server import Application
        app=Application(self.worker,self.store,mqtt_bridge=self.bridge)
        status,headers,raw=app.handle(dict(REQUEST_METHOD='GET',PATH_INFO='/api/state',HTTP_HOST='localhost'))
        result=json.loads(raw)
        self.assertEqual(status,200)
        self.assertTrue(result['mqtt']['enabled'])
        self.assertEqual(result['mqtt']['topic_prefix'],'horno/cjd9000p')
        self.assertNotIn('password',result['mqtt'])
        self.assertNotIn('username',result['mqtt'])

    def test_ha_birth_republishes_discovery_and_current_state(self):
        self.client.messages.clear()
        self.bridge._on_message(self.client,None,SimpleNamespace(topic='homeassistant/status',payload=b'online',retain=False))
        self.assertTrue(any(t.startswith('homeassistant/') for t,_,_,_ in self.client.messages))
        self.assertTrue(any(t.endswith('/state') for t,_,_,_ in self.client.messages))


class MQTTEventRestartTest(unittest.TestCase):
    def test_process_restart_redelivers_only_events_without_persisted_ack(self):
        script = """
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from cjd_panel.mqtt_bridge import MQTTBridge, MQTTConfig
from cjd_panel.store import Store

directory = Path(sys.argv[1])
first = sys.argv[2] == 'first'
messages = []

class Broker:
    def publish(self, topic, payload, **kwargs):
        if not topic.endswith('/event'):
            return None
        message = json.loads(payload)['mensaje']
        messages.append(message)
        return SimpleNamespace(rc=0, wait_for_publish=lambda **kw: None,
                               is_published=lambda: not first or message == 'confirmado')

    def disconnect(self):
        pass

    def loop_stop(self):
        pass

store = Store(directory / 'panel.sqlite3')
if first:
    store.event('test', 'system', 'histórico')
bridge = MQTTBridge(None, store, MQTTConfig('localhost'), directory / 'mqtt.sqlite3', Broker())
bridge.connected = bridge.ready = True
if first:
    for label in ('confirmado', 'sin confirmar', 'en espera'):
        store.event('test', 'system', label)
bridge._publish_events('simulator')
print(json.dumps(messages), flush=True)
if first:
    os._exit(0)
bridge.close()
store.close()
"""
        with tempfile.TemporaryDirectory() as directory:
            def run(phase):
                result = subprocess.run([sys.executable, '-B', '-c', script, directory, phase],
                                        check=True, capture_output=True, text=True, timeout=10)
                return json.loads(result.stdout)

            self.assertEqual(run('first'), ['confirmado', 'sin confirmar'])
            self.assertEqual(run('restart'), ['sin confirmar', 'en espera'])
            self.assertEqual(run('restart'), [])


class MQTTValidationTest(unittest.TestCase):
    def test_deduplication_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'journal.sqlite3'
            journal=CommandJournal(path)
            self.assertTrue(journal.claim('same'))
            journal.close()
            journal=CommandJournal(path)
            self.assertFalse(journal.claim('same'))
            self.assertEqual(journal.db.execute('SELECT status FROM commands').fetchone()[0],'outcome_unknown')
            journal.close()

    def test_secret_is_not_in_config_representation(self):
        cfg=MQTTConfig('127.0.0.1',username='private-user',password='private-password')
        self.assertNotIn('private-',repr(cfg))

    def test_strict_envelope_validation(self):
        for data in [[],None,{'command':'run'},
                     {**envelope('run',memoria=1),'issued_at':'2026-11-15T10:00:00'},
                     {**envelope('run',memoria=1),'memoria':True},
                     {**envelope('run',memoria=1),'issued_at':(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat()}]:
            with self.assertRaises((ValueError,TypeError)):
                decode_command('run/set',json.dumps(data).encode())

    def test_credential_extraction_does_not_execute_source(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('configure_mqtt_test',Path(__file__).resolve().parent.parent/'scripts/configure_mqtt.py')
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'legacy.py'
            source.write_text("raise RuntimeError('no ejecutar')\nMQTT_USER = os.getenv('X', 'private-user')\nMQTT_PASSWORD = os.getenv('Y', 'private-password')\nMQTT_PORT = int(os.getenv('Z', '1883'))\n")
            output=Path(tmp)/'private.json'
            module.create(source,output,'127.0.0.1')
            data=json.loads(output.read_text())
            self.assertEqual(data['username'],'private-user')
            self.assertEqual(data['password'],'private-password')
            self.assertEqual(output.stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError):module.create(source,output,'127.0.0.1')


if __name__=='__main__':unittest.main()
