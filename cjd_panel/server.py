"""Servidor local WSGI y API JSON; MQTT opcional, recursos web locales."""
from concurrent.futures import TimeoutError
import csv
from datetime import datetime, timezone
import gzip
import hmac
import io
from ipaddress import ip_address, ip_network
from http.client import HTTPException
from functools import lru_cache, partial
from hashlib import sha256
from itertools import chain, groupby
import json
import logging
import mimetypes
import os
import re
import subprocess
from threading import Lock
from pathlib import Path
import tempfile
from unicodedata import normalize
from urllib.parse import parse_qs, quote, urlsplit
import uuid
from wsgiref.simple_server import make_server, WSGIRequestHandler, WSGIServer
from wsgiref.util import FileWrapper
from socketserver import ThreadingMixIn
from . import __version__
from .auth import PROTECTED_ACTIONS, ActionAccess, PasswordVerifier, supplied_password
from .backups import BackupManager
from .config import PanelConfig
from .controller_settings import configuration_csv
from .oven_directory import (DIRECTORY_PATH, MAX_DIRECTORY_BYTES, DirectoryConflict, DirectoryUnavailable,
                            OvenDirectory, normalize_url)
from .model import integer, utcnow
from .modbus import CommunicationError
from .store import MAX_PHOTO_BYTES, ProfileNameConflict, validate_capture

STATIC = Path(__file__).parent / "static"
MAX_BODY = 32 * 1024 * 1024
MAX_BACKUP_BODY = 512 * 1024 * 1024
CSV_FIELDS = ["timestamp", "pv", "sv", "state", "step", "minutes", "memory"]
CSV_FIRING_METADATA = ["cjd_program", "cjd_segment_times", "cjd_configuration"]
CSV_PROFILE_FIELDS = ["name", "notes", "segment", "temperature", "minutes"]
LEGACY_FIRING_FIELDS = {"fecha", "hora", "PV", "SV", "segmento", "estado", "tiempo_CJD"}


def csv_bytes(fields, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def profile_csv_filename(name):
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]+', '-', name).strip(' .-')
    if stem.lower().endswith('.csv'):
        stem = stem[:-4].rstrip(' .')
    stem = stem.encode('utf-8')[:240].decode('utf-8', errors='ignore').rstrip(' .')
    if re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]', stem.split('.')[0], re.IGNORECASE):
        stem = '_' + stem
    return (stem or 'curva') + '.csv'


def parse_profile_csv(data):
    reader = csv.DictReader(io.StringIO(data), strict=True)
    if not reader.fieldnames or not {"name", "segment", "temperature", "minutes"}.issubset(reader.fieldnames):
        raise ValueError("CSV de curva no compatible: faltan columnas obligatorias.")
    library = 'curve' in reader.fieldnames
    seen = set()
    for key, group in groupby(reader, lambda row: row['curve'] if library else ''):
        if library and (not key or key in seen):
            raise ValueError("Los puntos de cada curva deben estar juntos e identificados.")
        seen.add(key)
        first = next(group)
        favorite = first.get('favorite', '0') if library else None
        if library and favorite not in ('0', '1'):
            raise ValueError("La marca de favorita debe ser 0 o 1.")
        segments = []
        for i, row in enumerate(chain((first,), group), 1):
            if i > 20 or int(row['segment'] or '') != i:
                raise ValueError("Los puntos de cada curva deben ir ordenados de 1 a 20.")
            segments.append({"temperature": int(row["temperature"] or ""), "minutes": int(row["minutes"] or "")})
        yield dict(name=first['name'], notes=first.get('notes', ''), segments=segments, favorite=None if favorite is None else favorite == '1')


def valid_firing_jpeg(data):
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        return False
    offset = 2
    while offset + 4 < len(data) and data[offset] == 255:
        marker = data[offset + 1]
        size = int.from_bytes(data[offset + 2:offset + 4], 'big')
        if size < 2 or offset + 2 + size > len(data):
            return False
        if marker in (0xC0, 0xC1, 0xC2):
            if size < 8:
                return False
            sides = (int.from_bytes(data[i:i + 2], 'big') for i in (offset + 5, offset + 7))
            return all(1 <= side <= 1600 for side in sides)
        if marker == 0xDA:
            return False
        offset += size + 2
    return False


def accepts_gzip(header):
    for encoding in header.lower().split(","):
        name, _, parameters = encoding.partition(";")
        if name.strip() == "gzip":
            quality = parameters.partition("=")[2].strip()
            try:
                return 0 < float(quality) <= 1 if parameters else True
            except ValueError:
                return False
    return False


def compress_response(headers, body, accept_encoding):
    headers.append(("Vary", "Accept-Encoding"))
    if len(body) >= 4096 and accepts_gzip(accept_encoding):
        body = gzip.compress(body, compresslevel=3, mtime=0)
        headers.append(("Content-Encoding", "gzip"))
    return headers, body


@lru_cache(maxsize=10)
def static_response(filename, compact, compressed):
    content_type = mimetypes.guess_type(filename)[0]
    body = (STATIC / filename).read_bytes()
    if filename.endswith((".html", ".js", ".css")):
        content_type += "; charset=utf-8"
    if compact:
        body = body.replace(b"<body>", b'<body class="compact-panel">', 1)
    headers = [("Content-Type", content_type), ("Cache-Control", "private, no-cache")]
    if filename.endswith((".html", ".js", ".css")):
        headers, body = compress_response(headers, body, "gzip" if compressed else "")
    etag = '"' + sha256(body).hexdigest() + '"'
    headers.append(("ETag", etag))
    return headers, etag, body


