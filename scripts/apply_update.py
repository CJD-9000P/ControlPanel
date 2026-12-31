"""Apply staged sources from a transient systemd user service."""
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

SERVICE = 'cjd-panel.service'


def systemctl(*args):
    return subprocess.check_output(
        ['systemctl', '--user', '--no-ask-password', *args], text=True, timeout=75
    ).strip()


def wait_for_version(port, version, host="127.0.0.1"):
    health_host = "127.0.0.1" if host == "0.0.0.0" else host
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            with opener.open(f'http://{health_host}:{port}/healthz', timeout=2) as response:
                state = json.load(response)
            if state == {'status': 'ok', 'version': version}:
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise RuntimeError('El servicio actualizado no respondió con la versión esperada.')


def backup_before_update(data):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    destination = data / ('cjd.pre-update-' + stamp + '.bak')
    uri = (data / 'cjd.sqlite3').absolute().as_uri() + '?mode=ro'
    with tempfile.TemporaryDirectory(dir=data, prefix='.pre-update-') as temporary:
        staged = Path(temporary) / 'snapshot'
        staged.touch(mode=0o600)
        with closing(sqlite3.connect(uri, uri=True)) as active, closing(sqlite3.connect(staged)) as backup:
            active.backup(backup)
        os.link(staged, destination)  # Publish only a finished file, without replacing an earlier copy.
    return destination


def apply(root, data, port, version, workspace, *, host="127.0.0.1", service=SERVICE):
    prepared = workspace / 'prepared'
    previous = workspace / 'previous'
    previous.mkdir()
    if Path(systemctl('show', service, '--property=WorkingDirectory', '--value')).resolve() != root:
        raise RuntimeError('La carpeta del servicio ha cambiado.')
    systemctl('stop', service)
    backups, installed = [], []
    try:
        with (data / 'service.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            database = backup_before_update(data)
            for incoming in sorted(prepared.iterdir()):
                target = root / incoming.name
                if target.exists() or target.is_symlink():
                    target.rename(previous / target.name)
                    backups.append(target)
                incoming.rename(target)
                installed.append(target)
        systemctl('start', service)
        wait_for_version(port, version, host)
        return database
    except Exception:
        systemctl('stop', service)
        with (data / 'service.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for target in installed:
                target.rename(prepared / target.name)
            for target in backups:
                (previous / target.name).rename(target)
        try:
            systemctl('reset-failed', service)
        except subprocess.CalledProcessError:
            # A stopped unit may already have been unloaded.
            pass
        systemctl('start', service)
        raise


def main():
    root, data = map(Path, sys.argv[1:3])
    port, version = int(sys.argv[3]), sys.argv[4]
    host = sys.argv[5] if len(sys.argv) > 5 else "127.0.0.1"
    service = sys.argv[6] if len(sys.argv) > 6 else SERVICE
    workspace = Path(__file__).resolve().parent
    try:
        database = apply(root, data, port, version, workspace, host=host, service=service)
    except Exception:
        error = f'No se pudo actualizar el programa. Consulta el registro {service.removesuffix(".service")}-update.service.'
        (data / '.update-error.tmp').write_text(json.dumps(error))
        os.replace(data / '.update-error.tmp', data / 'update-error.json')
        raise
    else:
        # The runner is outside the installation. Use the module just installed,
        # and never roll back a healthy service because housekeeping failed.
        try:
            sys.path.insert(0, str(root))
            from cjd_panel.backups import prune_update_backups
            prune_update_backups(data, database)
        except Exception as error:
            print(f'No se pudo limitar el número de copias de actualización. {error}', file=sys.stderr)
        shutil.rmtree(workspace)


if __name__ == '__main__':
    main()
