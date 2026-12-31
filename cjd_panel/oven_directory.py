"""One authoritative oven directory with a cached copy in each member panel."""
from hashlib import sha256
import hmac
from http.client import HTTPException
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from threading import Lock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .config import PanelConfig


MAX_DIRECTORY_BYTES = 65536
REFRESH_SECONDS = 3
DIRECTORY_PATH = '/api/oven-directory'


class DirectoryConflict(ValueError):
    pass


class DirectoryUnavailable(OSError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_url(value):
    # Reuse the standalone selector's URL rules.
    PanelConfig(oven_name='Actual', peer_name='Destino', peer_url=value)
    url = urlsplit(value)
    port = url.port
    if port == (443 if url.scheme == 'https' else 80):
        port = None
    host = url.hostname
    if ':' in host:
        host = f'[{host}]'
    return f'{url.scheme}://{host}{f":{port}" if port is not None else ""}/'


def validate_entries(entries):
    if not isinstance(entries, list) or not 1 <= len(entries) <= 33:
        raise ValueError('La lista admite entre 1 y 33 hornos.')
    result, ids, names, urls = [], set(), set(), set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'id', 'name', 'url'}:
            raise ValueError('Cada horno necesita un identificador, nombre y URL.')
        key, name, url = entry['id'], entry['name'], entry['url']
        if not all(isinstance(value, str) for value in (key, name, url)):
            raise ValueError('El catálogo contiene un campo no válido.')
        name = name.strip()
        PanelConfig(oven_name=name)
        if not re.fullmatch(r'[0-9a-f]{32}', key) or not name or not url.strip():
            raise ValueError('Cada horno necesita un identificador, nombre y URL.')
        url = normalize_url(url.strip())
        if key in ids or name.casefold() in names or url in urls:
            raise ValueError('Usa un nombre y una URL distintos para cada horno.')
        ids.add(key)
        names.add(name.casefold())
        urls.add(url)
        result.append({'id': key, 'name': name, 'url': url})
    return result


def revision(entries):
    encoded = json.dumps(entries, sort_keys=True, ensure_ascii=False).encode()
    return sha256(encoded).hexdigest()


