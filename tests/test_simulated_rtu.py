from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import errno
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from cjd_panel import modbus
from cjd_panel.modbus import CommunicationError, SimulatedRTU
from cjd_panel.store import Store


class SimulatedRTUTests(unittest.TestCase):
    def simulator(self, **options):
        sim = SimulatedRTU(**options)
        self.addCleanup(sim.close)
        return sim

    def test_partial_write_and_eagain_continue_the_same_frame(self):
        sim = self.simulator()
        write = os.write
        sizes = []

        def partial(fd, data):
            if fd != sim.fd:
                return write(fd, data)
            sizes.append(len(data))
            if len(sizes) == 1:
                raise BlockingIOError(errno.EAGAIN, 'PTY ocupado')
            return write(fd, data[:3])

        with patch.object(modbus.os, 'write', side_effect=partial):
            sim.write(0xB7, [45])
            self.assertEqual(sim.read(0xB7), [45])
        self.assertEqual(sizes[:4], [11, 11, 8, 5])
        self.assertEqual(sim.server.frames_received, 2)

    def test_write_deadline_covers_retry_on_eagain(self):
        sim = self.simulator(timeout=0.07)
        with patch.object(modbus.os, 'write', side_effect=BlockingIOError(errno.EAGAIN, 'PTY ocupado')):
            with self.assertRaisesRegex(CommunicationError, 'Solicitud RTU incompleta'):
                sim.read(0xA0)
        self.assertEqual(sim.server.frames_received, 0)

    def test_invalid_register_encoding_never_sends_frame(self):
        sim = self.simulator()
        with patch.object(sim, '_exchange') as exchange:
            for value in (70000, -40000, True, 1.5, '5'):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    sim.write(0xB7, [value])
            exchange.assert_not_called()

    def test_setting_limits_and_signed_values(self):
        sim = self.simulator()
        sim.write(0xA4, [-1999])
        self.assertEqual(sim.read(0xA4), [-1999])
        for address, value in ((0xA4, -2000), (0xB7, 10000), (0xB8, 1), (0xB7, 65535)):
            before = sim.read(address)
            with self.subTest(address=address, value=value), self.assertRaisesRegex(CommunicationError, 'Modbus 3'):
                sim.write(address, [value])
            self.assertEqual(sim.read(address), before)
        sim.simulate('run')
        with self.assertRaisesRegex(CommunicationError, 'Modbus 3'):
            sim.write(0xB7, [10])

    def test_failed_sqlite_save_restores_memory_even_when_log_is_empty(self):
        with TemporaryDirectory() as directory, closing(Store(Path(directory) / 'panel.sqlite3')) as store:
            sim = SimulatedRTU(store=store)
            try:
                previous = sim.read(0x00, 40)
                self.assertNotEqual(previous[0], 38)

                def fail_save(*args):
                    sim.furnace.write_log.clear()
                    raise sqlite3.OperationalError('escritura SQLite de prueba')

                with patch.object(store, 'save_simulator_memory', side_effect=fail_save), self.assertLogs(modbus.logger):
                    with self.assertRaisesRegex(CommunicationError, 'Modbus 4'):
                        sim.write(0x00, [38])
                self.assertEqual(sim.read(0x00, 40), previous)
                self.assertEqual(store.simulator_memories(), {})
                sim.write(0x00, [38])
                self.assertEqual(store.simulator_memories()[1][0][0], 38)
            finally:
                sim.close()

    def test_server_failure_stops_actions_and_close_releases_descriptors(self):
        sim = self.simulator()
        descriptors = (sim.fd, sim.server.master_fd, sim.server.slave_fd)
        with patch.object(sim.server, '_consume_frames', side_effect=OSError('PTY de prueba')), self.assertLogs(modbus.logger):
            with self.assertRaisesRegex(CommunicationError, 'detenido'):
                sim.read(0xA0)
        self.assertTrue(sim.stop_event.is_set())
        with self.assertRaisesRegex(CommunicationError, 'detenido'):
            sim.simulate('online')
        self.assertTrue(sim.commands.empty())
        sim.close()
        sim.close()
        for fd in descriptors:
            with self.assertRaises(OSError):
                os.fstat(fd)

    def test_close_cancels_an_exchange_that_is_waiting_for_a_reply(self):
        sim = self.simulator(timeout=4)
        sim.simulate('offline')
        written = threading.Event()
        write = os.write
        fd = sim.fd

        def signal_write(client, data):
            result = write(client, data)
            if client == fd:
                written.set()
            return result

        with patch.object(modbus.os, 'write', side_effect=signal_write), ThreadPoolExecutor(1) as pool:
            reading = pool.submit(sim.read, 0xA0)
            self.assertTrue(written.wait(1))
            sim.close()
            with self.assertRaisesRegex(CommunicationError, 'detenido'):
                reading.result(timeout=1)
        self.assertIsNone(sim.fd)

    def test_close_times_out_during_persistence_and_server_closes_when_unblocked(self):
        saving, release = threading.Event(), threading.Event()
        with TemporaryDirectory() as directory, closing(Store(Path(directory) / 'panel.sqlite3')) as store:
            with closing(SimulatedRTU(timeout=5, store=store)) as sim:
                descriptors = (sim.fd, sim.server.master_fd, sim.server.slave_fd)
                save = store.save_simulator_memory

                def delayed_save(*args):
                    saving.set()
                    self.assertTrue(release.wait(6))
                    save(*args)

                with patch.object(store, 'save_simulator_memory', side_effect=delayed_save), ThreadPoolExecutor(1) as pool:
                    writing = pool.submit(sim.write, 0x00, [38])
                    try:
                        self.assertTrue(saving.wait(2))
                        with self.assertRaisesRegex(CommunicationError, 'No se pudo detener el servidor PTY'):
                            sim.close()
                        self.assertTrue(sim.thread.is_alive())
                        for fd in descriptors:
                            os.fstat(fd)
                        with self.assertRaisesRegex(CommunicationError, 'detenido'):
                            writing.result(timeout=1)
                        with self.assertRaisesRegex(CommunicationError, 'detenido'):
                            sim.simulate('online')
                    finally:
                        release.set()
                        sim.close()

                self.assertEqual(store.simulator_memories()[1][0][0], 38)
                for fd in descriptors:
                    with self.assertRaises(OSError):
                        os.fstat(fd)

    def test_worker_thread_start_failure_releases_all_open_descriptors(self):
        reference, _ = modbus._simulator_reference()
        server = reference.RTUServer
        descriptors = []
        open_fd = os.open

        def record_server(furnace):
            server_instance = server(furnace)
            descriptors.extend((server_instance.master_fd, server_instance.slave_fd))
            return server_instance

        def record_open(*args, **kwargs):
            fd = open_fd(*args, **kwargs)
            descriptors.append(fd)
            return fd

        with (patch.object(reference, 'RTUServer', side_effect=record_server),
              patch.object(modbus.os, 'open', side_effect=record_open),
              patch.object(threading.Thread, 'start', side_effect=RuntimeError('fallo al crear hilo'))):
            with self.assertRaisesRegex(RuntimeError, 'fallo al crear hilo'):
                SimulatedRTU()
        self.assertEqual(len(descriptors), 3)
        for fd in descriptors:
            with self.assertRaises(OSError):
                os.fstat(fd)

    def test_reference_is_optional_until_simulator_is_opened(self):
        subprocess.run([sys.executable, '-B', '-c', '''
from pathlib import Path
import sys
from cjd_panel import modbus, serial_adapter
assert 'cjd_reference_simulator' not in sys.modules
modbus.SOURCE = Path('/archivo-de-referencia-inexistente.py')
try:
    modbus.SimulatedRTU()
except modbus.CommunicationError:
    assert 'cjd_reference_simulator' not in sys.modules
else:
    raise AssertionError('La referencia faltante no produjo un error')
'''], check=True, timeout=5)
