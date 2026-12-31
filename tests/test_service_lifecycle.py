from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import selectors
import signal
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.request import urlopen

from cjd_panel import __main__ as service
from cjd_panel.store import Store


class ServiceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.args = ['cjd_panel', '--config', str(self.directory / '.panel.json'),
                     '--data-dir', str(self.directory), '--port', '0', '--no-mqtt']

    def test_startup_failures_release_store_and_adapter(self):
        (self.directory / 'connection.json').write_text(json.dumps({
            'mode': 'physical', 'port': '/dev/ttyUSB7',
        }))
        original_handler = signal.getsignal(signal.SIGTERM)

        for stage in ('adapter', 'worker', 'updater'):
            with self.subTest(stage=stage):
                adapter = Mock(mode='physical', port='/dev/ttyUSB7', timeout=0.8)
                adapter.close.side_effect = lambda: store.db.execute('SELECT 1')
                store = Store(self.directory / 'cjd.sqlite3')
                with (patch.object(sys, 'argv', self.args),
                      patch.object(service, 'Store', return_value=store),
                      patch.object(service, 'PhysicalRTU', return_value=adapter) as physical,
                      patch.object(service, 'Worker', wraps=service.Worker) as worker,
                      patch.object(service.ProgramUpdater, 'for_service', return_value=None) as updater):
                    target = {'adapter': physical, 'worker': worker, 'updater': updater}[stage]
                    target.side_effect = RuntimeError(f'fallo de {stage}')
                    with self.assertRaisesRegex(RuntimeError, f'fallo de {stage}'):
                        service.main()
                self.assertEqual(physical.call_args.args[0].port, '/dev/ttyUSB7')
                if stage != 'adapter':
                    self.assertEqual(worker.call_args.kwargs['default_port'], '/dev/ttyUSB7')
                    adapter.close.assert_called_once()
                with self.assertRaises(sqlite3.ProgrammingError):
                    store.db.execute('SELECT 1')
                self.assertIs(signal.getsignal(signal.SIGTERM), original_handler)

    def test_port_bind_failure_releases_store(self):
        store = Store(self.directory / 'cjd.sqlite3')
        with (patch.object(sys, 'argv', self.args),
              patch.object(service, 'Store', return_value=store),
              patch.object(service, 'serve', side_effect=OSError('puerto ocupado')),
              redirect_stderr(StringIO()) as stderr):
            with self.assertRaises(SystemExit) as error:
                service.main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn('No se puede abrir el servidor local', stderr.getvalue())
        with self.assertRaises(sqlite3.ProgrammingError):
            store.db.execute('SELECT 1')

    def test_sigterm_stops_real_simulator_service_and_records_close(self):
        try:
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                proxy_port = probe.getsockname()[1]
        except PermissionError:
            self.skipTest('El entorno no permite abrir sockets locales')
        (self.directory / '.panel.json').write_text(json.dumps({'tailscale_proxy_port': proxy_port}))
        argv = [sys.executable, '-B', '-m', 'cjd_panel', *self.args[1:]]
        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    self.assertTrue(selector.select(5), 'El servicio no anunció el puerto HTTP')
                    announcement = process.stdout.readline().decode().strip()
                    self.assertIn(' · http://', announcement)
                    address = announcement.split(' · ')[-1]
                with urlopen(f'{address}/healthz', timeout=3) as response:
                    self.assertEqual(json.load(response)['status'], 'ok')
                with socket.create_connection(('127.0.0.1', proxy_port), timeout=3) as proxy:
                    prefix = b'\r\n\r\n\0\r\nQUIT\n!\x11\x00\x0c'
                    addresses = socket.inet_aton('100.64.0.1') + socket.inet_aton('127.0.0.1')
                    proxy.sendall(prefix + addresses + b'\x30\x39' + proxy_port.to_bytes(2, 'big')
                                  + b'GET /healthz HTTP/1.0\r\n\r\n')
                    with proxy.makefile('rb') as response:
                        self.assertIn(b'200 OK', response.readline())
                with redirect_stderr(StringIO()), redirect_stdout(StringIO()):
                    with patch.object(sys, 'argv', self.args), self.assertRaises(SystemExit) as error:
                        service.main()
                    self.assertEqual(error.exception.code, 1)
                process.send_signal(signal.SIGTERM)
                _, stderr = process.communicate(timeout=6)
                self.assertEqual(process.returncode, 0, stderr.decode())
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)

        with closing(sqlite3.connect(self.directory / 'cjd.sqlite3')) as db:
            events = db.execute("SELECT kind FROM events WHERE kind IN ('panel_opened', 'panel_closed') ORDER BY id")
            self.assertEqual(list(events), [('panel_opened',), ('panel_closed',)])