class OvenDirectory:
    @classmethod
    def load(cls, data_dir):
        path = data_dir / 'oven-directory-member.json'
        try:
            with path.open(encoding='utf-8') as file:
                settings = json.load(file)
        except FileNotFoundError:
            return None
        return cls(data_dir, **settings)

    def __init__(self, data_dir, *, id, token, coordinator='', local_url):
        if not isinstance(id, str) or not re.fullmatch(r'[0-9a-f]{32}', id):
            raise ValueError('Identificador de miembro del catálogo no válido.')
        if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{64}', token):
            raise ValueError('Falta una clave válida para el catálogo.')
        self.member_id = id
        self.local_url = normalize_url(local_url)
        self.token = token.encode()
        self.coordinator = normalize_url(coordinator) if coordinator else ''
        self.path = Path(data_dir) / 'oven-directory.json'
        self.lock = Lock()
        self.sync_lock = Lock()
        self.next_refresh = 0
        self.refresh_thread = None
        self.closing = False
        self.cache_dirty = False
        self.available = not self.coordinator
        with self.path.open(encoding='utf-8') as file:
            self.entries = validate_entries(json.load(file))

    def accepts(self, token):
        return bool(not self.coordinator and isinstance(token, str) and len(token) == 64
                    and hmac.compare_digest(token.encode(), self.token))

    def snapshot(self):
        with self.lock:
            return {'entries': self.entries, 'revision': revision(self.entries)}

    def _local_entry(self):
        # A panel added again at its original URL may have received a new ID.
        local = next((entry for entry in self.entries if entry['id'] == self.member_id), None)
        return local or next((entry for entry in self.entries if entry['url'] == self.local_url), None)

    def panel_view(self, fallback):
        if self.coordinator:
            with self.lock:
                now = time.monotonic()
                if (not self.closing and now >= self.next_refresh
                        and not (self.refresh_thread and self.refresh_thread.is_alive())):
                    self.next_refresh = now + REFRESH_SECONDS
                    self.refresh_thread = Thread(target=self.refresh, daemon=True, name='oven-directory')
                    self.refresh_thread.start()
        with self.lock:
            local = self._local_entry()
            return {'name': local['name'] if local else fallback.get('name') or 'Este horno',
                    'url': local['url'] if local else self.local_url,
                    'id': local['id'] if local else self.member_id, 'listed': local is not None,
                    'peers': [entry for entry in self.entries if entry is not local],
                    'shared': True, 'available': self.available,
                    'revision': revision(self.entries)}

    def close(self):
        with self.lock:
            self.closing = True
            thread = self.refresh_thread
        if thread is not None and thread.ident is not None:
            thread.join()

    def store(self, entries):
        # The caller holds self.lock. Swap the file before publishing the new in-memory snapshot.
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                         prefix='.oven-directory-', delete=False) as file:
            path = Path(file.name)
            try:
                json.dump(entries, file, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())
                os.replace(path, self.path)
            finally:
                path.unlink(missing_ok=True)
        self.entries = entries
        self.cache_dirty = False

    def commit(self, entries, expected):
        entries = validate_entries(entries)
        with self.lock:
            if expected != revision(self.entries):
                raise DirectoryConflict('La lista ha cambiado. Vuelve a abrir Gestión de hornos.')
            if entries != self.entries:
                self.store(entries)
            return {'entries': self.entries, 'revision': revision(self.entries)}

    def remote(self, data=None):
        request = Request(self.coordinator.rstrip('/') + DIRECTORY_PATH,
                          data=json.dumps(data).encode() if data is not None else None,
                          headers={'X-CJD-Directory-Key': self.token.decode(), 'Content-Type': 'application/json'},
                          method='GET' if data is None else 'PUT')
        try:
            opener = build_opener(ProxyHandler({}), NoRedirect())
            with opener.open(request, timeout=3) as response:
                raw = response.read(MAX_DIRECTORY_BYTES + 1)
            if len(raw) > MAX_DIRECTORY_BYTES:
                raise ValueError('Catálogo demasiado grande.')
            result = json.loads(raw)
            entries = validate_entries(result['entries'])
            if revision(entries) != result['revision']:
                raise ValueError('Revisión de catálogo no válida.')
            return entries
        except HTTPError as error:
            if error.code == 409:
                raise DirectoryConflict('La lista ha cambiado. Vuelve a abrir Gestión de hornos.') from None
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            pass
        raise DirectoryUnavailable('No se puede guardar la lista de hornos. Comprueba la conexión e inténtalo de nuevo.')

    def refresh(self):
        if not self.sync_lock.acquire(blocking=False):
            return
        try:
            entries = self.remote()
            with self.lock:
                self._cache_confirmed(entries)
                self.available = True
        except (OSError, DirectoryConflict):
            with self.lock:
                self.available = False
        finally:
            self.sync_lock.release()

    def _cache_confirmed(self, entries):
        if not self.cache_dirty and entries == self.entries:
            return
        try:
            self.store(entries)
        except OSError:
            # The coordinator already confirmed these entries. Retry the local cache on refresh.
            logging.getLogger(__name__).exception('No se pudo guardar la copia local del catálogo.')
            self.entries = entries
            self.cache_dirty = True

    def save_panel_view(self, data, fallback):
        if not isinstance(data, dict) or set(data) != {'name', 'url', 'peers', 'revision'} or not isinstance(data['peers'], list):
            raise ValueError('Vuelve a abrir Gestión de hornos para cargar la lista.')
        # Keep the existing order when saving from a different panel.
        with self.lock:
            local = self._local_entry()
            positions = {entry['id']: index for index, entry in enumerate(self.entries)}
        # Editing another oven from a removed panel must not silently add it back.
        entries = list(data['peers'])
        if local:
            # Reclaim the configured ID so subsequent address changes survive a restart.
            positions[self.member_id] = positions[local['id']]
            entries.append({'id': self.member_id, 'name': data['name'], 'url': data['url']})
        entries = validate_entries(entries)
        entries.sort(key=lambda entry: positions.get(entry['id'], len(positions)))
        if not self.coordinator:
            self.commit(entries, data['revision'])
        else:
            with self.sync_lock:
                try:
                    latest = self.remote({'entries': entries, 'revision': data['revision']})
                except DirectoryUnavailable:
                    with self.lock:
                        self.available = False
                    raise
                except DirectoryConflict:
                    with self.lock:
                        self.next_refresh = 0
                    raise
                with self.lock:
                    self._cache_confirmed(latest)
                    self.available = True
        return self.panel_view(fallback)
