"""Adaptador físico probado contra PTY propio, nunca contra /dev/ttyUSB1."""
from contextlib import closing
from dataclasses import replace
import errno
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cjd_panel.serial_adapter as serial_module
import cjd_panel.worker as worker_module
from cjd_panel.modbus import SimulatedRTU, CommunicationError
from cjd_panel.serial_adapter import PhysicalRTU, SerialConfig, serial_client
from cjd_panel.store import Store
from cjd_panel.worker import Worker


class SerialPTYTest(unittest.TestCase):
    def setUp(self):
        try:serial_client(SerialConfig())
        except CommunicationError as exc:self.skipTest(str(exc))
        self.sim=SimulatedRTU(segment_seconds=60)
        self.config=SerialConfig(port=self.sim.server.port,timeout=.15,settle_seconds=0,reconnect_seconds=0)
        self.physical=PhysicalRTU(self.config)
    def tearDown(self):
        if hasattr(self,'physical'):self.physical.close()
        if hasattr(self,'sim'):self.sim.close()

    def test_already_present_port_reads_only_and_parameters_match_reference(self):
        values=self.physical.read(0xC9,6)
        self.assertEqual(values[1],0)
        self.assertEqual(values[4],25)
        self.assertEqual(self.sim.furnace.write_log,[])
        p=self.physical.client.comm_params
        self.assertEqual((p.baudrate,p.bytesize,p.parity,p.stopbits),(9600,8,'N',2))
        self.assertEqual(self.physical.client.transaction.retries,0)

    def test_fc16_control_ack_and_readback_on_pty(self):
        self.physical.read(0xCA)
        for command,state in [(1,1),(3,2),(4,1),(2,0)]:
            self.physical.write(0xC4,[command])
            self.assertEqual(self.physical.read(0xCA),[state])

    def test_no_write_opens_port_implicitly(self):
        with self.assertRaises(CommunicationError):self.physical.write(0xC4,[1])
        self.assertEqual(self.sim.furnace.write_log,[])

    def test_exclusive_client_blocks_second_client(self):
        self.physical.read(0xCA)
        second=PhysicalRTU(self.config)
        try:
            with self.assertRaises(CommunicationError):second.read(0xCA)
            self.assertEqual(self.sim.furnace.write_log,[])
        finally:second.close()

    def test_native_exclusivity_also_blocks_ports_with_separate_lock_directories(self):
        with tempfile.TemporaryDirectory() as temporary, closing(PhysicalRTU(self.config)) as second:
            folder = Path(temporary)
            with patch.object(serial_module, '_lock_directories', return_value=(folder / 'first',)):
                self.physical.read(0xCA)
            with patch.object(serial_module, '_lock_directories', return_value=(folder / 'second',)):
                with self.assertRaises(CommunicationError):
                    second.read(0xCA)
        self.assertEqual(self.sim.furnace.write_log, [])

    def test_refuses_a_nonprivate_lock_directory_before_opening_port(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / 'not-private'
            directory.mkdir()
            directory.chmod(0o755)
            with patch.object(serial_module, '_lock_directories', return_value=(directory,)), \
                    patch.object(serial_module, 'serial_client') as client:
                with self.assertRaisesRegex(CommunicationError, 'directorio de bloqueos Modbus debe ser privado'):
                    self.physical.read(0xCA)
            client.assert_not_called()

    def test_read_only_runtime_directory_uses_the_private_fallback(self):
        primary, fallback = Path('/run/user/cjd-test'), Path('/tmp/cjd-test')
        with patch.object(serial_module, '_lock_directories', return_value=(primary, fallback)), \
                patch.object(serial_module, '_open_lock_in', side_effect=[OSError(errno.EROFS, 'solo lectura'), 42]) as opened:
            self.assertEqual(serial_module._open_port_lock(self.config.port), 42)
        self.assertEqual([call.args for call in opened.call_args_list],
                         [(primary, self.config.port), (fallback, self.config.port)])

    def test_missing_port_and_reappearance_at_same_path(self):
        # Enlace de /dev/pts reservado a la prueba; no se modifica ningún /dev.
        missing=PhysicalRTU(replace(self.config,port='/dev/cjd-test-port-that-does-not-exist'))
        try:
            with self.assertRaisesRegex(CommunicationError,'ausente'):missing.read(0xCA)
            missing.port=self.sim.server.port
            missing.config=self.config
            self.assertEqual(missing.read(0xCA),[0])
        finally:missing.close()

    def test_lost_write_ack_does_not_repeat_write(self):
        self.physical.read(0xCA)
        self.sim.simulate('lost_ack')
        with self.assertRaisesRegex(CommunicationError, 'Escritura no confirmada'):
            self.physical.write(0xC4,[1])
        self.assertEqual(self.physical.read(0xCA),[1])
        self.assertEqual(len([x for x in self.sim.furnace.write_log if x[0]==0xC4 and x[1]==[1]]),1)

    def test_removed_port_before_write_reports_that_no_request_was_sent(self):
        self.physical.read(0xCA)
        client = self.physical.client
        with patch.object(self.physical, '_identity', side_effect=FileNotFoundError), \
                patch.object(client, 'write_registers') as write:
            with self.assertRaisesRegex(CommunicationError, 'Escritura no enviada'):
                self.physical.write(0xC4, [1])
            write.assert_not_called()
        self.assertEqual(self.sim.furnace.write_log, [])

    def test_read_timeout_explains_loss_of_response_in_spanish(self):
        self.assertEqual(self.physical.read(0xCA), [0])
        self.sim.simulate('offline')
        with self.assertRaisesRegex(CommunicationError, 'El programador no responde por RS485') as result:
            self.physical.read(0xCA)
        self.assertNotIn('retries', str(result.exception))
        self.sim.simulate('online')
        self.assertEqual(self.physical.read(0xCA), [0])
        self.assertEqual(self.sim.furnace.write_log, [])

    def test_physical_probe_validates_response_without_writes(self):
        self.assertIsNone(self.physical.probe_response())
        self.sim.simulate('offline')
        self.assertEqual(self.physical.probe_response(), 'no_response')
        self.sim.simulate('online')
        self.assertIsNone(self.physical.probe_response())
        self.assertEqual(self.sim.furnace.write_log, [])

    def wait_for_state(self, worker, condition):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = worker.snapshot()
            if condition(state):
                return state
            time.sleep(.01)
        self.fail(f"Expected state not observed: {worker.snapshot()}")

    def test_dedicated_physical_can_start_saved_curve_after_recovery(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        store = Store(Path(directory) / 'test.sqlite3')
        self.addCleanup(store.close)
        segments = [{'temperature': 25 if i == 0 else 100,
                     'minutes': 10 if i == 0 else 0} for i in range(20)]
        saved = store.save_profile({'name': 'Curva de ensayo', 'segments': segments})
        self.sim.simulate('offline')
        worker = Worker(self.physical, store, interval=.05, dedicated=True,
                        selected_port=self.config.port, serial_ports=lambda: [self.config.port])
        worker.start()
        self.addCleanup(worker.close)
        self.wait_for_state(worker, lambda state: state['communication_status'] == 'offline')
        self.assertEqual(self.sim.furnace.write_log, [])

        self.sim.simulate('online')
        ready = self.wait_for_state(worker, lambda state: state['online'])
        self.assertEqual(ready['mode'], 'physical')
        self.assertEqual(ready['state'], 0)
        self.assertEqual(set(ready['memories']), {1, 2, 3, 4})
        self.assertEqual(self.sim.furnace.write_log, [])
        result = worker.submit('run_library', dict(
            memory=4, profile_id=saved['id'], expected_program=saved['segments'],
            expected_memory=ready['memories'][4], mode_generation=ready['mode_generation'],
        )).result(5)
        self.assertEqual(result['state']['state'], 1)
        self.assertEqual(store.firing(result['state']['active_firing'])['name'], saved['name'])
        self.assertEqual(sum(address == 0xC4 and values == [1] for address, values, *_ in self.sim.furnace.write_log), 1)

    def start_worker_with_usb_in_backoff(self):
        # Move the reconnect and prompt clocks together while PyModbus still sees real PTY timeouts.
        now = [1_000.0]
        for module in (serial_module, worker_module):
            clock = self.enterContext(patch.object(module, 'time', wraps=time))
            clock.monotonic.side_effect = lambda: now[0]
        self.physical.config = replace(self.config, reconnect_seconds=5)
        self.sim.simulate('offline')
        directory = self.enterContext(tempfile.TemporaryDirectory())
        store = Store(Path(directory) / 'test.sqlite3')
        self.addCleanup(store.close)

        def simulator_factory(mode):
            self.assertEqual(mode, 'simulator')
            return SimulatedRTU()

        worker = Worker(self.physical, store, interval=.05, adapter_factory=simulator_factory,
                        default_port=self.config.port, serial_ports=lambda: [self.config.port],
                        probe_factory=lambda port: PhysicalRTU(replace(self.physical.config, port=port)))
        worker.start()
        self.addCleanup(worker.close)
        self.wait_for_state(worker, lambda state: state['communication_status'] == 'offline')
        now[0] += worker_module.USB_PROMPT_SECONDS + 1
        with self.assertRaises(CommunicationError):
            worker.submit('read').result(3)
        state = self.wait_for_state(worker, lambda state: state['connection_prompt'] is not None)
        self.assertGreater(self.physical.next_attempt, now[0])
        self.assertEqual(state['connection_prompt']['reason'], 'no_response')
        return worker, state['connection_prompt'], now

    def test_negative_usb_prompt_waits_for_recovery_during_real_backoff(self):
        worker, prompt, now = self.start_worker_with_usb_in_backoff()
        self.sim.simulate('online')
        self.sim.simulate('run')
        writes = list(self.sim.furnace.write_log)
        response = worker.submit('respond_connection_prompt', {
            'action': 'switch', 'prompt_id': prompt['id'],
        }).result(3)
        self.assertEqual(response['state']['mode'], 'physical')
        self.assertTrue(response['state']['connection_prompt']['checking'])
        self.assertFalse(worker.snapshot()['online'])

        now[0] = self.physical.next_attempt + 1
        recovered = self.wait_for_state(worker, lambda state: state['online'])
        self.assertEqual(recovered['mode'], 'physical')
        self.assertEqual(recovered['state'], 1)
        self.assertIsNone(recovered['connection_prompt'])
        self.assertEqual(self.sim.furnace.write_log, writes)

    def test_negative_usb_prompt_switches_after_fresh_timeout(self):
        worker, prompt, now = self.start_worker_with_usb_in_backoff()
        response = worker.submit('respond_connection_prompt', {
            'action': 'switch', 'prompt_id': prompt['id'],
        }).result(3)
        self.assertEqual(response['state']['mode'], 'physical')
        self.assertTrue(response['state']['connection_prompt']['checking'])

        attempt = self.physical.connection_attempt
        now[0] = self.physical.next_attempt + 1
        self.wait_for_state(worker, lambda state: self.physical.connection_attempt > attempt)
        now[0] += worker_module.PROBE_INTERVAL_SECONDS
        switched = self.wait_for_state(worker, lambda state: state['mode'] == 'simulator')
        self.assertIsNone(switched['connection_prompt'])
        self.assertEqual(self.sim.furnace.write_log, [])

    def test_settle_delay_does_not_claim_valid_reading(self):
        self.physical.config=replace(self.config,settle_seconds=.15)
        with self.assertRaisesRegex(CommunicationError,'estabilización'):self.physical.read(0xCA)
        time.sleep(.2)
        self.assertEqual(self.physical.read(0xCA),[0])

    def test_legacy_dynamic_block_fallback_is_read_only(self):
        self.physical.read(0xCA)
        client = self.physical.client
        read = client.read_holding_registers
        calls=[]
        def fallback(address, *, count, **kwargs):
            calls.append((address,count))
            if address == 0xC9 and count == 6:
                return SimpleNamespace(dev_id=1, exception_code=2, isError=lambda: True)
            return read(address, count=count, **kwargs)
        with patch.object(client, 'read_holding_registers', side_effect=fallback):
            values = self.physical.read(0xC9, 6)
        self.assertEqual(values[1],0)
        self.assertEqual(values[4],25)
        self.assertEqual(calls,[(0xC9,6),(0xC9,2),(0xCC,1),(0xCD,2)])
        self.assertFalse(self.physical.dynamic_block_supported)
        self.assertIs(self.physical.client, client)
        self.assertEqual(self.sim.furnace.write_log,[])

    def test_transient_dynamic_read_failure_can_recover_using_one_block(self):
        self.sim.simulate('offline')
        with self.assertRaises(CommunicationError):
            self.physical.read(0xC9, 6)
        self.assertIsNone(self.physical.dynamic_block_supported)
        self.sim.simulate('online')
        self.assertEqual(self.physical.read(0xC9, 6)[4], 25)
        self.assertIs(self.physical.dynamic_block_supported, True)

    def test_silent_legacy_device_falls_back_after_confirming_partial_reads(self):
        self.sim.simulate('offline')
        for _ in range(2):
            with self.assertRaises(CommunicationError):
                self.physical.read(0xC9, 6)
            self.assertIsNone(self.physical.dynamic_block_supported)
        self.sim.simulate('online')
        self.assertEqual(self.physical.read(0xC9, 6)[4], 25)
        self.assertIs(self.physical.dynamic_block_supported, False)
        self.assertFalse(self.sim.furnace.write_log)

    def test_invalid_write_values_are_rejected_before_modbus(self):
        self.physical.read(0xCA)
        for value in (True, -32769, 65536):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.physical.write(0xC4, [value])
        self.assertFalse(self.sim.furnace.write_log)

    def test_physical_adapter_detects_already_running_without_writes(self):
        self.sim.simulate('run')
        before=list(self.sim.furnace.write_log)
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'test.sqlite3')
            worker=Worker(self.physical,store,interval=.1)
            worker.start()
            try:
                worker.submit('read').result(3)
                self.assertEqual(worker.snapshot()['state'],1)
                self.assertEqual(store.firings()[0]['mode'],'physical')
                self.assertEqual(self.sim.furnace.write_log,before)
            finally:
                worker.close()
                store.close()


class ModeSwitchTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.tmp.name)/'app.sqlite3')
        self.adapters=[]
        def factory(mode, port=None):
            if self.adapters:self.assertTrue(self.adapters[-1].stop_event.is_set())
            adapter=SimulatedRTU(segment_seconds=60,timeout=.1)
            adapter.mode=mode
            adapter.port=(port or '/dev/pts/test-only') if mode=='physical' else None
            if mode=='physical':
                segments=adapter.furnace.segments(4)
                segments[1]=(321,17)
                adapter.furnace.set_memory(4,segments)
            self.adapters.append(adapter)
            return adapter
        self.factory=factory
        self.worker=Worker(factory('simulator'),self.store,interval=.05,
            adapter_factory=factory,settings_path=Path(self.tmp.name)/'connection.json',
            serial_ports=lambda: ['/dev/ttyUSB0', '/dev/ttyUSB1'])
        self.worker.start()
        self.worker.submit('read').result(3)
    def tearDown(self):
        self.worker.close()
        self.store.close()
        self.tmp.cleanup()

    def test_switch_closes_before_open_clears_cached_program_and_writes_nothing(self):
        simulated_memories=self.worker.snapshot()['memories']
        self.worker.submit('set_mode',{'mode':'physical'}).result(4)
        state=self.worker.snapshot()
        self.assertEqual(state['mode'],'physical')
        self.assertFalse(state['simulator_enabled'])
        self.assertTrue(state['physical_usb_supported'])
        self.assertTrue(state['online'])
        self.assertNotEqual(state['memories'],simulated_memories)
        self.assertEqual(state['memories'][4][1],{'temperature':321,'minutes':17})
        self.assertTrue(all(a.furnace.write_log==[] for a in self.adapters))
        import json
        self.assertEqual(json.loads((Path(self.tmp.name)/'connection.json').read_text())['mode'],'physical')
        self.worker.submit('set_mode',{'mode':'simulator'}).result(4)
        self.assertEqual(self.worker.snapshot()['mode'],'simulator')
        self.assertEqual(self.worker.snapshot()['memories'],simulated_memories)
        self.assertEqual(len(self.adapters),3)

    def test_selected_usb_port_is_validated_and_saved_across_mode_changes(self):
        import json

        settings = Path(self.tmp.name) / 'connection.json'
        self.assertEqual(self.worker.snapshot()['serial_ports'], ['/dev/ttyUSB0', '/dev/ttyUSB1'])
        with self.assertRaises(ValueError):
            self.worker.submit('set_mode', {'mode': 'physical', 'port': '/dev/null'}).result(3)
        for port in ('/dev/ttyUSB0', '/dev/ttyUSB1'):
            self.worker.submit('set_mode', {'mode': 'physical', 'port': port}).result(3)
            self.assertEqual(self.worker.snapshot()['port'], port)
            self.assertEqual(json.loads(settings.read_text()), {'mode': 'physical', 'port': port})
        self.worker.submit('set_mode', {'mode': 'simulator'}).result(3)
        self.worker.submit('set_mode', {'mode': 'physical'}).result(3)
        self.assertEqual(self.worker.snapshot()['port'], '/dev/ttyUSB1')
        self.assertTrue(all(adapter.furnace.write_log == [] for adapter in self.adapters))

    def test_switch_while_running_or_paused_is_rejected_without_stop(self):
        self.worker.submit('run',{'memory':1}).result(3)
        for pause in (False,True):
            if pause:self.worker.submit('pause').result(3)
            count=len(self.adapters[0].furnace.write_log)
            with self.assertRaises(ValueError):self.worker.submit('set_mode',{'mode':'physical'}).result(3)
            self.assertEqual(len(self.adapters),1)
            self.assertEqual(len(self.adapters[0].furnace.write_log),count)

    def test_old_queued_run_cannot_execute_after_mode_switch(self):
        gate,entered=threading.Event(),threading.Event()
        execute=self.worker._execute
        def blocked(op,data,**kwargs):
            if op=='read':entered.set();gate.wait(2)
            return execute(op,data,**kwargs)
        self.worker._execute=blocked
        first=self.worker.submit('read')
        self.assertTrue(entered.wait(1))
        change=self.worker.submit('set_mode',{'mode':'physical'})
        oldrun=self.worker.submit('run',{'memory':1},origin='mqtt')
        gate.set()
        first.result(3);change.result(3)
        with self.assertRaisesRegex(ValueError,'origen de comunicación'):oldrun.result(3)
        self.assertTrue(all(not a.furnace.write_log for a in self.adapters))

    def test_physical_session_and_history_have_correct_mode(self):
        self.store.enable_mqtt_history()
        self.worker.submit('set_mode',{'mode':'physical'}).result(3)
        self.worker.submit('run',{'memory':1}).result(3)
        self.worker.submit('stop').result(3)
        session=self.store.firings()[0]
        self.assertEqual(session['mode'],'physical')
        import json
        self.assertTrue(all(json.loads(r['payload'])['mode']=='physical' for r in self.store.mqtt_history_batch()))


if __name__=='__main__':unittest.main()
