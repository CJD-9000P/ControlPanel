"""Connection suggestions use simulated inputs and never send a kiln command."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from cjd_panel.modbus import CommunicationError, MEMORIES
from cjd_panel.store import Store
import cjd_panel.worker as worker_module
from cjd_panel.worker import Worker


class ReadOnlyAdapter:
    timeout = 0.05

    def __init__(self, mode, port, connection_issue):
        self.mode = mode
        self.port = port
        self.connection_issue = connection_issue
        self.state = 0
        self.closed = False
        self.writes = []

    def read(self, address, count=1):
        if self.connection_issue:
            raise CommunicationError(self.connection_issue)
        if address == 0xC9 and count == 6:
            return [1, self.state, 0, 0, 25, 25]
        if address in MEMORIES.values() and count == 40:
            return [25, 10] + [100, 0] * 19
        return [{0xA0: 1, 0xA1: 0, 0xA3: 0, 0xCA: self.state}[address]]

    def write(self, address, values):
        self.writes.append((address, values))
        raise AssertionError("A connection suggestion must not write to the adapter")

    def close(self):
        self.closed = True


class Probe:
    def __init__(self, port, get_issue):
        self.port = port
        self.get_issue = get_issue
        self.closed = False
        self.checks = 0

    def probe_response(self):
        self.checks += 1
        return self.get_issue()

    def close(self):
        self.closed = True


class ConnectionPromptTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.directory = Path(root.name)
        self.settings = self.directory / 'connection.json'
        self.store = Store(self.directory / 'cjd.sqlite3')
        self.addCleanup(self.store.close)
        self.port = str(self.directory / 'cjd-usb')
        self.other_port = str(self.directory / 'other-usb')
        self.ports = [self.port]
        self.physical_issue = None
        self.probe_issue = None
        self.adapters = []
        self.probes = []
        self.now = 1_000.0
        self.clock = patch.object(worker_module, 'time', wraps=time)
        patched_time = self.clock.start()
        patched_time.monotonic.side_effect = lambda: self.now
        self.addCleanup(self.clock.stop)
        probe_interval = patch.object(worker_module, 'PROBE_INTERVAL_SECONDS', 1)
        probe_interval.start()
        self.addCleanup(probe_interval.stop)

    def make_adapter(self, mode, port=None):
        if self.adapters:
            self.assertTrue(self.adapters[-1].closed)
            self.assertTrue(all(probe.closed for probe in self.probes))
        adapter = ReadOnlyAdapter(mode, (port or self.port) if mode == 'physical' else None,
                                  self.physical_issue if mode == 'physical' else None)
        self.adapters.append(adapter)
        return adapter

    def make_probe(self, port):
        self.assertEqual(self.adapters[-1].mode, 'simulator')
        probe = Probe(port, lambda: self.probe_issue)
        self.probes.append(probe)
        return probe

    def start_worker(self, mode='simulator', *, selected_port=None):
        adapter = self.make_adapter(mode)
        self.worker = Worker(adapter, self.store, interval=0.05, adapter_factory=self.make_adapter,
                             settings_path=self.settings, serial_ports=lambda: list(self.ports),
                             selected_port=selected_port, default_port=self.port,
                             probe_factory=self.make_probe)
        self.worker.start()
        self.addCleanup(self.worker.close)
        self.wait_for(lambda: self.worker.snapshot()['communication_status'] != 'connecting')
        return adapter

    def wait_for(self, condition):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = condition()
            if result:
                return result
            time.sleep(0.01)
        status = self.worker.snapshot()
        self.fail(f"Unexpected worker state: {status['mode']}, {status['communication_status']}, "
                  f"connection prompt: {status['connection_prompt']}")

    def advance(self, seconds=1):
        self.now += seconds

    def prompt(self):
        return self.worker.snapshot()['connection_prompt']

    def respond(self, prompt, action):
        return self.worker.submit('respond_connection_prompt', {
            'prompt_id': prompt['id'], 'action': action,
        }).result(3)

    def confirmed_read(self):
        return self.worker.submit('read').result(3)

    def test_configuration_one_fixed_read_no_write(self):
        adapter = self.start_worker('physical')
        normal = adapter.read
        requests = []

        def read(address, count=1):
            if count == 36:
                requests.append((address, count))
                block = [0] * count
                block[0x17], block[0x22] = 0, 3111
                return block
            return normal(address, count)

        adapter.read = read
        generation = self.worker.generation
        result = self.worker.submit('read_configuration', {'mode_generation': generation}).result(2)
        self.assertEqual(result['registers']['C2'], 3111)
        self.assertEqual(result['registers']['B7'], 0)
        self.assertNotIn('C4', result['registers'])
        with self.assertRaises(ValueError):
            self.worker.submit('read_configuration', {'mode_generation': generation+1}).result(2)
        self.assertEqual(requests, [(0xA0, 36)])
        self.assertFalse(adapter.writes)

    def test_configuration_partial_failure_keeps_backup_and_never_retries(self):
        adapter = self.start_worker('physical')
        normal = adapter.read
        block = [0] * 36
        block[9], block[35] = 2, 712

        def read(address, count=1):
            if (address, count) == (0xA0, 36):
                return block.copy()
            if address in (0xB7, 0xC2):
                return [block[address-0xA0]]
            return normal(address, count)

        def write(address, values):
            adapter.writes.append((address, values))
            if address == 0xC2:
                raise CommunicationError('Fallo simulado')
            block[address-0xA0] = values[0]

        adapter.read, adapter.write = read, write
        view = self.worker.submit('read_configuration', {'mode_generation': 0}).result(2)
        data = dict(mode_generation=0, token=view['token'], confirmed=True, al4=4, run=3111)
        with self.assertRaises(CommunicationError):
            self.worker.submit('apply_configuration', data).result(2)
        self.assertEqual(adapter.writes, [(0xB7, [4]), (0xC2, [3111])])
        backup = self.store.controller_presets(self.worker._memory_source())[0]
        self.assertEqual(backup['registers'], view['registers'])
        self.assertEqual(len(backup['registers']), 36)
        self.assertEqual((block[0x17], block[0x22]), (4, 0))

    def test_available_prompt_uses_preferred_port_and_can_rearm_after_loss(self):
        # A selected port may have a stable symlink even when the enumerator reports the target.
        selected = self.directory / 'stable'
        selected.symlink_to(self.port)
        self.ports = [self.other_port, self.port]
        self.start_worker(selected_port=str(selected))
        prompt = self.wait_for(self.prompt)
        self.assertEqual(prompt['kind'], 'physical_available')
        self.assertEqual(Path(prompt['port']).resolve(), Path(self.port))
        self.assertIsNone(prompt['reason'])
        self.assertNotIn('connection_prompt', self.worker.snapshot(compact=True))

        self.respond(prompt, 'keep')
        checks = sum(probe.checks for probe in self.probes)
        self.advance(2)
        self.wait_for(lambda: sum(probe.checks for probe in self.probes) > checks)
        self.assertIsNone(self.prompt())
        self.assertEqual(self.worker.snapshot()['mode'], 'simulator')

        probe = self.probes[-1]
        self.ports.remove(self.port)
        self.advance(2)
        self.wait_for(lambda: probe.closed)
        self.ports.append(self.port)
        self.advance(2)
        renewed = self.wait_for(self.prompt)
        self.assertNotEqual(renewed['id'], prompt['id'])
        self.assertEqual(Path(renewed['port']).resolve(), Path(self.port))
        self.assertTrue(all(not adapter.writes for adapter in self.adapters))

    def test_switch_rechecks_the_previous_probe_result(self):
        self.start_worker()
        prompt = self.wait_for(self.prompt)
        self.probe_issue = 'no_response'
        # The background probe clock has not advanced. The action itself must revalidate.
        with self.assertRaises(ValueError):
            self.respond(prompt, 'switch')
        self.assertEqual(self.worker.snapshot()['mode'], 'simulator')
        self.assertTrue(self.worker.snapshot()['online'])
        self.assertEqual(len(self.adapters), 1)
        self.assertIsNone(self.prompt())

    def test_approved_switch_closes_probe_and_keeps_hardware_read_only(self):
        self.start_worker()
        prompt = self.wait_for(self.prompt)
        result = self.respond(prompt, 'switch')
        self.assertEqual(result['state']['mode'], 'physical')
        self.assertTrue(result['state']['online'])
        self.assertIsNone(result['state']['connection_prompt'])
        self.assertTrue(all(probe.closed for probe in self.probes))
        self.assertTrue(all(not adapter.writes for adapter in self.adapters))
        self.assertEqual(json.loads(self.settings.read_text()), {'mode': 'physical', 'port': self.port})

    def test_pending_approval_cannot_switch_during_an_active_coccion(self):
        adapter = self.start_worker()
        prompt = self.wait_for(self.prompt)
        adapter.state = 1
        self.confirmed_read()
        with self.assertRaises(ValueError):
            self.respond(prompt, 'switch')
        self.assertEqual(self.worker.snapshot()['mode'], 'simulator')
        self.assertIsNotNone(self.worker.snapshot()['active_firing'])
        self.wait_for(lambda: self.prompt() is None)

        for state in (1, 2):
            adapter.state = state
            self.advance(2)
            self.confirmed_read()
            self.assertIsNone(self.prompt())
        adapter.state = 0
        self.advance(2)
        self.confirmed_read()
        self.assertEqual(self.wait_for(self.prompt)['kind'], 'physical_available')

    def test_scheduled_coccion_defers_positive_prompt(self):
        self.probe_issue = 'no_response'
        self.start_worker()
        self.worker.submit('schedule_start', {
            'start_at': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            'memory': 1,
        }).result(3)
        self.probe_issue = None
        self.advance(2)
        self.confirmed_read()
        self.assertIsNone(self.prompt())
        self.assertIsNotNone(self.worker.snapshot()['scheduled_start'])

        self.worker.submit('cancel_start').result(3)
        self.advance(2)
        self.assertEqual(self.wait_for(self.prompt)['kind'], 'physical_available')

    def test_usb_missing_prompt_only_after_initial_physical_wait(self):
        self.ports = []
        self.physical_issue = 'usb_missing'
        self.start_worker('physical')
        deadline = worker_module.USB_PROMPT_SECONDS
        self.advance(deadline - 1)
        with self.assertRaises(CommunicationError):
            self.confirmed_read()
        self.assertIsNone(self.prompt())
        self.advance(1)
        prompt = self.wait_for(self.prompt)
        self.assertEqual(prompt['kind'], 'physical_unavailable')
        self.assertEqual(prompt['reason'], 'usb_missing')
        self.respond(prompt, 'keep')

        self.advance(deadline + 1)
        with self.assertRaises(CommunicationError):
            self.confirmed_read()
        self.assertIsNone(self.prompt())
        self.assertEqual(self.worker.snapshot()['mode'], 'physical')

    def test_switch_from_initial_no_response_to_simulator(self):
        self.physical_issue = 'no_response'
        self.start_worker('physical')
        self.advance(worker_module.USB_PROMPT_SECONDS + 1)
        prompt = self.wait_for(self.prompt)
        self.assertEqual((prompt['kind'], prompt['reason']), ('physical_unavailable', 'no_response'))
        result = self.respond(prompt, 'switch')
        self.assertTrue(result['state']['online'])
        self.assertEqual(result['state']['mode'], 'simulator')
        self.assertTrue(all(not adapter.writes for adapter in self.adapters))

    def test_initial_usb_prompt_keeps_last_diagnosis_during_stabilization(self):
        adapter = self.make_adapter('physical')
        worker = Worker(adapter, self.store, serial_ports=lambda: self.ports,
                        probe_factory=self.make_probe)
        worker._physical_started_at = self.now
        prompt_id = None
        for elapsed, issue, expected_reason in (
            (59, 'no_response', None),
            (1, 'settling', 'no_response'),
            (2, 'no_response', 'no_response'),
            (2, 'settling', 'no_response'),
            (2, 'port_unavailable', 'port_unavailable'),
            (2, 'settling', 'port_unavailable'),
        ):
            with self.subTest(issue=issue, expected_reason=expected_reason):
                self.advance(elapsed)
                adapter.connection_issue = issue
                with self.assertRaises(CommunicationError) as failure:
                    worker._poll(refresh_memories=False)
                worker._offline(failure.exception)
                worker._check_connection_prompt()
                snapshot = worker.snapshot()
                prompt = snapshot['connection_prompt']
                self.assertEqual(snapshot['modbus_diagnosis']['reason'], expected_reason or issue)
                self.assertEqual(prompt and prompt['reason'], expected_reason)
                if prompt:
                    prompt_id = prompt_id or prompt['id']
                    self.assertEqual(prompt['id'], prompt_id)
        self.assertEqual(adapter.writes, [])

    def test_initial_failure_prompt_is_dismissed_on_unplug_until_replug(self):
        self.physical_issue = 'no_response'
        self.start_worker('physical')
        self.advance(worker_module.USB_PROMPT_SECONDS + 1)
        before = self.wait_for(self.prompt)
        self.ports = []
        self.advance(2)
        self.wait_for(lambda: self.prompt() is None)
        self.advance(worker_module.USB_PROMPT_SECONDS + 1)
        with self.assertRaises(CommunicationError):
            self.confirmed_read()
        self.assertIsNone(self.prompt())
        self.ports = [self.port]
        self.advance(2)
        after = self.wait_for(self.prompt)
        self.assertNotEqual(before['id'], after['id'])
        self.assertEqual(after['reason'], 'no_response')

    def test_stale_negative_approval_cannot_abandon_recovered_physical_link(self):
        self.physical_issue = 'no_response'
        adapter = self.start_worker('physical')
        self.advance(worker_module.USB_PROMPT_SECONDS + 1)
        prompt = self.wait_for(self.prompt)
        # Recover while the test's background polling clock is still frozen.
        adapter.connection_issue = None
        adapter.state = 1
        with self.assertRaises(ValueError):
            self.respond(prompt, 'switch')
        state = self.worker.snapshot()
        self.assertEqual(state['mode'], 'physical')
        self.assertTrue(state['online'])
        self.assertIsNotNone(state['active_firing'])
        self.assertIsNone(state['connection_prompt'])
        self.assertEqual(adapter.writes, [])

    def test_later_usb_loss_after_initial_sync_does_not_offer_simulator(self):
        adapter = self.start_worker('physical')
        self.assertTrue(self.worker.snapshot()['online'])
        self.ports = []
        adapter.connection_issue = 'usb_missing'
        self.advance(worker_module.USB_PROMPT_SECONDS + 1)
        with self.assertRaises(CommunicationError):
            self.confirmed_read()
        self.advance(worker_module.USB_PROMPT_SECONDS + 1)
        with self.assertRaises(CommunicationError):
            self.confirmed_read()
        self.assertIsNone(self.prompt())
        self.assertEqual(self.worker.snapshot()['mode'], 'physical')

    def test_other_ports_are_not_probed(self):
        self.ports = [self.other_port]
        self.start_worker()
        self.advance(10)
        self.confirmed_read()
        self.assertEqual(self.probes, [])
        self.assertIsNone(self.prompt())
