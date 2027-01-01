"""Update an installed user service from the project's published branches."""
import ast
from http.client import HTTPException, IncompleteRead
import json
import sqlite3
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from urllib.error import URLError
import urllib.request

from . import __version__

LAUNCHER = 'https://raw.githubusercontent.com/CJD-9000P/ControlPanel/main/bin/instalar-cjd.sh'
ARCHIVE = 'https://codeload.github.com/CJD-9000P/ControlPanel/tar.gz/refs/heads/version/'
SERVICE = 'cjd-panel.service'
VERSION = r'[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}'
ARCHIVE_LIMIT = 64 * 1024 * 1024


def systemctl(*args, timeout=15):
    return subprocess.check_output(
        ['systemctl', '--user', '--no-ask-password', *args], text=True, timeout=timeout
    ).strip()


def version_key(version):
    return tuple(map(int, version.split('.')))


def published_version(*, fresh=False):
    address = f'{LAUNCHER}?check={time.time_ns()}' if fresh else LAUNCHER
    with urllib.request.urlopen(address, timeout=8) as response:
        launcher = response.read(16_385).decode('utf-8')
    match = re.search(r'^CJD_VERSION=\x27(' + VERSION + r')\x27$', launcher, re.MULTILINE)
    if not match or len(launcher) > 16_384:
        raise ValueError('El lanzador publicado no contiene una versión válida.')
    version = match.group(1)
    return version if version_key(version) > version_key(__version__) else None


def download_archive(version, archive):
    deadline = time.monotonic() + 120
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('La descarga de la actualización ha tardado demasiado.')
        try:
            with urllib.request.urlopen(ARCHIVE + version, timeout=min(remaining, 15)) as response:
                length = response.headers.get('Content-Length', '')
                with archive.open('wb') as output:
                    # Check the total deadline between socket reads, including slow responses.
                    read = response.read1
                    for block in iter(lambda: read(128 * 1024), b''):
                        if time.monotonic() >= deadline:
                            raise TimeoutError('La descarga de la actualización ha tardado demasiado.')
                        if output.tell() + len(block) > ARCHIVE_LIMIT:
                            raise ValueError('El paquete publicado supera el tamaño permitido.')
                        output.write(block)
                    if length.isdecimal() and output.tell() < int(length):
                        raise IncompleteRead(b'', int(length) - output.tell())
            return
        except (IncompleteRead, ConnectionError, TimeoutError, URLError) as exc:
            if isinstance(exc, URLError) and not isinstance(exc.reason, (ConnectionError, TimeoutError)):
                raise
            if time.monotonic() >= deadline:
                raise TimeoutError('La descarga de la actualización ha tardado demasiado.') from exc
            if attempt == 2:
                raise RuntimeError(
                    'La descarga de la actualización se interrumpió. Vuelve a intentarlo.'
                ) from exc


def unpack_release(version, directory):
    if not re.fullmatch(VERSION, version):
        raise ValueError('Versión de actualización no válida.')
    archive = directory / 'release.tar.gz'
    source = directory / 'source'
    source.mkdir()
    download_archive(version, archive)
    total = 0
    with tarfile.open(archive, 'r:gz') as package:
        for member in package:
            parts = Path(member.name).parts
            if not parts or member.name.startswith('/') or '..' in parts:
                raise ValueError('Ruta no válida en el paquete publicado.')
            if member.isdir():
                continue
            total += member.size
            if not member.isfile() or len(parts) < 2 or total > ARCHIVE_LIMIT:
                raise ValueError('Contenido no válido en el paquete publicado.')
            target = source.joinpath(*parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.extractfile(member) as incoming, target.open('xb') as outgoing:
                shutil.copyfileobj(incoming, outgoing)
            target.chmod(0o755 if member.mode & 0o111 else 0o644)
    module = ast.parse((source / 'cjd_panel/__init__.py').read_bytes())
    versions = [ast.literal_eval(node.value) for node in module.body
                if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == '__version__' for target in node.targets)]
    if versions != [version]:
        raise ValueError('La versión descargada no coincide con la publicada.')
    return source


