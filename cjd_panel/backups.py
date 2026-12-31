"""Panel-local SQLite snapshots. Rotation is opt-in and separate for each source."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from threading import Event, Lock, Thread
import time

POLICY = 'backup-policy.json'
DEFAULT = {'days': 0, 'keep': 0, 'updates': 0}
LIMITS = (0, 3, 7, 14, 30)
STAMP = '%Y%m%dT%H%M%S%fZ'
PATTERNS = {
    'periodic': re.compile(r'cjd\.auto-([0-9]{8}T[0-9]{12}Z)\.sqlite3'),
    'updates': re.compile(r'cjd\.pre-update-([0-9]{8}T[0-9]{12}Z)\.bak'),
    'other': re.compile(r'cjd\.(?:pre-restore-[a-f0-9]{32}\.sqlite3|sqlite3\.pre-schema-[0-9]+\.bak'
                        r'|pre-install-[0-9]{8}T[0-9]{12}Z\.bak|pre-service-[0-9]{8}T[0-9]{6}Z\.bak)'),
}


def validate(policy):
    if (not isinstance(policy, dict) or policy.keys() != DEFAULT.keys()
            or any(type(value) is not int for value in policy.values())
            or policy['days'] not in (0, 1, 7)
            or policy['keep'] not in LIMITS or policy['updates'] not in LIMITS):
        raise ValueError('Frecuencia o número de copias no válido.')
    return policy


def read_policy(directory):
    try:
        return validate(json.loads((directory / POLICY).read_text(encoding='utf-8')))
    except FileNotFoundError:
        return DEFAULT.copy()


def copies(directory, kind):
    result = []
    for path in directory.iterdir():
        match = PATTERNS[kind].fullmatch(path.name)
        if not match or path.is_symlink() or not path.is_file():
            continue
        if kind != 'other':
            try:
                datetime.strptime(match[1], STAMP)
            except ValueError:
                continue
        result.append(path)
    return sorted(result, reverse=True)


def read_db(path):
    return sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True, timeout=3)


def verify(path):
    # Snapshots are closed here. Avoid creating WAL sidecars next to them.
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        if (not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='firings'").fetchone()
                or db.execute('PRAGMA quick_check').fetchone() != ('ok',)):
            raise ValueError('La copia de seguridad no pasó la comprobación de integridad.')


def rotate(directory, kind, newest, limit):
    if not limit or kind not in ('periodic', 'updates'):
        return
    files = copies(directory, kind)
    if len(files) <= limit or files[0] != newest:
        return
    for old in files[limit:]:
        if not old.is_symlink():
            old.unlink(missing_ok=True)


def prune_update_backups(directory, newest):
    """Called only after the new service has reported its expected version."""
    limit = read_policy(directory)['updates']
    if limit and not newest.is_symlink():
        verify(newest)
        if read_policy(directory)['updates'] == limit:
            rotate(directory, 'updates', newest, limit)


def size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


class BackupManager:
    def __init__(self, store, worker, updater):
        self.store, self.worker, self.updater = store, worker, updater
        self.directory = store.path.parent
        self.lock = Lock()
        self.stopping = Event()
        self.thread = Thread(target=self._run, name='sqlite-backups', daemon=True)

    def save(self, policy):
        validate(policy)
        with self.lock:
            with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as file:
                try:
                    file.write(json.dumps(policy).encode())
                    file.flush()
                    os.fsync(file.fileno())
                    os.replace(file.name, self.directory / POLICY)
                finally:
                    Path(file.name).unlink(missing_ok=True)
        return policy

    def stats(self):
        disk = shutil.disk_usage(self.directory)
        path = self.store.path
        with closing(read_db(path)) as db:
            count, photo_bytes = db.execute(
                'SELECT count(*), coalesce(sum(length(photo)), 0) FROM firing_photos').fetchone()
        result = dict(total=disk.total, free=disk.free, database=size(path) + size(Path(str(path)+'-wal')),
                      photos=count, photo_bytes=photo_bytes, policy=read_policy(self.directory), latest=None)
        for kind in PATTERNS:
            files = copies(self.directory, kind)
            result[kind] = {'count': len(files), 'bytes': sum(map(size, files))}
            if kind == 'periodic' and files:
                result['latest'] = self._date(files[0]).isoformat()
        return result

    @staticmethod
    def _date(path):
        stamp = PATTERNS['periodic'].fullmatch(path.name)[1]
        return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc)

    def latest(self):
        with self.lock:
            files = copies(self.directory, 'periodic')
            if not files:
                raise KeyError('No hay copias periódicas.')
            return files[0].open('rb')

    def list_files(self):
        with self.lock:
            result = []
            for kind in PATTERNS:
                for path in copies(self.directory, kind):
                    try:
                        info = path.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    result.append({"name": path.name, "group": kind, "bytes": info.st_size,
                                   "modified": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()})
            return sorted(result, key=lambda file: file["modified"], reverse=True)

    def remove(self, names):
        if (not isinstance(names, list) or not 1 <= len(names) <= 500
                or not all(isinstance(name, str) for name in names) or len(set(names)) != len(names)):
            raise ValueError('Selecciona entre 1 y 500 copias distintas.')
        removed, missing = [], []
        with self.lock:
            choices = {path.name: path for kind in PATTERNS for path in copies(self.directory, kind)}
            if any(name not in choices for name in names):
                raise ValueError('La lista de copias ha cambiado. Vuelve a cargarla y revisa la selección.')
            for name in names:
                path = choices[name]
                try:
                    if path.is_symlink():
                        missing.append(name)
                    else:
                        path.unlink()
                        removed.append(name)
                except OSError:
                    missing.append(name)
        return {"removed": removed, "failed": missing}

    def _idle(self):
        state = self.worker.snapshot(compact=True)
        return (not self.stopping.is_set() and not (self.updater and self.updater.running)
                and not (state.get('update_pending') or state.get('active_firing')
                         or state.get('finish_pending') or state.get('scheduled_start'))
                and state.get('state') not in (1, 2) and self.store.update_clear())

    def _periodic_due(self, now, days):
        # A copy made while the clock was ahead must not suspend future backups.
        latest = next((stamp for path in copies(self.directory, 'periodic')
                       if (stamp := self._date(path)) <= now), None)
        return latest is None or now - latest >= timedelta(days=days)

    def run_due(self, now):
        policy = read_policy(self.directory)
        if not policy['days'] or not self._periodic_due(now, policy['days']):
            return
        if not self._idle():
            return
        path = self.store.path
        if shutil.disk_usage(self.directory).free < size(path) + size(Path(str(path)+'-wal')) + 128*1024**2:
            raise OSError('Espacio insuficiente para guardar otra copia.')
        final = self.directory / ('cjd.auto-' + now.strftime(STAMP) + '.sqlite3')
        deadline = time.monotonic() + 120

        def progress(status, remaining, total):
            if self.stopping.is_set() or time.monotonic() >= deadline:
                raise TimeoutError('Copia interrumpida.')

        # A separate SQLite connection keeps the worker lock free during copying.
        with tempfile.TemporaryDirectory(dir=self.directory, prefix='.copy-') as tmp:
            target = Path(tmp) / 'snapshot'
            target.touch(mode=0o600)
            with closing(read_db(path)) as source, closing(sqlite3.connect(target)) as dest:
                source.backup(dest, pages=256, progress=progress)
            verify(target)
            if not self._idle():
                return
            with self.lock:
                if (policy != read_policy(self.directory) or final.exists()
                        or not self._periodic_due(now, policy['days'])):
                    return
                target.rename(final)
                rotate(self.directory, 'periodic', final, policy['keep'])
        self.store.event('backup_created', 'system', 'Copia periódica verificada y guardada en el servidor.')

    def _run(self):
        delay = 60
        while not self.stopping.wait(delay):
            try:
                self.run_due(datetime.now(timezone.utc))
                delay = 60
            except (OSError, sqlite3.Error, ValueError) as error:
                if self.stopping.is_set():
                    return
                logging.exception('Error de copia periódica')
                delay = 3600
                try:
                    self.store.event('backup_failed', 'system',
                                     f'Error de copia periódica. Se reintentará en una hora. {error}')
                except sqlite3.Error:
                    logging.exception('No se pudo registrar el fallo de la copia')

    def close(self):
        self.stopping.set()
        if self.thread.is_alive():
            self.thread.join()
