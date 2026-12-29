"""Ejercita el inicio programado con un reloj manual y registros Modbus en memoria."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cjd_panel.modbus import CommunicationError, MEMORIES
from cjd_panel.store import Store
import cjd_panel.worker as worker_module
from cjd_panel.worker import Worker


class ManualClock:
    def __init__(self):
        self.started_at = datetime(2026, 12, 1, 21, tzinfo=timezone.utc).timestamp()
        self.elapsed = 0

    def time(self):
        return self.started_at + self.elapsed

    def monotonic(self):
        return self.elapsed

    def advance(self, seconds):
        self.elapsed += seconds


class MemoryProgrammer:
    mode = 'physical'

    def __init__(self):
        self.connected = True
        self.writes = []
        self.on_memory_read = None
        self.registers = {
            **dict.fromkeys(range(0xA0, 0xC4), 0),
            0xA0: 1, 0xA1: 0, 0xA3: 0,
            0xC9: 1, 0xCA: 0, 0xCB: 0, 0xCC: 0, 0xCD: 25, 0xCE: 25,
        }
        for base in MEMORIES.values():
            program = [25, 10] + [100, 0] * 19
            self.registers.update({base + i: value for i, value in enumerate(program)})

    def read(self, address, count=1):
        if not self.connected:
            raise CommunicationError('Corte de comunicación de prueba')
        if count == 40 and address in MEMORIES.values() and self.on_memory_read:
            callback, self.on_memory_read = self.on_memory_read, None
            callback()
        return [self.registers[index] for index in range(address, address + count)]

    def write(self, address, values):
        self.writes.append((address, values))
        if address == 0xC4 and values == [1]:
            self.registers[0xCA] = 1
        else:
            self.registers.update({address + i: value for i, value in enumerate(values)})

    def close(self):
        pass


class ScheduledReconnectionTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.store = Store(Path(directory) / 'panel.sqlite3')
        self.addCleanup(self.store.close)
        self.clock = ManualClock()
        self.enterContext(patch.object(worker_module, 'time', self.clock))
        self.adapter = MemoryProgrammer()
        self.adapter.port = '/dev/ttyUSB1'
        self.simulator = MemoryProgrammer()
        self.simulator.mode = 'simulator'
        self.other_usb = MemoryProgrammer()
        self.other_usb.port = '/dev/ttyUSB2'
        devices = {self.adapter.port: self.adapter, self.other_usb.port: self.other_usb}
        self.worker = Worker(self.adapter, self.store,
            adapter_factory=lambda mode, port=None: self.simulator if mode == 'simulator' else devices[port],
            serial_ports=lambda: list(devices), selected_port=self.adapter.port)
        self.due_in_seconds = 60
        start = datetime.fromtimestamp(self.clock.time() + self.due_in_seconds, timezone.utc)
        result = self.worker._execute('schedule_start', {'memory': 4, 'start_at': start.isoformat()})
        self.schedule = result['state']['scheduled_start']
        self.assertEqual((self.schedule['memory'], self.schedule['start_at']), (4, start.isoformat()))
        self.assertRegex(self.schedule['id'], r'^[0-9a-f]{32}$')

    def poll_and_check_schedule(self):
        # Ejecuta los pasos del worker sin hilos ni temporizadores reales.
        try:
            self.worker._poll(refresh_memories=False)
        except CommunicationError as exc:
            self.worker._offline(exc)
        self.worker._start_if_due()

    def lose_connection(self):
        self.adapter.connected = False
        self.poll_and_check_schedule()
        self.assertFalse(self.worker.state['online'])
        self.assertEqual(self.worker.snapshot()['scheduled_start'], self.schedule)
        self.assertEqual(self.cancelled_events(), [])

    def recover_connection(self):
        self.adapter.connected = True
        self.poll_and_check_schedule()

    def cancelled_events(self):
        return [event for event in self.store.events() if event['kind'] == 'schedule_cancelled']

    def assert_cancelled_without_writes(self):
        self.assertIsNone(self.worker.snapshot()['scheduled_start'])
        self.assertEqual(self.adapter.writes, [])
        self.assertEqual(len(self.cancelled_events()), 1)

    def queue_memory_edit(self, *, minutes=30):
        self.worker._execute('cancel_start', {})
        self.poll_and_check_schedule()
        baseline = self.worker.memories[2]
        saved = self.store.save_profile({'name':'Ensayo diferido','segments':baseline})
        self.adapter.connected = False
        self.poll_and_check_schedule()
        targets = self.worker.profile_memory_targets(saved['id'])
        self.assertFalse(targets['online'])
        self.assertEqual([item['memory'] for item in targets['targets']], [1,2,3,4])
        proposal = [dict(segment) for segment in baseline]
        proposal[0]['minutes'] = minutes
        edited = self.worker._execute('save_edited_profile', {'id':saved['id'],'profile':{
            'name':saved['name'],'segments':proposal,'memory_updates':[2],
            'expected_profile_version':saved['updated_at'],'mode_generation':self.worker.generation,
        }})
        item = edited['queued_memory_updates'][0]
        self.assertEqual(item['expected'], baseline)
        self.assertEqual(self.adapter.writes, [])
        return item, proposal

    def test_memory_copy_keeps_original_read_when_reconnected_before_save(self):
        self.lose_connection()
        snapshot = self.worker.snapshot()
        baseline = snapshot['last_memory_reads'][2]['segments']
        origin = dict(memory=2, source=snapshot['memory_source'], baseline=baseline)
        modified = [dict(s) for s in baseline]
        modified[0]['minutes'] = 35
        body = dict(name='Copia de memoria 2', segments=modified, creation_id='b'*32,
                    memory_origin=origin, memory_updates=[2], mode_generation=snapshot['mode_generation'])
        self.adapter.registers[MEMORIES[2]+1] = 15
        self.recover_connection()
        result = self.worker._execute('save_edited_profile', dict(id=None, profile=body))
        proposal, = self.store.memory_proposals(origin['source'])
        self.assertEqual(proposal['baseline'], baseline)
        self.assertEqual(proposal['program'], modified)
        self.assertEqual(self.worker.memories[2][0]['minutes'], 15)
        self.assertEqual(self.adapter.writes, [])
        self.worker._execute('discard_memory_proposal', dict(id=proposal['id'], generation=self.worker.generation))
        self.assertFalse(self.store.memory_proposals(origin['source']))
        self.assertEqual(self.store.get_profile(result['id'])['segments'], modified)
        self.assertEqual(self.adapter.writes, [])

    def test_edit_pending_memory_preserves_baseline_and_rejects_stale_copies(self):
        item, proposed = self.queue_memory_edit()
        saved = self.store.get_profile(item['profile_id'])
        source = self.worker._memory_source()
        origin = dict(memory=2, source=source, proposal_id=item['id'])
        proposed[0]['minutes'] = 45
        body = dict(name=saved['name'], segments=proposed, memory_origin=origin, memory_updates=[2],
                    mode_generation=self.worker.generation, expected_profile_version=saved['updated_at'])
        self.worker._execute('save_edited_profile', dict(id=saved['id'], profile=body))
        pending, = self.store.memory_proposals(source)
        self.assertEqual(pending['baseline'][0]['minutes'], 10)
        self.assertEqual(pending['program'][0]['minutes'], 45)
        for ref in (origin, dict(origin, source='otro'), dict(memory=2, source=source)):
            with self.assertRaises(ValueError):
                self.worker._execute('save_edited_profile', dict(id=None, profile=dict(
                    body, name='Otra copia', memory_origin=ref, creation_id='c'*32)))
        self.assertEqual(self.store.memory_proposals(source), [pending])
        self.assertEqual(len(self.store.profiles()), 1)
        self.assertEqual(self.adapter.writes, [])

    def test_offline_proposal_survives_restart_and_requires_review_after_external_change(self):
        item, proposed = self.queue_memory_edit()
        source = self.worker._memory_source()
        with closing(Store(self.store.path)) as restored:
            pending = restored.memory_proposals(source)
            self.assertEqual(pending[0]['program'], proposed)
            self.assertEqual(pending[0]['baseline'][0]['minutes'], 10)
            self.assertEqual(restored.memory_proposals('["simulator",null]'), [])
        self.adapter.registers[MEMORIES[2]+1] = 20
        self.recover_connection()
        selection = dict(id=item['id'],generation=self.worker.generation,expected=item['expected'])
        with self.assertRaisesRegex(ValueError, 'memoria cambió'):
            self.worker._execute('apply_memory_proposal', selection)
        self.assertEqual(self.adapter.writes, [])
        self.assertEqual(self.store.memory_proposals(source)[0]['baseline'][0]['minutes'],10)
        selection['expected'] = self.worker.memories[2]
        self.worker._execute('apply_memory_proposal', selection)
        self.assertEqual(self.worker.memories[2][0]['minutes'],30)
        self.assertEqual(self.store.memory_proposals(source),[])
        self.assertEqual([address for address,_ in self.adapter.writes],[MEMORIES[2]])

    def test_import_offline_keeps_baseline_and_requires_review_on_reconnection(self):
        self.lose_connection()
        source = self.worker._memory_source()
        baseline = self.worker.memories[2]
        saved = self.store.save_profile(dict(name='Vidrio', segments=baseline))
        updated = [dict(s) for s in baseline]
        updated[0]['minutes'] = 35
        rows = [dict(name='Vidrio', segments=updated, favorite=None)]
        decisions, choices = {}, {}

        def submit():
            return self.store.import_profiles(rows, decisions, memory_choices=choices,
                source=source, generation=self.worker.generation, available=False)

        decisions['0'] = dict(target=saved['id'], token=submit()['conflict']['token'])
        offer = submit()['memory_offer']
        self.assertFalse(offer['available'])
        self.assertEqual([t['memory'] for t in offer['targets']], [1, 2, 3, 4])
        choices[saved['id']] = dict(token=offer['token'], slots=[2])
        result = submit()
        proposal, = result['queued_memory_updates']
        self.assertFalse(result['available'])
        with closing(Store(self.store.path)) as restored:
            pending, = restored.memory_proposals(source)
            self.assertEqual(pending['baseline'], baseline)
            self.assertEqual(pending['program'], updated)
            self.assertEqual(restored.memory_proposals('["simulator",null]'), [])
        self.adapter.registers[MEMORIES[2]+1] = 18
        self.recover_connection()
        selection = dict(id=proposal['id'], generation=result['generation'], expected=proposal['expected'])
        with self.assertRaisesRegex(ValueError, 'sin inicio programado'):
            self.worker._execute('apply_memory_proposal', selection)
        self.worker._execute('cancel_start', {})
        with self.assertRaisesRegex(ValueError, 'memoria cambió'):
            self.worker._execute('apply_memory_proposal', selection)
        self.assertEqual(self.adapter.writes, [])
        selection['expected'] = self.worker.memories[2]
        self.worker._execute('apply_memory_proposal', selection)
        self.assertEqual(self.worker.memories[2][0]['minutes'], 35)
        self.assertEqual(self.store.memory_proposals(source), [])
        self.assertEqual([a for a, _ in self.adapter.writes], [MEMORIES[2]])

    def test_confirmed_target_is_resolved_without_writing(self):
        self.queue_memory_edit()
        self.adapter.registers[MEMORIES[2]+1] = 30
        self.recover_connection()
        self.assertEqual(self.store.memory_proposals(self.worker._memory_source()),[])
        self.assertEqual(self.adapter.writes,[])

    def test_reserved_load_blocks_library_and_mqtt_even_for_pv_only_change(self):
        original = self.worker.memories[4]
        saved = self.store.save_profile(dict(name='Ensayo', segments=original))
        self.adapter.registers[0xCD] = 26
        for op, payload in [('load', dict(profile_id=saved['id'])), ('load_segments', dict(segments=original))]:
            with self.assertRaisesRegex(ValueError, 'reservada'):
                self.worker._execute(op, dict(memory=4, **payload))
        self.assertEqual(self.adapter.writes, [])
        self.worker._execute('load', dict(memory=3, profile_id=saved['id']))
        self.assertEqual(self.adapter.writes, [(MEMORIES[3], [26])])
        self.poll_and_check_schedule()
        self.assertEqual(self.worker.snapshot()['scheduled_start'], self.schedule)
        self.clock.advance(60)
        self.poll_and_check_schedule()
        self.assertEqual(self.adapter.writes.count((0xC4, [1])), 1)
        self.assertEqual(self.store.start_results(), [dict(id=self.schedule['id'], memory=4,
                         start_at=self.schedule['start_at'], result='started', firing_id=self.worker.active)])

    def test_uncertain_command_never_retried(self):
        with patch.object(self.worker, '_control', side_effect=CommunicationError('sin confirmación')) as send:
            self.clock.advance(60)
            self.poll_and_check_schedule()
            self.poll_and_check_schedule()
            send.assert_called_once_with('run')
        self.assertEqual(self.store.start_results()[0]['result'], 'unconfirmed')
        self.assertIsNone(self.worker.scheduled)

    def test_interruption_between_consumption_and_confirmation(self):
        self.store.consume_start(self.worker.scheduled, 'attempting')
        self.assertEqual(self.store.start_results()[0]['result'], 'attempting')
        self.assertFalse(self.store.recover_starts(self.clock.time()))
        self.assertEqual(self.store.start_results()[0]['result'], 'unconfirmed')

    def test_expired_on_restart_and_manual_cancel_have_distinct_results(self):
        self.clock.advance(65)
        self.assertFalse(self.store.recover_starts(self.clock.time()))
        self.assertEqual(self.store.start_results()[0]['result'], 'restart_expired')

    def test_bounded_results_and_user_cancellation(self):
        for i in range(10):
            self.worker._execute('cancel_start', {})
            self.worker._execute('schedule_start', dict(memory=4, start_at=self.schedule['start_at']))
        results = self.store.start_results()
        self.assertEqual(len(results), 8)
        self.assertEqual({r['result'] for r in results}, {'cancelled'})
        self.assertNotIn(self.schedule['id'], [r['id'] for r in results])

    def test_scheduled_firing_blocks_memory_update(self):
        item, _ = self.queue_memory_edit()
        self.recover_connection()
        future = datetime.fromtimestamp(self.clock.time()+120,timezone.utc).isoformat()
        self.worker._execute('schedule_start',{'memory':4,'start_at':future})
        with self.assertRaisesRegex(ValueError,'sin inicio programado'):
            self.worker._execute('apply_memory_proposal',
                dict(id=item['id'],generation=self.worker.generation,expected=item['expected']))
        self.assertEqual(self.adapter.writes,[])
        self.assertTrue(self.store.memory_proposals(self.worker._memory_source()))

    def test_library_schedule_loads_the_confirmed_curve_at_start(self):
        self.worker._execute('cancel_start', {})
        self.poll_and_check_schedule()
        state = self.worker.snapshot()
        program = [{'temperature':25,'minutes':10}] + [{'temperature':200,'minutes':0}] * 19
        saved = self.store.save_profile({'name':'De la biblioteca','segments':program})
        start_at = datetime.fromtimestamp(self.clock.time() + 10, timezone.utc).isoformat()
        result = self.worker._execute('schedule_start', {
            'memory': 4, 'profile_id':saved['id'], 'expected_program':saved['segments'],
            'expected_memory':state['memories'][4], 'mode_generation':state['mode_generation'],
            'start_at':start_at,
        })
        self.assertEqual(result['state']['scheduled_start']['profile_name'], saved['name'])
        self.assertEqual(self.adapter.writes, [])
        self.clock.advance(10)
        self.poll_and_check_schedule()
        self.assertIsNotNone(self.worker.active)
        self.assertEqual(self.store.firing(self.worker.active)['name'], saved['name'])
        self.assertEqual(self.worker.active_program[1:], saved['segments'][1:])

    def test_completed_firing_remains_visible_until_acknowledged(self):
        self.store.enable_mqtt_history()
        self.worker._execute('cancel_start', {})
        self.adapter.registers[0xCA] = 1
        self.poll_and_check_schedule()
        started = self.worker.snapshot()
        self.assertIsNotNone(started['active_firing'])
        self.adapter.registers.update({0xC9: 20, 0xCA: 0})
        self.poll_and_check_schedule()
        self.poll_and_check_schedule()

        finished = self.worker.snapshot()
        self.assertEqual(finished['state'], 0)
        self.assertTrue(self.worker.snapshot(compact=True)['finish_pending'])
        self.assertEqual(self.worker.snapshot(compact=True)['completed_firing_id'], started['active_firing'])
        self.assertEqual(finished['completed_firing'], {
            'id': started['active_firing'], 'memory': 1, 'program': started['active_program'],
        })
        with self.assertRaises(ValueError):
            self.worker._execute('acknowledge_finish', {'firing_id': 'anterior'})
        confirmed = self.worker._execute('acknowledge_finish', {'firing_id': started['active_firing']})
        self.assertIsNone(confirmed['state']['completed_firing'])
        self.assertFalse(confirmed['state']['finish_pending'])
        self.assertEqual(confirmed['state']['completed_firing_id'], started['active_firing'])
        self.assertEqual(confirmed['state']['completed_memory'], 1)
        self.assertEqual(self.adapter.writes, [])

    def _enter_last_minute(self, last_step):
        self.worker._execute('cancel_start', {})
        self.adapter.registers[MEMORIES[1] + 2 * (last_step - 1) + 1] = 15
        self.adapter.registers.update({0xC9: last_step, 0xCA: 1, 0xCC: 13})
        self.poll_and_check_schedule()
        self.clock.advance(2)
        self.adapter.registers[0xCC] = 14
        self.poll_and_check_schedule()
        return self.worker.active

    def _observe_last_minute(self):
        for _ in range(29):
            self.clock.advance(2)
            self.poll_and_check_schedule()

    def test_physical_completion_after_reset_at_end_of_step_19(self):
        self._assert_physical_completion_after_reset(19)

    def test_physical_completion_after_reset_of_shorter_program(self):
        self._assert_physical_completion_after_reset(17)

    def _assert_physical_completion_after_reset(self, last_step):
        firing = self._enter_last_minute(last_step)
        self._observe_last_minute()
        self.clock.advance(2)
        self.adapter.registers.update({0xC9: 1, 0xCA: 0, 0xCC: 0})
        self.poll_and_check_schedule()
        self.poll_and_check_schedule()
        state = self.worker.snapshot()
        self.assertEqual(state['state'], 0)
        self.assertTrue(state['finish_pending'])
        self.assertEqual(state['completed_firing_id'], firing)
        events = [event['message'] for event in self.store.firing(firing)['events']]
        self.assertEqual(events.count('Estado confirmado: FINALIZADO'), 1)
        self.assertNotIn('Estado confirmado: PARADO', events)
        result = self.worker._execute('acknowledge_finish', {'firing_id': firing})
        self.assertFalse(result['state']['finish_pending'])

    def test_physical_stop_early_in_last_minute_does_not_create_completion(self):
        self._enter_last_minute(19)
        self.clock.advance(2)
        self.adapter.registers.update({0xC9: 1, 0xCA: 0, 0xCC: 0})
        self.poll_and_check_schedule()
        self.assertFalse(self.worker.snapshot()['finish_pending'])

    def test_manual_stop_near_end_does_not_create_completion(self):
        self._enter_last_minute(19)
        self._observe_last_minute()
        self.clock.advance(2)
        self.adapter.registers.update({0xC9: 1, 0xCA: 0, 0xCC: 0})
        self.worker._poll(origin='app', manual_stop=True)
        self.assertFalse(self.worker.snapshot()['finish_pending'])

    def test_unobserved_reset_during_gap_does_not_create_completion(self):
        self._enter_last_minute(19)
        self._observe_last_minute()
        self.clock.advance(10)
        self.adapter.registers.update({0xC9: 1, 0xCA: 0, 0xCC: 0})
        self.poll_and_check_schedule()
        self.assertFalse(self.worker.snapshot()['finish_pending'])

    def test_stopping_before_the_end_does_not_create_completion(self):
        self.worker._execute('cancel_start', {})
        self.adapter.registers[0xCA] = 1
        self.poll_and_check_schedule()
        self.adapter.registers[0xCA] = 0
        self.poll_and_check_schedule()
        self.assertIsNone(self.worker.snapshot()['completed_firing'])

    def test_keeps_schedule_and_sends_one_run_after_recovery_before_due(self):
        self.clock.advance(15)
        self.lose_connection()
        self.clock.advance(43)
        self.recover_connection()
        self.assertTrue(self.worker.state['online'])
        self.assertEqual(self.worker.snapshot()['scheduled_start'], self.schedule)
        self.assertEqual(self.adapter.writes, [])

        self.clock.advance(2)
        self.poll_and_check_schedule()
        self.poll_and_check_schedule()
        self.assertIsNone(self.worker.snapshot()['scheduled_start'])
        self.assertEqual(self.worker.state['state'], 1)
        self.assertEqual(self.adapter.writes, [(0xA0, [4]), (0xC4, [1])])
        self.assertEqual(self.cancelled_events(), [])

    def test_rescheduling_during_outage_uses_the_new_deadline(self):
        self.lose_connection()
        start = datetime.fromtimestamp(self.clock.time() + 120, timezone.utc)
        result = self.worker._execute('reschedule_start', {
            'schedule_id': self.schedule['id'], 'start_at': start.isoformat()})
        self.clock.advance(60)
        self.recover_connection()
        self.assertEqual(self.worker.snapshot()['scheduled_start'], result['state']['scheduled_start'])
        self.assertEqual(self.adapter.writes, [])
        self.clock.advance(60)
        self.poll_and_check_schedule()
        self.assertIsNone(self.worker.snapshot()['scheduled_start'])
        self.assertEqual(self.adapter.writes, [(0xA0, [4]), (0xC4, [1])])
        self.assertEqual(self.store.start_results(), [dict(id=result['state']['scheduled_start']['id'],
            memory=4, start_at=start.isoformat(), result='started', firing_id=self.worker.active)])

    def test_simulator_schedule_survives_usb_round_trip(self):
        self.worker._execute('set_mode', {'mode': 'simulator'})
        start = datetime.fromtimestamp(self.clock.time() + 45, timezone.utc)
        scheduled = self.worker._execute('schedule_start', {'memory': 4, 'start_at': start.isoformat()})
        scheduled = scheduled['state']['scheduled_start']
        self.worker._execute('set_mode', {'mode': 'physical', 'port': self.adapter.port})
        state = self.worker.snapshot()
        self.assertEqual(state['scheduled_start'], self.schedule)
        self.assertEqual(state['inactive_scheduled_starts'], [scheduled])
        self.assertFalse(state['update_idle'])
        self.clock.advance(30)
        self.worker._execute('set_mode', {'mode': 'simulator'})
        self.assertEqual(self.worker.snapshot()['scheduled_start'], scheduled)
        self.clock.advance(15)
        self.poll_and_check_schedule()
        self.assertEqual(self.adapter.writes, [])
        self.assertEqual(self.simulator.writes, [(0xA0, [4]), (0xC4, [1])])
        self.assertEqual(self.worker.snapshot()['inactive_scheduled_starts'], [self.schedule])

    def test_start_expires_when_its_usb_port_is_inactive(self):
        self.worker._execute('set_mode', {'mode': 'physical', 'port': self.other_usb.port})
        self.assertEqual(self.worker.snapshot()['inactive_scheduled_starts'], [self.schedule])
        self.assertFalse(self.worker.snapshot()['update_idle'])
        self.clock.advance(60)
        self.worker._execute('set_mode', {'mode': 'physical', 'port': self.adapter.port})
        self.poll_and_check_schedule()
        self.assert_cancelled_without_writes()
        self.assertEqual(self.other_usb.writes, [])
        self.assertEqual(self.store.start_results()[0]['result'], 'inactive')
        self.assertIn('origen estaba inactivo', self.cancelled_events()[0]['message'])

    def test_offline_at_due_cancels_and_does_not_run_on_later_recovery(self):
        self.clock.advance(self.due_in_seconds - 1)
        self.lose_connection()
        self.clock.advance(1)
        self.poll_and_check_schedule()
        self.assert_cancelled_without_writes()
        self.assertEqual(self.store.start_results()[0]['result'], 'no_modbus')

        self.clock.advance(1)
        self.recover_connection()
        self.assertTrue(self.worker.state['online'])
        self.assert_cancelled_without_writes()

    def test_connection_confirmation_that_finishes_after_due_cannot_run(self):
        self.clock.advance(15)
        self.lose_connection()
        self.clock.advance(self.due_in_seconds - 16)
        self.adapter.on_memory_read = lambda: self.clock.advance(2)
        self.recover_connection()
        self.assertTrue(self.worker.state['online'])
        self.assert_cancelled_without_writes()

    def test_changed_memory_on_recovery_cancels_without_writes(self):
        self.clock.advance(15)
        self.lose_connection()
        self.adapter.registers[MEMORIES[4] + 2] = 125
        self.clock.advance(1)
        self.recover_connection()
        self.assertTrue(self.worker.state['online'])
        self.assert_cancelled_without_writes()
        self.assertEqual(self.store.start_results()[0]['result'], 'memory_changed')

    def test_active_firing_on_recovery_cancels_without_writes(self):
        self.clock.advance(15)
        self.lose_connection()
        self.adapter.registers[0xCA] = 1
        self.clock.advance(1)
        self.recover_connection()
        self.assertTrue(self.worker.state['online'])
        self.assertEqual(self.worker.state['state'], 1)
        self.assert_cancelled_without_writes()