class ProgramUpdater:
    def __init__(self, root, data_dir, port, worker, *, host="127.0.0.1", service=SERVICE):
        self.root = root
        self.data_dir = data_dir
        self.port = port
        self.host = host
        self.service = service
        self.worker = worker
        self.lock = threading.Lock()
        self.next_check = 0
        self.check_lock = threading.Lock()
        self.last_manual_check = None
        self.announced_version = None
        self.version = None
        self.running = False
        self.error = None
        self.stopping = threading.Event()
        self.check_thread = None
        self.prepare_thread = None

    @classmethod
    def for_service(cls, root, data_dir, port, worker, *, host="127.0.0.1", service=SERVICE):
        if not os.environ.get('INVOCATION_ID') or not shutil.which('systemd-run'):
            return None
        try:
            if systemctl('show', service, '--property=MainPID', '--value', timeout=3) == str(os.getpid()):
                return cls(root, data_dir, port, worker, host=host, service=service)
        except (OSError, subprocess.SubprocessError):
            pass
        return None

    def _check(self, *, fresh=False):
        with self.check_lock:
            if self.last_manual_check is not None and time.monotonic() - self.last_manual_check < 3:
                with self.lock:
                    return self.version
            try:
                version = published_version(fresh=fresh)
            except (OSError, ValueError, HTTPException):
                if fresh:
                    raise
                version = None
            if version and version != self.announced_version:
                try:
                    self.worker.store.record_available_update(version)
                except sqlite3.Error:
                    pass  # El registro no debe impedir consultar la versión.
                else:
                    self.announced_version = version
            if fresh:
                self.last_manual_check = time.monotonic()
            with self.lock:
                self.version = version
                self.next_check = time.monotonic() + 300
                return version

    def _offline_offer(self, state):
        if self.version and not self.running and state.get('communication_status') == 'offline':
            return self.worker.offline_update_offer()
        return None

    def check_now(self):
        version = self._check(fresh=True)
        state = self.worker.snapshot(compact=True)
        with self.lock:
            result = {'version': version, 'update_idle': state['update_idle'] and not self.running}
            if offer := self._offline_offer(state):
                key = 'unconnected_update' if offer.get('kind') == 'unconnected' else 'offline_update'
                result[key] = offer
            return result

    def snapshot(self, state):
        with self.lock:
            if (not self.stopping.is_set() and time.monotonic() >= self.next_check
                    and not (self.check_thread and self.check_thread.is_alive())):
                self.next_check = time.monotonic() + 300
                self.check_thread = threading.Thread(target=self._check, name='update-check', daemon=True)
                self.check_thread.start()
            offline = self._offline_offer(state)
            available = self.version if (state['update_idle'] or offline) and not self.running else None
            try:
                error = json.loads((self.data_dir / 'update-error.json').read_text())
            except (OSError, ValueError):
                error = self.error
            initial = offline if offline and offline.get('kind') == 'unconnected' else None
            result = {'version': available, 'available_version': self.version,
                      'running': self.running or state['update_pending'], 'error': error,
                      'offline_update': None if initial else offline}
            if initial:
                result['unconnected_update'] = initial
            return result

    def start(self, version, *, offline_id=None):
        with self.lock:
            if self.stopping.is_set() or self.running or not self.version or version != self.version:
                raise ValueError('No hay una actualización disponible para iniciar.')
            self.worker.check_update(offline_id)
            (self.data_dir / 'update-error.json').unlink(missing_ok=True)
            self.running, self.error = True, None
            self.prepare_thread = threading.Thread(target=self._prepare, args=(version, offline_id),
                                                   name='update-prepare', daemon=True)
            try:
                self.prepare_thread.start()
            except RuntimeError:
                self.running = False
                raise

    def close(self):
        with self.lock:
            self.stopping.set()
            threads = (self.check_thread, self.prepare_thread)
        for thread in threads:
            if thread is not None and thread.ident is not None:
                thread.join()

    def _prepare(self, version, offline_id=None):
        directory = None
        try:
            directory = Path(tempfile.mkdtemp(prefix='.cjd-update-', dir=self.root))
            self.worker.store.event('update_download', 'system', f'Iniciada la descarga de la versión {version}.')
            source = unpack_release(version, directory)
            # Keep the existing environment. Dependency changes use the assisted installer.
            dependency_files = {'installer-wheels.json'}
            dependency_files.update(p.name for p in self.root.glob('requirements*.txt'))
            dependency_files.update(p.name for p in source.glob('requirements*.txt'))
            if any(not (source / name).is_file() or not (self.root / name).is_file()
                   or (source / name).read_bytes() != (self.root / name).read_bytes()
                   for name in dependency_files):
                raise ValueError('Esta versión requiere actualizar las dependencias con el instalador de terminal.')
            from scripts.install import copy_sources
            prepared = directory / 'prepared'
            copy_sources(source, prepared)
            runner = directory / 'apply_update.py'
            shutil.copy2(self.root / 'scripts/apply_update.py', runner)

            def launch():
                if self.stopping.is_set():
                    raise ValueError('El panel se está cerrando.')
                subprocess.run(
                    ['systemd-run', '--user', '--quiet', '--no-block', '--collect',
                     f'--unit={self.service.removesuffix(".service")}-update', '--property=UMask=0077',
                     sys.executable, str(runner),
                     str(self.root), str(self.data_dir), str(self.port), version, self.host, self.service],
                    check=True, timeout=8,
                )

            if self.stopping.is_set():
                return
            self.worker.submit('prepare_update', {'launch': launch, 'offline_id': offline_id}).result()
            directory = None  # The transient service owns the staged files.
        except (OSError, ValueError, RuntimeError, SyntaxError, EOFError, HTTPException, sqlite3.Error,
                tarfile.TarError, subprocess.SubprocessError) as exc:
            with self.lock:
                self.error = str(exc)
        finally:
            if directory:
                shutil.rmtree(directory, ignore_errors=True)
            with self.lock:
                self.running = False