PRIVATE_UPDATE_NETWORKS = tuple(map(ip_network, (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', 'fc00::/7',
)))


def private_update_address(value):
    try:
        address = ip_address(value or '')
    except ValueError:
        return False
    address = getattr(address, 'ipv4_mapped', None) or address
    return address.is_loopback or any(address in network for network in PRIVATE_UPDATE_NETWORKS)


TAILSCALE_NETWORKS = tuple(map(ip_network, ('100.64.0.0/10', 'fd7a:115c:a1e0::/48')))


def tailscale_address(value):
    try:
        address = ip_address(value or '')
    except ValueError:
        return None
    address = getattr(address, 'ipv4_mapped', None) or address
    return str(address) if any(address in network for network in TAILSCALE_NETWORKS) else None


def tailscale_peer_name(address):
    try:
        result = subprocess.check_output(
            ['tailscale', 'whois', '--json', address], timeout=2, stderr=subprocess.DEVNULL
        )
        name = json.loads(result)['Node']['Name'].split('.')[0]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        return None
    return name if re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9-]{0,62}', name) else None


class Application:
    def __init__(self, worker, store, token=None, host="127.0.0.1", mqtt_bridge=None, password_record=None, updater=None,
                 *, oven_name="", peer_name="", peer_url="", local_oven_switch=False):
        self.worker, self.store, self.token, self.host = worker, store, token, host
        self.mqtt_bridge = mqtt_bridge
        self.updater = updater
        self.backups = BackupManager(store, worker, updater) if store is not None else None
        self.local_oven_switch = local_oven_switch
        self.oven = self.validate_oven_settings(
            {"name": oven_name, "peer_name": peer_name, "peer_url": peer_url})
        self.oven_settings_file = store.path.parent / "oven-settings.json" if store is not None else None
        self.oven_settings_lock = Lock()
        self.oven_directory = None
        self.oven_directory_failed = False
        if store is not None:
            try:
                self.oven_directory = OvenDirectory.load(store.path.parent)
            except (OSError, ValueError, TypeError):
                self.oven_directory_failed = True
                logging.getLogger(__name__).exception('No se pudo cargar el catálogo de hornos compartido.')
        if self.oven_settings_file is not None:
            try:
                with self.oven_settings_file.open(encoding="utf-8") as file:
                    self.oven = self.validate_oven_settings(json.load(file))
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                logging.getLogger(__name__).warning("No se pudieron leer los ajustes web de hornos.")
        self.access_sessions = {'android': {}, 'browser': {}}
        self.access_sessions_lock = Lock()
        self.password_verifier = PasswordVerifier(password_record) if password_record else None
        self.actions = ActionAccess(store.path.parent/'.action-auth.json' if store else None,
                                    self.password_verifier, token)
        if self.worker is not None:
            self.worker.action_permit = object()

    @staticmethod
    def validate_oven_settings(data):
        if not isinstance(data, dict) or not isinstance(data.get("name"), str):
            raise ValueError("Indica el nombre de este horno.")
        name = data["name"].strip()
        PanelConfig(oven_name=name)
        if set(data) == {"name", "peer_name", "peer_url"}:
            candidates = ([{"name": data["peer_name"], "url": data["peer_url"]}]
                          if data["peer_name"] != "" or data["peer_url"] != "" else [])
        elif set(data) == {"name", "peers"} and isinstance(data["peers"], list):
            candidates = data["peers"]
        else:
            raise ValueError("La lista de hornos no es válida.")
        if len(candidates) > 32:
            raise ValueError("Puedes añadir hasta 32 hornos adicionales.")
        peers, addresses, names = [], set(), {name.casefold()}
        for entry in candidates:
            if not isinstance(entry, dict) or set(entry) != {"name", "url"} or any(
                    not isinstance(value, str) for value in entry.values()):
                raise ValueError("Cada horno necesita un nombre y una URL.")
            label, url = entry["name"].strip(), entry["url"].strip()
            if not label or not url:
                raise ValueError("Cada horno necesita un nombre y una URL.")
            PanelConfig(oven_name=name, peer_name=label, peer_url=url)
            parsed = urlsplit(url)
            address = parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
            if address in addresses or label.casefold() in names:
                raise ValueError("Usa una URL y un nombre distintos para cada horno.")
            addresses.add(address)
            names.add(label.casefold())
            peers.append({"name": label, "url": url})
        return {"name": name, "peers": peers}

    def handle_oven_directory(self, env):
        directory = self.oven_directory
        if directory is None or directory.coordinator:
            return self.error(404, 'Este panel no aloja el catálogo.')
        if not directory.accepts(env.get('HTTP_X_CJD_DIRECTORY_KEY')):
            return self.error(403, 'Acceso al catálogo denegado.')
        if env['REQUEST_METHOD'] == 'GET':
            return self.json(directory.snapshot())
        if env['REQUEST_METHOD'] != 'PUT':
            return self.error(405, 'Método no permitido.')
        length = int(env.get('CONTENT_LENGTH') or 0)
        if not 0 < length <= MAX_DIRECTORY_BYTES:
            return self.error(413, 'Tamaño de catálogo no válido.')
        data = json.loads(env['wsgi.input'].read(length))
        if not isinstance(data, dict) or set(data) != {'entries', 'revision'}:
            raise ValueError('Datos de catálogo no válidos.')
        try:
            return self.json(directory.commit(data['entries'], data['revision']))
        except DirectoryConflict as error:
            return self.error(409, str(error))

    def save_oven_settings(self, data):
        if self.oven_directory_failed:
            return self.error(503, 'No se pudo cargar el catálogo de hornos compartido.')
        if self.oven_directory is not None:
            try:
                return self.json(self.oven_directory.save_panel_view(data, self.oven))
            except DirectoryConflict as error:
                return self.error(409, str(error))
            except DirectoryUnavailable as error:
                return self.error(503, str(error))
        oven = self.validate_oven_settings(data)
        if self.oven_settings_file is None:
            return self.error(503, "El almacenamiento de los ajustes no está disponible.")
        with self.oven_settings_lock:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".oven-settings-",
                                             dir=self.oven_settings_file.parent, delete=False) as file:
                temporary = Path(file.name)
                try:
                    json.dump(oven, file, ensure_ascii=False)
                    file.flush()
                    os.fsync(file.fileno())
                    os.replace(temporary, self.oven_settings_file)
                finally:
                    temporary.unlink(missing_ok=True)
            self.oven = oven
        return self.json(oven)

    def record_access(self, client, data, remote):
        session = data.get('session') if isinstance(data, dict) else None
        if not isinstance(session, str) or not re.fullmatch(r'[0-9a-f]{32}', session):
            raise ValueError('Sesión de acceso no válida.')
        alias = data.get('alias', '') if client == 'android' else ''
        if not isinstance(alias, str) or len(alias) > 64 or (alias and not alias.isprintable()):
            raise ValueError('Alias de acceso no válido.')
        alias = alias.strip()
        address = tailscale_address(remote)
        if client == 'browser' and not address:
            return self.json({'registered': False})
        sessions = self.access_sessions[client]
        with self.access_sessions_lock:
            if session not in sessions:
                name = tailscale_peer_name(address) if address else None
                device = f'{name} ({address})' if name else address
                label = 'Acceso desde la app Android' if client == 'android' else 'Acceso desde navegador'
                message = ' · '.join(part for part in (label, alias, device) if part) + '.'
                self.store.event(f'{client}_access', 'system', message)
                sessions[session] = None
                if len(sessions) > 512:
                    del sessions[next(iter(sessions))]
        return self.json({'registered': True})

    def peer_origins(self):
        if self.oven_directory:
            oven = self.oven_directory.panel_view(self.oven)
        else:
            oven = self.oven
        origins = set()
        for item in oven.get('peers', []):
            url = normalize_url(item['url']).rstrip('/')
            if re.fullmatch(r'https?://[a-zA-Z0-9._:\[\]%-]+', url):
                origins.add(url)
        return origins

    def peer_origin(self, env):
        path = env.get('PATH_INFO')
        origin = env.get('HTTP_ORIGIN')
        if not origin or path not in ('/api/oven-summary', '/api/update/check', '/api/update'):
            return None
        if origin in self.peer_origins():
            return origin
        if self.local_oven_switch and env.get('REMOTE_ADDR') in ('127.0.0.1', '::1'):
            # Only the local browser can use the companion service's loopback address.
            request_host = env.get('HTTP_HOST', '')
            for name in ('localhost', '127.0.0.1'):
                for own, peer in ((8080, 8090), (8090, 8080)):
                    if request_host == f'{name}:{own}' and origin == f'http://{name}:{peer}':
                        return origin
        return None

    def __call__(self, env, start_response):
        peer = self.peer_origin(env)
        try:
            if peer and env["REQUEST_METHOD"] == "OPTIONS":
                methods = "GET" if env["PATH_INFO"] == "/api/oven-summary" else "POST"
                if env.get("HTTP_ACCESS_CONTROL_REQUEST_METHOD") != methods:
                    status, headers, body = self.error(405, "Método no permitido.")
                else:
                    status, headers, body = 200, [("Access-Control-Allow-Methods", methods),
                                                  ("Access-Control-Allow-Headers", "Authorization, Content-Type, X-CJD-Request")], b""
            else:
                status, headers, body = self.handle(env)
        except ProfileNameConflict as exc:
            status, headers, body = self.json({'error': str(exc), 'suggested_name': exc.suggestion}, 409)
        except KeyError as exc:
            status, headers, body = self.error(404, str(exc.args[0]))
        except (ValueError, TypeError, UnicodeError, csv.Error) as exc:
            status, headers, body = self.error(400, str(exc))
        except CommunicationError as exc:
            status, headers, body = self.error(503, str(exc))
        except TimeoutError:
            status, headers, body = self.error(504, "La orden sigue en curso o su resultado es incierto. Consulta el estado antes de repetirla.")
        except Exception:
            import traceback
            traceback.print_exc()
            status, headers, body = self.error(500, "Error interno. Consulta el registro del servicio.")
        streamed = not isinstance(body, bytes)
        length = os.fstat(body.fileno()).st_size if streamed else len(body)
        headers = list(headers)
        if peer:
            headers += [("Access-Control-Allow-Origin", peer), ("Vary", "Origin")]
        if not any(name == "Cache-Control" for name, _ in headers):
            headers.append(("Cache-Control", "no-store"))
        if status != 304:
            headers.append(("Content-Length", str(length)))
        connect = "'self'"
        if env.get("PATH_INFO") in ("/", "/movil", "/movil/"):
            origins = self.peer_origins()
            if self.local_oven_switch:
                origins.update(f'http://{host}:{port}' for host in ('localhost', '127.0.0.1') for port in (8080, 8090))
            connect = ' '.join([connect, *sorted(origins)])
        headers += [("X-Content-Type-Options", "nosniff"),
                    ("Content-Security-Policy", f"default-src 'self'; style-src 'self'; script-src 'self'; connect-src {connect}; img-src 'self' data: blob:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"),
                    ("Referrer-Policy", "no-referrer")]
        try:
            start_response(f"{status} { {200:'OK',201:'Created',304:'Not Modified',400:'Bad Request',401:'Unauthorized',403:'Forbidden',404:'Not Found',405:'Method Not Allowed',409:'Conflict',413:'Payload Too Large',500:'Internal Server Error',503:'Service Unavailable',504:'Gateway Timeout'}.get(status,'Error')}", headers)
        except BaseException:
            if streamed:
                body.close()
            raise
        return FileWrapper(body, 64 * 1024) if streamed else [body]

    @staticmethod
    def json(data, status=200):
        return status, [("Content-Type", "application/json; charset=utf-8")], json.dumps(data, ensure_ascii=False, allow_nan=False).encode()

    def error(self, status, message):
        return self.json({"error": message}, status)

    @staticmethod
    def download(body, filename, content_type, *, utf8_filename=None):
        disposition = f'attachment; filename="{filename}"'
        if utf8_filename is not None:
            disposition += f"; filename*=UTF-8''{quote(utf8_filename, safe='')}"
        return 200, [("Content-Type", content_type), ("Content-Disposition", disposition)], body

    def handle(self, env):
        method, path = env["REQUEST_METHOD"], env.get("PATH_INFO", "/")
        request_host = urlsplit("//" + env.get("HTTP_HOST", "")).hostname
        # Only the dedicated PROXY listener sets this WSGI value, never an HTTP header.
        proxy_peer = tailscale_address(env.get('cjd.tailscale_peer'))
        if (self.host in ("127.0.0.1", "localhost")
                and request_host not in ("127.0.0.1", "localhost") and not proxy_peer):
            return self.error(403, "Host no autorizado.")
        if method not in ("GET", "POST", "PUT", "DELETE"):
            return self.error(405, "Método no permitido.")
        if path == '/healthz':
            if method != 'GET':return self.error(405,'Método no permitido.')
            return self.json({'status':'ok','version':__version__})
        if not path.startswith("/api/"):
            if method != "GET":
                return self.error(405, "Método no permitido.")
            compact = path in {"/movil", "/movil/"}
            filename = "index.html" if path == "/" or compact else path.removeprefix("/")
            if filename not in {"index.html", "app.js", "oven-tools.js", "style.css", "logo-cjd.png",
                                "cjd-notice.mp3", "cjd-temperature.mp3", "cjd-voice-panel.mp3",
                                "cjd-voice-modbus.mp3", "cjd-voice-mqtt.mp3", "cjd-voice-schedule.mp3",
                                "cjd-voice-finished.mp3", "cjd-voice-power-lost.mp3",
                                "cjd-voice-interruption.mp3"}:
                raise KeyError("Recurso no encontrado.")
            compressed = filename.endswith((".html", ".js", ".css")) and accepts_gzip(env.get("HTTP_ACCEPT_ENCODING", ""))
            headers, etag, body = static_response(filename, compact, compressed)
            validators = env.get("HTTP_IF_NONE_MATCH", "").split(",")
            if any(value.strip().removeprefix("W/") in (etag, "*") for value in validators):
                validators = [(name, value) for name, value in headers
                              if name in ("ETag", "Cache-Control", "Vary")]
                return 304, validators + [("Content-Length", str(len(body)))], b""
            return 200, headers, body
        if path == DIRECTORY_PATH:
            return self.handle_oven_directory(env)
        if self.token or self.password_verifier:
            candidate=supplied_password(env.get('HTTP_AUTHORIZATION',''))
            authorized=(self.password_verifier.verify(candidate) if self.password_verifier else
                candidate is not None and hmac.compare_digest(candidate.encode('utf-8'),self.token.encode('utf-8')))
            if not authorized:
                return self.error(401, "Introduce la clave de acceso del servicio.")
        parts = path.strip("/").split("/")
        photo_route = len(parts) == 4 and parts[1] == 'firings' and parts[3] == 'photo'
        data = None
        if method != "GET":
            if env.get("HTTP_X_CJD_REQUEST") != "1":
                return self.error(403, "Falta la cabecera de solicitud local.")
            origin = env.get("HTTP_ORIGIN")
            if origin and urlsplit(origin).netloc != env.get("HTTP_HOST") and not self.peer_origin(env):
                return self.error(403, "Origen de solicitud no permitido.")
            length = int(env.get("CONTENT_LENGTH") or 0)
            if path == "/api/backup" and method == "POST":
                if env.get("CONTENT_TYPE") != "application/vnd.sqlite3":
                    return self.error(415, "Selecciona un archivo de copia SQLite.")
                if not 0 < length <= MAX_BACKUP_BODY:
                    return self.error(413, "La copia debe ocupar más de 0 y como máximo 512 MiB.")
                return self.restore_backup(env["wsgi.input"], length)
            if not 0 <= length <= MAX_BODY:
                return self.error(413, "El archivo supera 32 MiB.")
            if photo_route and length > MAX_PHOTO_BYTES:
                return self.error(413, "La foto debe ocupar como máximo 500 KB.")
            raw = env["wsgi.input"].read(length)
            if method != "DELETE" or path == "/api/backup/files":
                if photo_route:
                    data = raw
                elif "application/json" in env.get("CONTENT_TYPE", ""):
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError("Se esperaba un objeto JSON.")
                else:
                    data = raw.decode("utf-8-sig")
        settings_allowed = bool(
            self.token or self.password_verifier or (
                private_update_address(env.get('REMOTE_ADDR'))
                and (private_update_address(request_host) or request_host == 'localhost'
                     or (request_host or '').rstrip('.').endswith(('.local', '.ts.net')))
            )
        )
        updates_allowed = self.updater and settings_allowed
        if path == "/api/oven-summary" and method == "GET":
            state = self.worker.snapshot(compact=True)
            summary = {key: state.get(key) for key in ("mode", "online", "pv", "sv", "state",
                       "timestamp", "step", "memory", "minutes", "port",
                       "finish_pending", "communication_status", "update_idle")}
            summary["scheduled"] = bool(state.get("scheduled_start"))
            summary["version"] = __version__
            broker = self.mqtt_bridge.snapshot() if self.mqtt_bridge else {}
            summary["mqtt"] = {key: bool(broker.get(key)) for key in ("enabled", "connected", "subscribed")}
            summary["update"] = self.updater.snapshot(state) if updates_allowed else {}
            summary["can_update"] = bool(updates_allowed)
            return self.json(summary)
        if path == "/api/backup/settings" and method in ("GET", "PUT"):
            if not settings_allowed:
                return self.error(403, "Abre el panel desde una red privada o con contraseña para gestionar las copias.")
            if method == "PUT":
                return self.json(self.backups.save(data))
            return self.json(self.backups.stats())
        if path == "/api/backup/latest" and method == "GET":
            if not settings_allowed:
                return self.error(403, "Acceso a las copias no autorizado.")
            copy = self.backups.latest()
            return self.download(copy, "cjd-auto.sqlite3", "application/vnd.sqlite3",
                                 utf8_filename=Path(copy.name).name)
        if path == "/api/backup/files" and method in ("GET", "DELETE"):
            if not settings_allowed:
                return self.error(403, "Abre el panel desde una red privada o con contraseña para gestionar las copias.")
            if method == "DELETE":
                return self.json(self.backups.remove(data.get("files")))
            return self.json(self.backups.list_files())
        if path == "/api/oven-settings" and method == "PUT":
            if not settings_allowed:
                return self.error(403, "Abre el panel desde una red privada o con contraseña para cambiar los ajustes.")
            return self.save_oven_settings(data)
        if path in {"/api/access/android", "/api/access/browser"} and method == "POST":
            return self.record_access(parts[-1], data, env.get('cjd.tailscale_peer') or env.get('REMOTE_ADDR'))
        if path == "/api/state" and method == "GET":
            view = parse_qs(env.get("QUERY_STRING", "")).get("view")
            compact = view == ["monitor"]
            state = self.worker.snapshot(compact=compact, include_recent=view != ["web"])
            if compact or view == ["web"]:
                state["schedule_results"] = self.store.start_results()
            if view == ["web"]:
                state["action_password"] = self.actions.kind
                state["oven"] = self.oven_directory.panel_view(self.oven) if self.oven_directory else self.oven
                state["oven_settings_allowed"] = settings_allowed and not self.oven_directory_failed
                if self.local_oven_switch and request_host in ("localhost", "127.0.0.1") and not proxy_peer:
                    state["local_oven_switch"] = True
                state["tailscale_client"] = bool(tailscale_address(env.get('cjd.tailscale_peer') or env.get('REMOTE_ADDR')))
            status, headers, body = self.json({**state, "version": __version__,
                "update": self.updater.snapshot(state) if updates_allowed and not compact else {},
                "mqtt": self.mqtt_bridge.snapshot() if self.mqtt_bridge else {"enabled": False, "connected": False}})
            headers, body = compress_response(headers, body, env.get("HTTP_ACCEPT_ENCODING", ""))
            return status, headers, body
        if path == "/api/live-readings" and method == "GET":
            minutes = parse_qs(env.get("QUERY_STRING", "")).get("minutes", ["3"])
            return self.json(self.worker.live_readings(int(minutes[0])))
        if path in {"/api/update", "/api/update/check"} and method == "POST":
            if not updates_allowed:
                return self.error(403, 'La actualización requiere el servicio instalado y acceso desde una red privada o con contraseña.')
            if path == "/api/update/check":
                try:
                    return self.json(self.updater.check_now())
                except (OSError, ValueError, HTTPException):
                    return self.error(503, 'El panel no pudo consultar la versión publicada en GitHub.')
            if not isinstance(data, dict):
                raise ValueError('Se esperaba una versión publicada.')
            if 'confirm_offline' in data:
                offline_id = data['confirm_offline']
                if not isinstance(offline_id, str) or not re.fullmatch('[0-9a-f]{32}', offline_id):
                    raise ValueError('Confirma que el horno está apagado antes de actualizar.')
                self.updater.start(data.get('version'), offline_id=offline_id)
            else:
                self.updater.start(data.get('version'))
            return self.json({'message': 'Preparando la actualización del programa.'})
        if path == "/api/events" and method == "GET":
            query = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True)
            cursors = {key: integer(int(query[key][0]), "Evento", 0 if key == "after" else 1, 2**63-1)
                       for key in ("before", "after") if key in query}
            if len(cursors) > 1:
                return self.error(400, "Usa un solo cursor de actividad.")
            status, headers, body = self.json(self.store.events(**cursors))
            headers, body = compress_response(headers, body, env.get("HTTP_ACCEPT_ENCODING", ""))
            return status, headers, body
        if path == "/api/profiles":
            if method == "GET":
                return self.json(self.store.profiles())
            if method == "POST":
                if not isinstance(data, dict):
                    raise ValueError("El perfil debe ser un objeto.")
                if data.get('memory_updates') is not None:
                    return self.json(self._worker_result('save_edited_profile', {'id': None, 'profile': data}), 201)
                return self.json(self.store.save_profile(data, creation_id=data.get('creation_id')), 201)
        if path == "/api/profiles/import" and method == "POST":
            batch = data if isinstance(data, dict) else {'csv': data}
            csv_data, decisions = batch.get('csv'), batch.get('decisions', {})
            skip_conflicts = batch.get('skip_conflicts', False)
            if not isinstance(csv_data, str) or not isinstance(decisions, dict) or type(skip_conflicts) is not bool:
                raise ValueError("Selecciona un CSV de curvas y revisa las decisiones de importación.")
            memory_choices = batch.get('memory_choices', {})
            if not isinstance(memory_choices, dict):
                raise ValueError('Revisa las memorias seleccionadas.')
            rows = list(parse_profile_csv(csv_data.lstrip('\ufeff')))
            import_batch = partial(self.store.import_profiles, rows, decisions,
                                   skip_conflicts=skip_conflicts, memory_choices=memory_choices)
            if decisions:
                # Serialize replacements with edits, mode changes and memory writes.
                result = self._worker_result('import_profiles', {'import_batch': import_batch})
            else:
                result = import_batch()
            return self.json(result, 200 if 'conflict' in result or 'memory_offer' in result else 201)
        if path == "/api/profiles/csv" and method == "GET":
            rows = (
                dict(curve=key, name=p["name"], notes=p["notes"] if i == 1 else "",
                     favorite=int(p["favorite"]), segment=i, **segment)
                for key, p in enumerate(self.store.profiles(), 1)
                for i, segment in enumerate(p["segments"], 1)
            )
            return self.download(csv_bytes(["curve", "favorite", *CSV_PROFILE_FIELDS], rows),
                                 "biblioteca-curvas.csv", "text/csv; charset=utf-8")
        if len(parts) >= 3 and parts[1] == "profiles":
            ident = parts[2]
            if len(parts) == 4 and parts[3] == "memory-targets" and method == "GET":
                return self.json(self.worker.profile_memory_targets(ident))
            if len(parts) == 4 and parts[3] == "favorite" and method == "PUT":
                if not isinstance(data, dict):
                    raise ValueError("Se esperaba un objeto JSON.")
                return self.json(self.store.set_favorite(ident, data.get('favorite')))
            if len(parts) == 4 and parts[3] == "csv" and method == "GET":
                # The Android file picker already handles /profiles/<id>/csv.
                # Curve IDs are hex UUIDs. Use a separate namespace for CJD profiles.
                if re.fullmatch(r'cjd-[a-f0-9]{32}', ident):
                    snapshot = self._worker_result('export_configuration', {'id': ident[4:]})
                    oven = self.oven_directory.panel_view(self.oven) if self.oven_directory else self.oven
                    name = oven.get('name') or 'CJD-9000P'
                    day = datetime.fromisoformat(snapshot['timestamp']).astimezone().date()
                    filename = profile_csv_filename(f"Configuración CJD - {name} - {day}")
                    return self.download(configuration_csv(name, snapshot), 'configuracion-cjd.csv',
                                         'text/csv; charset=utf-8', utf8_filename=filename)
                p = self.store.get_profile(ident)
                rows = [{"name": p["name"], "notes": p["notes"], "segment": i, **s} for i,s in enumerate(p["segments"], 1)]
                filename = profile_csv_filename(p["name"])
                fallback = profile_csv_filename(normalize('NFKD', filename[:-4]).encode('ascii', 'ignore').decode())
                return self.download(csv_bytes(CSV_PROFILE_FIELDS, rows),
                                     fallback, "text/csv; charset=utf-8", utf8_filename=filename)
            if len(parts) == 3:
                if method == "GET":
                    return self.json(self.store.get_profile(ident))
                if method == "PUT":
                    if not isinstance(data, dict):
                        raise ValueError('Se esperaba un objeto JSON.')
                    return self.json(self._worker_result('save_edited_profile', {'id': ident, 'profile': data}))
                if method == "DELETE":
                    self.store.delete_profile(ident)
                    return self.json({"message": "Curva eliminada."})
        if path == "/api/commands" and method == "POST":
            if not isinstance(data, dict):
                raise ValueError("Se esperaba una orden JSON.")
            if data.get('operation') in ('apply_configuration', 'save_configuration', 'delete_configuration',
                                         'queue_configuration', 'discard_configuration',
                                         'import_configuration') and not settings_allowed:
                return self.error(403, 'Acceso de configuración no permitido.')
            operation = data.get('operation')
            secret = data.pop('action_password', None)
            data.pop('_permit', None)
            if isinstance(operation, str) and operation in PROTECTED_ACTIONS:
                if self.worker.mode == 'physical' or (operation == 'apply_configuration' and self.actions.kind != 'unset'):
                    if self.actions.kind == 'unset':
                        return self.error(403, 'Configura una clave de órdenes o una contraseña web en el servidor.')
                    generation = self.worker.generation
                    if data.get('mode_generation', generation) != generation:
                        return self.error(403, 'Ha cambiado la conexión. Revisa el horno.')
                    try:
                        authorized = self.actions.verify(secret)
                    except ValueError as exc:
                        return self.error(403, str(exc))
                    if not authorized:
                        return self.error(403, 'Clave incorrecta. No se ha enviado ninguna orden al programador.')
                    data['mode_generation'] = generation
                    data['_permit'] = self.worker.action_permit
            return self.json(self._worker_result(operation, data))
        if path == "/api/firings" and method == "GET":
            return self.json(self.store.firings())
        if path == "/api/firings/import" and method == "POST":
            return self.json(self.import_firing(data), 201)
        if photo_route:
            if method == 'GET':
                return 200, [("Content-Type", "image/jpeg")], self.store.firing_photo(parts[2])
            if method == 'PUT':
                if env.get('CONTENT_TYPE') != 'image/jpeg' or not valid_firing_jpeg(data):
                    return self.error(400, 'La foto debe ser JPEG y medir hasta 1600 píxeles por lado.')
                self.store.change_firing_photo(parts[2], data)
                return self.json({'has_photo': True})
            if method == 'DELETE':
                self.store.change_firing_photo(parts[2], None)
                return self.json({'has_photo': False})
        if len(parts) == 3 and parts[1] == 'firings':
            if method == 'PUT':
                return self.json(self.store.update_firing(parts[2], data))
            if method == 'DELETE':
                self.store.delete_firing(parts[2])
                return self.json({'message': 'Cocción eliminada con sus lecturas y eventos.'})
        if len(parts) in (3,4) and parts[1] == "firings" and method == "GET":
            ident = parts[2]
            exporting = len(parts) == 4 and parts[3] == "csv"
            if len(parts) == 4 and not exporting:
                raise KeyError("Recurso no encontrado.")
            if exporting:
                return self.export_firing_csv(ident)
            compact = parse_qs(env.get("QUERY_STRING", "")).get("view") == ["chart"]
            status, headers, body = self.json(self.store.firing(ident, chart=True, compact=compact))
            headers, body = compress_response(headers, body, env.get("HTTP_ACCEPT_ENCODING", ""))
            return status, headers, body
        if path == "/api/backup" and method == "GET":
            with tempfile.TemporaryDirectory() as directory:
                dest = Path(directory) / "cjd.sqlite3"
                self.store.backup(dest)
                return self.download(dest.open("rb"), "cjd-backup.sqlite3", "application/vnd.sqlite3")
        raise KeyError("Recurso o método no encontrado.")

    def _worker_result(self, operation, payload):
        future = self.worker.submit(operation, payload)
        try:
            return future.result(timeout=15)
        except TimeoutError:
            future.cancel()  # Si seguía en cola, impedir una ejecución tardía.
            raise

    def restore_backup(self, incoming, length):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "backup.sqlite3"
            with path.open("wb") as target:
                while length:
                    block = incoming.read(min(length, 256 * 1024))
                    if not block:
                        raise ValueError("La carga de la copia de seguridad está incompleta.")
                    target.write(block)
                    length -= len(block)
            with path.open("rb") as source:
                if source.read(16) != b"SQLite format 3\x00":
                    raise ValueError("El archivo no es una copia SQLite.")
            future = self.worker.submit('restore_backup', {'restore': lambda: self.store.restore_backup(path)})
            return self.json(future.result())

    @staticmethod
    def csv_firing_program(value):
        try:
            points = json.loads(value)
            if not isinstance(points, list) or len(points) != 20:
                raise ValueError()
            return [{"temperature": integer(point["temperature"], "Temperatura", -32768, 65535),
                     "minutes": integer(point["minutes"], "Tiempo", 0, 65535)} for point in points]
        except (ValueError, KeyError, TypeError):
            raise ValueError("El programa guardado en el CSV no es válido.") from None

    def export_firing_csv(self, ident):
        file = tempfile.TemporaryFile("w+b")
        try:
            with self.store.firing_csv_rows(ident) as (program, times, capture, rows), io.TextIOWrapper(
                    os.fdopen(os.dup(file.fileno()), "wb"), encoding="utf-8-sig", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(CSV_FIELDS + CSV_FIRING_METADATA)
                first = next(rows, None)
                if first is not None:
                    writer.writerow([*first, json.dumps(program, separators=(",", ":")) if program else "",
                                     json.dumps(times, separators=(",", ":")),
                                     json.dumps(capture, separators=(",", ":")) if capture else ""])
                    writer.writerows([*row, "", "", ""] for row in rows)
            file.seek(0)
            return self.download(file, f"coccion-{ident}.csv", "text/csv; charset=utf-8")
        except BaseException:
            file.close()
            raise

    def import_firing(self, text):
        text = text.removeprefix("\ufeff")
        reader = csv.DictReader(io.StringIO(text))
        legacy = not set(CSV_FIELDS).issubset(reader.fieldnames or ())
        if legacy:
            reader = csv.DictReader(io.StringIO(text), delimiter=";")
            if not LEGACY_FIRING_FIELDS.issubset(reader.fieldnames or ()):
                raise ValueError("CSV no compatible. Usa un histórico del comunicador CJD o un CSV exportado por el panel.")
        rows = []
        program = []
        capture = None
        previous = None
        for r in reader:
            if not legacy and r.get("cjd_configuration"):
                if capture is not None:
                    raise ValueError("El CSV contiene más de una configuración.")
                capture = validate_capture(r["cjd_configuration"])
            if not legacy and r.get("cjd_program"):
                if program:
                    raise ValueError("El CSV contiene más de un programa guardado.")
                program = self.csv_firing_program(r["cjd_program"])
            if legacy:
                stamp = r.get("timestamp_utc") or datetime.fromisoformat(
                    f'{r["fecha"]}T{r["hora"]}').astimezone().isoformat()
                r = {"timestamp": stamp, "pv": r["PV"], "sv": r["SV"], "state": r["estado"],
                     "step": r["segmento"], "minutes": r["tiempo_CJD"], "memory": "0"}
            stamp = datetime.fromisoformat(r["timestamp"])
            if stamp.tzinfo is None:
                raise ValueError("Las fechas CSV deben incluir zona horaria.")
            stamp = stamp.astimezone(timezone.utc).isoformat(timespec="milliseconds")
            if previous and stamp < previous:
                raise ValueError("Las lecturas deben estar ordenadas por fecha.")
            previous = stamp
            pv, sv = float(r["pv"]), float(r["sv"])
            if not (-32768 <= pv <= 32767 and -32768 <= sv <= 32767):
                raise ValueError("Temperaturas CSV inválidas.")
            rows.append((stamp, pv, sv, integer(int(r["state"]), "Estado",0,2),
                         integer(int(r["step"]), "Segmento",0 if r["memory"] == "0" else 1,20),
                         integer(int(r["minutes"]), "Tiempo",0,32767),
                         integer(int(r["memory"]), "Memoria",0,4)))
        if not rows:
            raise ValueError("CSV vacío.")
        ident = uuid.uuid4().hex
        with self.store.lock, self.store.db:
            self.store.db.execute("INSERT INTO firings(id,name,started_at,ended_at,status,memory,snapshot,origin) VALUES(?,?,?,?,?,?,?,?)",
                (ident, "Cocción importada", rows[0][0], rows[-1][0], "imported", rows[0][-1], json.dumps(program), "import"))
            if capture:
                self.store.db.execute('INSERT INTO firing_configurations VALUES (?,?)', (ident, json.dumps(capture)))
            self.store.db.executemany("INSERT INTO readings(firing_id,timestamp,pv,sv,state,step,minutes,memory) VALUES(?,?,?,?,?,?,?,?)",
                                     [(ident,*r) for r in rows])
            self.store.db.execute("INSERT INTO events(firing_id,timestamp,kind,origin,message) VALUES(?,?,?,?,?)",
                (ident, utcnow(), "imported", "import", ("CSV importado con el programa original." if program else
                                      "CSV importado sin programa original.")))
        return {"id": ident, "samples": len(rows)}


class ThreadedServer(ThreadingMixIn, WSGIServer):
    daemon_threads = False

    def get_request(self):
        connection, peer = super().get_request()
        connection.settimeout(30)
        return connection, peer


def serve(app, host, port):
    return make_server(host, port, app, server_class=ThreadedServer)

class TailscaleProxyRequestHandler(WSGIRequestHandler):
    """Read PROXY v2 from the dedicated localhost listener before handling HTTP."""

    def handle(self):
        try:
            self.connection.settimeout(3)
            header = self.rfile.read(16)
            if len(header) != 16 or header[:13] != b'\r\n\r\n\0\r\nQUIT\n!':
                return
            address_size = {0x11: 4, 0x21: 16}.get(header[13])
            payload_size = int.from_bytes(header[14:16], 'big')
            if not address_size or not 2 * address_size + 4 <= payload_size <= 512:
                return
            payload = self.rfile.read(payload_size)
            if len(payload) != payload_size:
                return
            self.tailscale_peer = tailscale_address(payload[:address_size])
            if not self.tailscale_peer:
                return
        except (OSError, ValueError):
            return
        self.connection.settimeout(30)
        super().handle()

    def get_environ(self):
        env = super().get_environ()
        env['cjd.tailscale_peer'] = self.tailscale_peer
        return env


def serve_tailscale_proxy(app, port):
    return make_server('127.0.0.1', port, app, server_class=ThreadedServer,
                       handler_class=TailscaleProxyRequestHandler)
