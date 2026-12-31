"""Persistencia transaccional SQLite y snapshots de cocción en UTC."""
import json
import logging
from collections import OrderedDict, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import threading
import uuid
from .model import integer, memory_pairs, profile, utcnow
from .analysis import summarize, curve_key, chart_data, segment_observed_times
from .controller_settings import LIMITS, validate_settings


def full_configuration(raw):
    values = json.loads(raw)
    if (not isinstance(values, dict) or set(values) != {f'{i:02X}' for i in range(0xA0, 0xC4)}
            or any(type(v) is not int or not -32768 <= v <= 65535 for v in values.values())):
        raise ValueError('Configuración del programador incompleta.')
    return values


def validate_capture(raw):
    """Validate recorded data without imposing the editor's writable ranges."""
    try:
        data = json.loads(raw)
        regs = data['registers']
        if (set(data) == {'timestamp', 'registers'} and
                datetime.fromisoformat(data['timestamp']).tzinfo is not None and
                isinstance(regs, dict) and {'B7', 'C2'} <= regs.keys() and
                all(re.fullmatch(r'[AB][0-9A-F]|C[0-3]', k) and type(v) is int
                    and -32768 <= v <= 65535 for k, v in regs.items())):
            return data
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    raise ValueError('Configuración de cocción no válida.')


SCHEMA_VERSION = 6
MAX_CLOSED_CHARTS = 12
MAX_PHOTO_BYTES = 500_000
SQLITE_TIMEOUT_SECONDS = 10
logger = logging.getLogger(__name__)


class ProfileNameConflict(ValueError):
    def __init__(self, name, taken):
        super().__init__('Ya existe una curva con ese nombre.')
        self.suggestion = available_profile_name(name, taken)


def available_profile_name(name, taken):
    base = re.sub(r' \([1-9][0-9]*\)$', '', name)
    number = 1
    while True:
        suffix = f' ({number})'
        suggestion = base[:120-len(suffix)].rstrip() + suffix
        if suggestion.casefold() not in taken:
            return suggestion
        number += 1


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        # Cache only the derived series and statistics; read mutable metadata from SQLite.
        self._closed_charts = OrderedDict()
        self._history_generation = 0
        # If both locks are needed, acquire self.lock before the chart cache lock.
        # Cache readers use a separate SQLite connection and release this lock before I/O.
        self._closed_charts_lock = threading.Lock()
        self.mqtt_history_enabled = False
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=SQLITE_TIMEOUT_SECONDS)
        self.db.row_factory = sqlite3.Row
        schema = self.db.execute('PRAGMA user_version').fetchone()[0]
        if schema > SCHEMA_VERSION:
            self.db.close()
            raise ValueError('La base usa un esquema posterior; utiliza una versión compatible del panel.')
        if 0 < schema < SCHEMA_VERSION:
            backup = self.path.with_name(self.path.name + f'.pre-schema-{SCHEMA_VERSION}.bak')
            if not backup.exists():
                with closing(sqlite3.connect(backup)) as target:
                    self.db.backup(target)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS scheduled_starts (
          source TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS offline_update_stop (
          source TEXT PRIMARY KEY, observed_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS local_programmer_seen (
          id INTEGER PRIMARY KEY CHECK(id=1));
        CREATE TABLE IF NOT EXISTS start_results (
          id TEXT PRIMARY KEY, start_at TEXT NOT NULL, memory INTEGER NOT NULL,
          result TEXT NOT NULL, firing_id TEXT);
        CREATE TABLE IF NOT EXISTS controller_presets (
          id TEXT PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL,
          registers TEXT NOT NULL, captured TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS configuration_observations (
          source TEXT PRIMARY KEY, registers TEXT NOT NULL, captured TEXT NOT NULL,
          reconstructed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS configuration_proposals (
          id TEXT PRIMARY KEY, source TEXT NOT NULL UNIQUE, baseline TEXT NOT NULL,
          settings TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS profiles (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, notes TEXT NOT NULL,
          segments TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS simulator_memories (
          memory INTEGER PRIMARY KEY CHECK(memory BETWEEN 1 AND 4),
          segments TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_observations (
          source TEXT NOT NULL, memory INTEGER NOT NULL, program TEXT NOT NULL, read_at TEXT NOT NULL,
          PRIMARY KEY(source, memory));
        CREATE TABLE IF NOT EXISTS memory_proposals (
          id TEXT PRIMARY KEY, source TEXT NOT NULL, memory INTEGER NOT NULL,
          profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
          name TEXT NOT NULL, baseline TEXT NOT NULL, program TEXT NOT NULL,
          UNIQUE(source, memory));
        CREATE TABLE IF NOT EXISTS firings (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, started_at TEXT NOT NULL,
          ended_at TEXT, status TEXT NOT NULL, memory INTEGER NOT NULL,
          snapshot TEXT NOT NULL, origin TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS firing_configurations (
          firing_id TEXT PRIMARY KEY REFERENCES firings(id) ON DELETE CASCADE,
          capture TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS firing_photos (
          firing_id TEXT PRIMARY KEY REFERENCES firings(id) ON DELETE CASCADE,
          photo BLOB NOT NULL CHECK(length(photo) <= 500000));
        CREATE TABLE IF NOT EXISTS readings (
          id INTEGER PRIMARY KEY, firing_id TEXT REFERENCES firings(id),
          timestamp TEXT NOT NULL, pv REAL NOT NULL, sv REAL NOT NULL,
          state INTEGER NOT NULL, step INTEGER NOT NULL, minutes INTEGER NOT NULL,
          memory INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS readings_firing_time ON readings(firing_id,timestamp);
        CREATE INDEX IF NOT EXISTS open_firings ON firings(id) WHERE ended_at IS NULL;
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, firing_id TEXT REFERENCES firings(id),
          timestamp TEXT NOT NULL, kind TEXT NOT NULL, origin TEXT NOT NULL,
          message TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS events_firing ON events(firing_id,id);
        CREATE TABLE IF NOT EXISTS mqtt_event_cursors (
          destination TEXT PRIMARY KEY, event_id INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS mqtt_history_runs (run_id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS mqtt_history_outbox (
          sequence INTEGER PRIMARY KEY AUTOINCREMENT,
          topic TEXT NOT NULL, payload TEXT NOT NULL);

        ''')
        # Migración aditiva del esquema inicial; no elimina perfiles ni lecturas.
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            profile_columns = {r['name'] for r in self.db.execute('PRAGMA table_info(profiles)')}
            if 'favorite' not in profile_columns:
                self.db.execute('ALTER TABLE profiles ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0')
            columns = {r['name'] for r in self.db.execute('PRAGMA table_info(firings)')}
            if 'notes' not in columns:
                self.db.execute("ALTER TABLE firings ADD COLUMN notes TEXT NOT NULL DEFAULT ''")
            if 'curve_name' not in columns:
                self.db.execute("ALTER TABLE firings ADD COLUMN curve_name TEXT NOT NULL DEFAULT ''")
                self.db.execute("UPDATE firings SET curve_name=name")
            if 'mode' not in columns:
                self.db.execute("ALTER TABLE firings ADD COLUMN mode TEXT NOT NULL DEFAULT 'simulator'")
            definition = self.db.execute("SELECT sql FROM sqlite_schema WHERE name='events'").fetchone()[0]
            if 'AUTOINCREMENT' not in definition.upper():
                # Keep the schema-6 column layout, but never reuse an event ID after deletion.
                self.db.execute('ALTER TABLE events RENAME TO events_before_cursor')
                self.db.execute('''CREATE TABLE events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, firing_id TEXT REFERENCES firings(id),
                    timestamp TEXT NOT NULL, kind TEXT NOT NULL, origin TEXT NOT NULL, message TEXT NOT NULL)''')
                fields = 'id, firing_id, timestamp, kind, origin, message'
                self.db.execute(f'INSERT INTO events ({fields}) SELECT {fields} FROM events_before_cursor')
                self.db.execute('DROP TABLE events_before_cursor')
                self.db.execute('CREATE INDEX events_firing ON events(firing_id,id)')
            self.db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
        # No asumir continuidad tras reiniciar la app; no se envía STOP ni RUN al CJD.
        with self.lock, self.db:
            active = self.db.execute("""SELECT id, COALESCE(
                (SELECT timestamp FROM readings WHERE firing_id=firings.id ORDER BY id DESC LIMIT 1),
                started_at) AS last_seen FROM firings WHERE ended_at IS NULL""").fetchall()
            if active:
                self.db.execute('DELETE FROM offline_update_stop')
            for row in active:
                self.event("interrupted", "system", "Servicio reiniciado: sesión anterior interrumpida; continuidad no confirmada.", row["id"])
                self.db.execute("UPDATE firings SET ended_at=?, status='interrupted' WHERE id=?",
                                (row["last_seen"], row["id"]))
                self._queue_firing_end(row['id'], row['last_seen'], confirmed=False, reason='servicio_reiniciado')

    def update_clear(self):
        with self.lock:
            return not self.db.execute('''SELECT EXISTS(SELECT 1 FROM firings WHERE ended_at IS NULL)
                OR EXISTS(SELECT 1 FROM scheduled_starts)''').fetchone()[0]

    def has_physical_reference(self):
        with self.lock:
            return bool(self.db.execute("""SELECT
                EXISTS(SELECT 1 FROM local_programmer_seen)
                OR EXISTS(SELECT 1 FROM memory_observations WHERE source LIKE '["physical",%')
                OR EXISTS(SELECT 1 FROM configuration_observations WHERE source LIKE '["physical",%')
                OR EXISTS(SELECT 1 FROM firings WHERE mode='physical')
                OR EXISTS(SELECT 1 FROM offline_update_stop)
                """).fetchone()[0])

    def mark_physical_seen(self):
        with self.lock, self.db:
            self.db.execute('INSERT OR IGNORE INTO local_programmer_seen VALUES (1)')

    def offline_stop(self, source):
        with self.lock:
            row = self.db.execute('SELECT observed_at FROM offline_update_stop WHERE source=?', (source,)).fetchone()
            return row[0] if row else None

    def remember_offline_stop(self, source, stamp):
        # Local observation only. Never copy it from a restored database.
        with self.lock, self.db:
            self.db.execute('DELETE FROM offline_update_stop')
            if stamp:
                self.db.execute('INSERT INTO offline_update_stop VALUES (?,?)', (source, stamp))

    def save_start(self, origin, schedule):
        source = json.dumps(origin)
        with self.lock, self.db:
            if schedule is None:
                self.db.execute('DELETE FROM scheduled_starts WHERE source=?', (source,))
            else:
                self.db.execute('INSERT OR REPLACE INTO scheduled_starts VALUES (?,?)',
                                (source, json.dumps(schedule, allow_nan=False)))

    def consume_start(self, schedule, result):
        # Remove authorization and record the outcome together. Never replay a RUN after a crash.
        with self.lock, self.db:
            self.db.execute('DELETE FROM scheduled_starts WHERE source=?', (json.dumps(schedule['origin']),))
            self._record_start(schedule, result)

    def _record_start(self, schedule, result):
        self.db.execute('INSERT OR REPLACE INTO start_results VALUES (?,?,?,?,NULL)',
                        (schedule['id'], schedule['start_at'], schedule['memory'], result))
        self.db.execute('DELETE FROM start_results WHERE rowid NOT IN '
                        '(SELECT rowid FROM start_results ORDER BY rowid DESC LIMIT 8)')

    def complete_start(self, ident, firing_id):
        with self.lock, self.db:
            self.db.execute("UPDATE start_results SET result=?,firing_id=? WHERE id=? AND result='attempting'",
                            ('started' if firing_id else 'unconfirmed', firing_id, ident))

    def start_results(self):
        with self.lock:
            return [dict(row) for row in self.db.execute(
                "SELECT * FROM start_results ORDER BY rowid")]

    def recover_starts(self, now):
        # No se importa esta tabla al restaurar copias. Recuperar nunca autoriza RUN.
        result = {}
        with self.lock, self.db:
            self.db.execute("UPDATE start_results SET result='unconfirmed' WHERE result='attempting'")
            rows = self.db.execute('SELECT source,payload FROM scheduled_starts').fetchall()
            for source, raw in rows:
                try:
                    data = json.loads(raw)
                    mode, port = json.loads(source)
                    origin = (mode, port)
                    instant = datetime.fromisoformat(data['start_at'])
                    if (mode not in ('simulator', 'physical') or (port is not None and not isinstance(port, str))
                            or list(origin) != data['origin'] or instant.tzinfo is None
                            or instant.timestamp() != data['timestamp']
                            or not isinstance(data['id'], str) or not isinstance(data['source'], str)
                            or not isinstance(data['segments'], list) or len(data['segments']) != 20):
                        raise ValueError()
                    integer(data['memory'], 'Memoria', 1, 4)
                    profile(data['library'] if 'library' in data else {'name':'Memoria', 'segments':data['segments']})
                except (TypeError, KeyError, ValueError, OverflowError, OSError):
                    self.db.execute('DELETE FROM scheduled_starts WHERE source=?', (source,))
                    self.event('schedule_cancelled', 'system', 'Inicio vencido o inválido al reiniciar. No se enviará RUN.')
                    continue
                if instant.timestamp() <= now:
                    self.db.execute('DELETE FROM scheduled_starts WHERE source=?', (source,))
                    self._record_start(data, 'restart_expired')
                    self.event('schedule_cancelled', 'system', 'Inicio vencido al reiniciar. No se enviará RUN.')
                    continue
                result[origin] = dict(data, origin=origin, needs_confirmation=True)
                self.event('schedule_recovered', 'system',
                           f"Inicio recuperado en {data['source']} · Memoria {data['memory']}. Confirma la hora para activarlo.")
        return result

    def interrupt(self, ident, message):
        with self.lock, self.db:
            stamp = utcnow()
            last = self.db.execute('SELECT timestamp FROM readings WHERE firing_id=? ORDER BY id DESC LIMIT 1',
                                   (ident,)).fetchone()
            end = last['timestamp'] if last else stamp
            self.db.execute("UPDATE firings SET ended_at=?,status='interrupted' WHERE id=?", (end, ident))
            self.db.execute("INSERT INTO events(firing_id,timestamp,kind,origin,message) VALUES(?,?,?,?,?)",
                            (ident, stamp, 'possible_restart', 'observed', message))
            self._queue_firing_end(ident, end, confirmed=False, reason='continuidad_no_confirmada')

    def _legacy_configuration(self, source):
        # Older panels kept the pre-write copy. Only use verified events from that
        # same short operation, never a library profile or an imported firing.
        row = self.db.execute("""SELECT registers,captured,kind FROM controller_presets
            WHERE source=? AND kind IN ('automatic','backup') ORDER BY captured DESC LIMIT 1""",
            (source,)).fetchone()
        if not row:
            return None
        try:
            registers = full_configuration(row['registers'])
            stamp = row['captured']
            if datetime.fromisoformat(stamp).tzinfo is None:
                return None
        except (ValueError, TypeError):
            return None
        if row['kind'] == 'automatic':
            codes = {limit[0]: key for key, limit in LIMITS.items()}
            # Events have no USB identifier. Stop at any other automatic backup.
            events = self.db.execute("""SELECT timestamp,message FROM events
                WHERE kind='configuration' AND origin='app' AND timestamp>=?
                AND julianday(timestamp)-julianday(?) BETWEEN 0 AND 30.0/86400
                AND timestamp < COALESCE((SELECT MIN(captured) FROM controller_presets
                    WHERE kind='automatic' AND captured>?), '9999') ORDER BY id""", (stamp, stamp, stamp))
            for event in events:
                match = re.fullmatch(r'(\w+) verificado: (-?\d+) → (-?\d+)\.', event['message'])
                if not match or match[1] not in codes:
                    break
                key = codes[match[1]]
                if registers[key] != int(match[2]) or not -32768 <= int(match[3]) <= 32767:
                    break
                registers[key] = int(match[3])
        self.db.execute('INSERT INTO configuration_observations VALUES (?,?,?,1)',
                        (source, json.dumps(registers), stamp))
        return dict(registers=registers, timestamp=stamp, reconstructed=True)

    def last_configuration(self, source):
        with self.lock, self.db:
            row = self.db.execute('SELECT * FROM configuration_observations WHERE source=?', (source,)).fetchone()
            if not row:
                return self._legacy_configuration(source)
            return dict(registers=json.loads(row['registers']), timestamp=row['captured'],
                        reconstructed=bool(row['reconstructed']))

    def observe_configuration(self, source, registers, stamp):
        with self.lock, self.db:
            self.db.execute('INSERT OR REPLACE INTO configuration_observations VALUES (?,?,?,0)',
                            (source, json.dumps(registers), stamp))
            pending = self.configuration_proposal(source)
            if pending and all(registers.get(k) == v for k,v in pending['settings'].items()):
                self.db.execute('DELETE FROM configuration_proposals WHERE id=?', (pending['id'],))
                return True
        return False

    def configuration_proposal(self, source):
        with self.lock:
            row = self.db.execute('SELECT * FROM configuration_proposals WHERE source=?', (source,)).fetchone()
            if row:
                return dict(id=row['id'], baseline=json.loads(row['baseline']),
                            settings=json.loads(row['settings']), created=row['created'])

    def configuration_notice(self, source):
        with self.lock:
            row = self.db.execute('SELECT id FROM configuration_proposals WHERE source=?', (source,)).fetchone()
            return row['id'] if row else None

    def queue_configuration(self, source, baseline, settings):
        with self.lock, self.db:
            self.db.execute('INSERT OR REPLACE INTO configuration_proposals VALUES (?,?,?,?,?)',
                            (uuid.uuid4().hex, source, json.dumps(baseline), json.dumps(settings), utcnow()))

    def discard_configuration(self, source, ident):
        with self.lock, self.db:
            self.db.execute('DELETE FROM configuration_proposals WHERE source=? AND id=?', (source, ident))

    def controller_presets(self, source):
        with self.lock:
            rows = self.db.execute('SELECT * FROM controller_presets WHERE source=? ORDER BY rowid DESC', (source,))
            return [dict(id=r['id'], name=r['name'], kind=r['kind'], timestamp=r['captured'],
                         registers=json.loads(r['registers'])) for r in rows]

    def save_controller_preset(self, source, kind, name, registers, timestamp):
        with self.lock, self.db:
            if kind.startswith('import-'):
                for preset in self.controller_presets(source):
                    if (preset['kind'].startswith('import-') and preset['name'] == name
                            and preset['timestamp'] == timestamp):
                        if preset['registers'] != registers:
                            raise ValueError('Ya hay una configuración distinta de ese horno con la misma fecha.')
                        return False
            if kind == 'profile' and any(r['kind'] == kind and r['name'].casefold() == name.casefold()
                                         for r in self.controller_presets(source)):
                raise ValueError('Ya existe un perfil con ese nombre.')
            self.db.execute('INSERT INTO controller_presets VALUES (?,?,?,?,?,?)',
                            (uuid.uuid4().hex, source, kind, name, json.dumps(registers), timestamp))
            return True

    def remove_controller_preset(self, source, ident):
        with self.lock, self.db:
            self.db.execute('DELETE FROM controller_presets WHERE source=? AND id=?', (source, ident))

    def simulator_memories(self):
        with self.lock:
            rows = self.db.execute('SELECT memory, segments FROM simulator_memories')
            return {row['memory']: memory_pairs(json.loads(row['segments'])) for row in rows}

    def save_simulator_memory(self, memory, segments):
        integer(memory, "Memoria", 1, 4)
        segments = memory_pairs(segments)
        with self.lock, self.db:
            self.db.execute('''INSERT INTO simulator_memories (memory, segments) VALUES (?, ?)
              ON CONFLICT(memory) DO UPDATE SET segments=excluded.segments''',
                            (memory, json.dumps(segments)))

    def profiles(self):
        with self.lock:
            return [self._profile(r) for r in self.db.execute("SELECT * FROM profiles ORDER BY favorite DESC, name COLLATE NOCASE")]

    def import_profiles(self, data, decisions, *, skip_conflicts=False, memory_choices=None,
                        source=None, generation=None, available=False):
        incoming = [{**profile(item), "favorite": item["favorite"]} for item in data]
        if not incoming:
            raise ValueError("El CSV no contiene curvas.")
        timestamp = utcnow()
        groups = defaultdict(dict)
        changes = {}
        originals = {}
        skipped = conflicts_skipped = 0
        with self.lock, self.db:
            for saved in self.profiles():
                groups[saved['name'].casefold()][saved['id']] = saved
                originals[saved['id']] = saved
            for index, item in enumerate(incoming):
                group = groups[item['name'].casefold()]
                signature = curve_key(item['segments'])
                if any(old['notes'] == item['notes'] and curve_key(old['segments']) == signature
                       for old in group.values()):
                    skipped += 1
                    continue
                target = None
                if group:
                    candidates = [group[ident] for ident in sorted(group)]
                    # Tie the choice to the incoming program and the exact candidates shown.
                    token = sha256(json.dumps([item, candidates], sort_keys=True).encode()).hexdigest()
                    choice = decisions.get(str(index))
                    conflict = dict(index=index, token=token, incoming=item, candidates=candidates)
                    if not isinstance(choice, dict) or choice.get('token') != token:
                        if skip_conflicts:
                            conflicts_skipped += 1
                            continue
                        conflict['suggested_name'] = available_profile_name(item['name'], groups)
                        return {"conflict": conflict}
                    target = choice.get('target')
                    if target is not None:
                        if not isinstance(target, str) or target not in group:
                            raise ValueError("Elige la curva que quieres reemplazar.")
                        item = {**item, 'name': group[target]['name']}
                    else:
                        name = choice.get('name')
                        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
                            raise ValueError("Introduce un nombre de hasta 120 caracteres para la copia.")
                        name = name.strip()
                        if name.casefold() in groups:
                            conflict.update(suggested_name=available_profile_name(name, groups), rejected_name=name)
                            return {"conflict": conflict}
                        item = {**item, 'name': name}
                        group = groups[name.casefold()]
                if target is None:
                    ident = f'import:{index}'
                else:
                    ident = target
                favorite = item['favorite']
                if favorite is None:
                    favorite = group[target]['favorite'] if target is not None else False
                updated = {**item, 'favorite': favorite, 'id': ident, 'updated_at': None}
                group[ident] = changes[ident] = updated

            # Compare the original with the final program, even if several CSV rows
            # replace the same profile. No writes until every decision is settled.
            memory_choices = memory_choices or {}
            updates = {}
            reserved = set()
            omitted = set()
            for ident, item in changes.items():
                old = originals.get(ident)
                if not old:
                    continue
                desired = curve_key(item['segments'])
                if curve_key(old['segments']) == desired:
                    continue
                targets = [t for t in self.memory_targets(source, old) if t['memory'] not in reserved
                           and curve_key(t['program']) != desired]
                choice = memory_choices.get(ident)
                if not targets:
                    if choice:
                        raise ValueError('Cambiaron las memorias coincidentes. Vuelve a importar el archivo.')
                    updates[ident] = []
                    continue
                # A fresh timestamp alone must not invalidate an unchanged program.
                programs = [(t['memory'], t['program'], t['baseline']) for t in targets]
                token = sha256(json.dumps([source, generation, old, item, programs], sort_keys=True).encode()).hexdigest()
                if not isinstance(choice, dict) or choice.get('token') != token:
                    return {'memory_offer': dict(id=ident, name=item['name'], token=token,
                                                 targets=targets, available=available)}
                if choice.get('omit') is True:
                    omitted.add(ident)
                    conflicts_skipped += 1
                    continue
                slots = choice.get('slots')
                offered = {t['memory'] for t in targets}
                if (not isinstance(slots, list) or len(slots) > 4 or
                        any(type(slot) is not int or slot not in offered for slot in slots)):
                    raise ValueError('Elige solo las memorias coincidentes.')
                updates[ident] = [t for t in targets if t['memory'] in slots]
                reserved.update(slots)

            ids = []
            added = replaced = 0
            for ident, item in changes.items():
                if ident in omitted:
                    continue
                values = (item['name'], item['notes'], json.dumps(item['segments']), timestamp, item['favorite'])
                if ident.startswith('import:'):
                    ident = uuid.uuid4().hex
                    self.db.execute('INSERT INTO profiles (name,notes,segments,updated_at,favorite,id) VALUES (?,?,?,?,?,?)',
                                    (*values, ident))
                    added += 1
                else:
                    self.db.execute('UPDATE profiles SET name=?,notes=?,segments=?,updated_at=?,favorite=? WHERE id=?',
                                    (*values, ident))
                    replaced += 1
                ids.append(ident)
            result = dict(count=added, replaced=replaced, skipped=skipped)
            proposals = []
            for ident, targets in updates.items():
                proposals.extend(self._replace_memory_proposals(source, changes[ident], targets))
            if proposals:
                result.update(queued_memory_updates=proposals, generation=generation, available=available)
            if conflicts_skipped:
                result['conflicts_skipped'] = conflicts_skipped
            if len(incoming) == 1 and len(ids) == 1:
                result.update(self.get_profile(ids[0]))
            return result

    def memory_observations(self, source):
        with self.lock:
            rows = self.db.execute('SELECT memory, program, read_at FROM memory_observations WHERE source=?',
                                   (source,))
            return {row['memory']: {'segments': json.loads(row['program']), 'read_at': row['read_at']}
                    for row in rows}

    @staticmethod
    def _profile(row):
        result = dict(row)
        result["segments"] = json.loads(result["segments"])
        result["favorite"] = bool(result["favorite"])
        return result

    def get_profile(self, ident):
        with self.lock:
            row = self.db.execute("SELECT * FROM profiles WHERE id=?", (ident,)).fetchone()
            if row is None:
                raise KeyError("Curva no encontrada.")
            return self._profile(row)

    def observe_memories(self, source, readings, timestamp, *, reconnected=False):
        with self.lock, self.db:
            for memory, program in readings.items():
                self.db.execute("""INSERT INTO memory_observations VALUES (?,?,?,?)
                    ON CONFLICT(source,memory) DO UPDATE SET program=excluded.program, read_at=excluded.read_at
                    WHERE memory_observations.program<>excluded.program OR ?
                       OR julianday(excluded.read_at)-julianday(memory_observations.read_at)>=1.0/1440""",
                    (source, memory, json.dumps(program), timestamp, reconnected))
                proposal = self.db.execute('SELECT id,program FROM memory_proposals WHERE source=? AND memory=?',
                                           (source, memory)).fetchone()
                if proposal and curve_key(json.loads(proposal['program'])) == curve_key(program):
                    self.db.execute('DELETE FROM memory_proposals WHERE id=?', (proposal['id'],))

    def memory_targets(self, source, selected):
        signature = curve_key(selected['segments'])
        with self.lock:
            rows = self.db.execute("""SELECT o.*, p.profile_id, p.baseline, p.program AS desired
                FROM memory_observations o LEFT JOIN memory_proposals p
                ON p.source=o.source AND p.memory=o.memory WHERE o.source=? ORDER BY o.memory""", (source,))
            targets = []
            for row in rows:
                current = json.loads(row['program'])
                if row['profile_id'] == selected['id'] and curve_key(json.loads(row['desired'])) == signature:
                    baseline = json.loads(row['baseline'])
                elif row['profile_id'] is None and curve_key(current) == signature:
                    baseline = current
                else:
                    continue
                targets.append(dict(memory=row['memory'], read_at=row['read_at'], program=current, baseline=baseline))
            return targets

    def memory_proposals(self, source):
        with self.lock:
            rows = self.db.execute('SELECT * FROM memory_proposals WHERE source=? ORDER BY memory', (source,))
            return [{**dict(row), 'program': json.loads(row['program']), 'baseline': json.loads(row['baseline'])}
                    for row in rows]

    def discard_memory_proposal(self, source, ident):
        with self.lock, self.db:
            self.db.execute('DELETE FROM memory_proposals WHERE source=? AND id=?', (source, ident))

    def _editor_memory_target(self, source, origin, previous):
        """Keep the original comparison point even if Modbus recovered during editing."""
        if not isinstance(origin, dict) or origin.get('source') != source:
            raise ValueError('Cambió el origen de la memoria. Vuelve a abrirla.')
        slot = integer(origin.get('memory'), 'Memoria', 1, 4)
        reading = self.memory_observations(source).get(slot)
        if not reading:
            raise ValueError('No hay una lectura guardada de esa memoria.')
        pending = next((p for p in self.memory_proposals(source) if p['memory'] == slot), None)
        if origin.get('proposal_id') != (pending and pending['id']) or (
                pending and (not previous or pending['profile_id'] != previous['id'])):
            raise ValueError('Cambió la propuesta pendiente. Vuelve a abrir la memoria.')
        if pending:
            baseline = pending['baseline']
        elif previous:
            baseline = previous['segments']
        else:
            # A device may have an empty slot. It is a valid reference, never a program to load.
            points = origin.get('baseline')
            if not isinstance(points, list) or len(points) != 20 or not all(isinstance(p, dict) for p in points):
                raise ValueError('Lectura de memoria no válida.')
            baseline = [dict(temperature=integer(p.get('temperature'), 'Temperatura', 0, 65535),
                             minutes=integer(p.get('minutes'), 'Tiempo', 0, 65535)) for p in points]
        return dict(memory=slot, program=reading['segments'], baseline=baseline)

    def save_profile(self, data, ident=None, *, creation_id=None, sync=None):
        clean = profile(data)
        if creation_id is not None and (not isinstance(creation_id, str)
                                        or not re.fullmatch('[0-9a-f]{32}', creation_id)):
            raise ValueError('Identificador de la nueva curva no válido.')
        with self.lock, self.db:
            previous = self.get_profile(ident) if ident else None
            if (previous and not sync and 'expected_profile_version' in data
                    and previous['updated_at'] != data['expected_profile_version']):
                raise ValueError('La curva cambió mientras la editabas. Vuelve a abrirla.')
            row_id = ident or creation_id
            stored_names = {row['name'].casefold() for row in self.db.execute('SELECT name FROM profiles WHERE id<>?',
                            (row_id or '',))}
            persisted = previous or (self.db.execute('SELECT name FROM profiles WHERE id=?', (row_id,)).fetchone()
                                     if row_id else None)
            name = clean['name'].casefold()
            if name in stored_names and (not persisted or persisted['name'].casefold() != name):
                raise ProfileNameConflict(clean['name'], stored_names)
            changed = previous and curve_key(previous['segments']) != curve_key(clean['segments'])
            targets = []
            source = None
            if sync:
                source, requested, version = sync
                if previous and (not changed or previous['updated_at'] != version):
                    raise ValueError('La curva cambió mientras la editabas. Vuelve a abrirla.')
                if not previous and persisted:
                    saved = self.get_profile(row_id)
                    if all(saved[key] == value for key, value in clean.items()):
                        return saved
                    raise ValueError('La copia ya se guardó. Vuelve a abrirla desde la biblioteca.')
                candidates = {item['memory']: item for item in self.memory_targets(source, previous)} if previous else {}
                if 'memory_origin' in data:
                    target = self._editor_memory_target(source, data['memory_origin'], previous)
                    candidates[target['memory']] = target
                if not set(requested).issubset(candidates):
                    raise ValueError('Cambiaron las memorias coincidentes. Revisa las opciones de guardado.')
                targets = [candidates[slot] for slot in requested]
            ident = ident or creation_id or uuid.uuid4().hex
            # Use the default favorite for new profiles and keep it when editing.
            self.db.execute('''INSERT INTO profiles (id,name,notes,segments,updated_at) VALUES (?,?,?,?,?) ON CONFLICT(id)
              DO UPDATE SET name=excluded.name,notes=excluded.notes,
              segments=excluded.segments,updated_at=excluded.updated_at''',
              (ident, clean["name"], clean["notes"], json.dumps(clean["segments"]), utcnow()))
            result = self.get_profile(ident)
            if changed or targets:
                proposals = self._replace_memory_proposals(source, result, targets)
                if proposals:
                    result['queued_memory_updates'] = proposals
            return result

    def _replace_memory_proposals(self, source, saved, targets):
        # Called inside the same transaction as the library change.
        self.db.execute('DELETE FROM memory_proposals WHERE profile_id=?', (saved['id'],))
        proposals = []
        for target in targets:
            proposal_id = uuid.uuid4().hex
            self.db.execute('INSERT INTO memory_proposals VALUES (?,?,?,?,?,?,?)',
                (proposal_id, source, target['memory'], saved['id'], saved['name'],
                 json.dumps(target['baseline']), json.dumps(saved['segments'])))
            proposals.append(dict(id=proposal_id, profile_id=saved['id'], memory=target['memory'],
                                  expected=target['program']))
        return proposals

    def set_favorite(self, ident, favorite):
        if type(favorite) is not bool:
            raise ValueError('Indica si la curva es favorita.')
        with self.lock, self.db:
            changed = self.db.execute('UPDATE profiles SET favorite=? WHERE id=?', (favorite, ident))
            if not changed.rowcount:
                raise KeyError('Curva no encontrada.')
        return self.get_profile(ident)

    def delete_profile(self, ident):
        with self.lock, self.db:
            self.get_profile(ident)
            self.db.execute("DELETE FROM profiles WHERE id=?", (ident,))

    def event(self, kind, origin, message, firing=None):
        with self.lock, self.db:
            self.db.execute("INSERT INTO events(firing_id,timestamp,kind,origin,message) VALUES(?,?,?,?,?)",
                            (firing, utcnow(), kind, origin, message))

    def record_available_update(self, version):
        message = f"Nueva versión del panel disponible: {version}."
        with self.lock, self.db:
            self.db.execute("""INSERT INTO events(timestamp,kind,origin,message)
                SELECT ?, 'update_available', 'system', ? WHERE NOT EXISTS (
                    SELECT 1 FROM events WHERE kind='update_available' AND message=?)""",
                            (utcnow(), message, message))

    def events(self, firing=None, *, before=None, after=None):
        with self.lock:
            if firing:
                rows = self.db.execute("SELECT * FROM events WHERE firing_id=? ORDER BY id DESC", (firing,))
            elif before is not None:
                rows = self.db.execute("SELECT * FROM events WHERE id<? ORDER BY id DESC LIMIT 100", (before,))
            elif after is not None:
                rows = self.db.execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT 100", (after,))
            else:
                rows = self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100")
            return [dict(r) for r in rows]

    def _last_allocated_event_id(self):
        row = self.db.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
        return row[0] if row else 0

    def mqtt_event_cursor(self, destination):
        with self.lock:
            row = self.db.execute('SELECT event_id FROM mqtt_event_cursors WHERE destination=?',
                                  (destination,)).fetchone()
            if row:
                return row[0]
            # First setup starts with new activity, as previous versions did.
            cursor = self._last_allocated_event_id()
            with self.db:
                self.db.execute('INSERT INTO mqtt_event_cursors VALUES (?,?)', (destination, cursor))
            return cursor

    def acknowledge_mqtt_event(self, destination, previous, event_id):
        with self.lock, self.db:
            # A concurrent restore can advance the cursor past imported events.
            changed = self.db.execute('''UPDATE mqtt_event_cursors SET event_id=?
                WHERE destination=? AND event_id=? AND event_id<?''',
                (event_id, destination, previous, event_id))
            return changed.rowcount == 1

    def start(self, name, memory, segments, origin, *, mode="simulator"):
        if mode not in ('simulator','physical'):
            raise ValueError('Origen de cocción no válido.')
        ident = uuid.uuid4().hex
        with self.lock, self.db:
            self.db.execute("INSERT INTO firings(id,name,started_at,ended_at,status,memory,snapshot,origin,curve_name) VALUES(?,?,?,?,?,?,?,?,?)",
                            (ident, name, utcnow(), None, "running", memory, json.dumps(segments), origin, name))
            self.db.execute('UPDATE firings SET mode=? WHERE id=?',(mode,ident))
            if self.mqtt_history_enabled:
                self._announce_firing(ident)
        return ident

    def capture_configuration(self, ident, registers):
        data = json.dumps(dict(timestamp=utcnow(), registers=registers), separators=(',', ':'))
        with self.lock, self.db:
            self.db.execute('''INSERT INTO firing_configurations(firing_id,capture) VALUES (?,?)
                ON CONFLICT(firing_id) DO UPDATE SET capture=excluded.capture''', (ident, data))

    @staticmethod
    def _capture(db, ident):
        row = db.execute('SELECT capture FROM firing_configurations WHERE firing_id=?', (ident,)).fetchone()
        return json.loads(row[0]) if row else None

    def finish(self, ident, *, reason="parado"):
        with self.lock, self.db:
            row = self.db.execute('SELECT ended_at FROM firings WHERE id=?', (ident,)).fetchone()
            if row is None or row['ended_at'] is not None:
                return
            stamp = utcnow()
            self.db.execute("UPDATE firings SET ended_at=?,status='ended' WHERE id=?", (stamp, ident))
            self._queue_firing_end(ident, stamp, confirmed=True, reason=reason)

    def record(self, firing, state):
        with self.lock, self.db:
            previous = self.db.execute('SELECT status FROM firings WHERE id=?', (firing,)).fetchone()
            self.db.execute('''INSERT INTO readings(firing_id,timestamp,pv,sv,state,step,minutes,memory)
                               VALUES(?,?,?,?,?,?,?,?)''',
                            (firing, state["timestamp"], state["pv"], state["sv"], state["state"],
                             state["step"], state["minutes"], state["memory"]))
            self.db.execute("UPDATE firings SET status=? WHERE id=?", ("paused" if state["state"] == 2 else "running", firing))
            if self._mqtt_run(firing) and state['state'] in (1, 2):
                base = dict(run_id=firing, timestamp=state['timestamp'], memoria=state['memory'])
                if state['state'] == 2 and previous and previous['status'] != 'paused':
                    self._queue_mqtt('coccion/event', dict(base, tipo='PAUSA'))
                elif state['state'] == 1 and previous and previous['status'] == 'paused':
                    self._queue_mqtt('coccion/event', dict(base, tipo='REANUDACION'))
                self._queue_mqtt('coccion/state', dict(base, pv=state['pv'], sv=state['sv'],
                    segmento=state['step'], estado=state['state'],
                    estado_texto=['PARADO', 'FUNCIONANDO', 'PAUSADO'][state['state']],
                    tiempo_cjd=state['minutes']))

    def _mqtt_run(self, ident):
        return self.db.execute('SELECT 1 FROM mqtt_history_runs WHERE run_id=?', (ident,)).fetchone() is not None

    def _queue_mqtt(self, topic, payload):
        # Invocar dentro de la misma transacción que guarda inicio/lectura/cierre.
        row = self.db.execute('SELECT mode FROM firings WHERE id=?',(payload['run_id'],)).fetchone()
        payload = dict(payload, mode=row['mode'] if row else payload.get('mode','simulator'))
        cursor = self.db.execute('INSERT INTO mqtt_history_outbox(topic,payload) VALUES(?,?)',
                                 (topic, json.dumps(payload, ensure_ascii=False)))
        payload['event_id'] = f"local:{payload['run_id']}:{cursor.lastrowid}"
        self.db.execute('UPDATE mqtt_history_outbox SET payload=? WHERE sequence=?',
                        (json.dumps(payload, ensure_ascii=False), cursor.lastrowid))

    def _announce_firing(self, ident):
        if self._mqtt_run(ident):
            return
        row = self.db.execute('SELECT * FROM firings WHERE id=?', (ident,)).fetchone()
        if row is None:
            return
        self.db.execute('INSERT INTO mqtt_history_runs(run_id) VALUES(?)', (ident,))
        segments = json.loads(row['snapshot'])
        self._queue_mqtt('coccion/event', dict(tipo='INICIO', run_id=ident,
            timestamp=row['started_at'], inicio=row['started_at'], memoria=row['memory'],
            nombre_curva=row['curve_name'] or row['name'], perfil_id=None, csv=None,
            segmentos=[dict(segmento=i+1, temperatura=p['temperature'], tiempo=p['minutes'])
                       for i,p in enumerate(segments)]))

    def _queue_firing_end(self, ident, stamp, *, confirmed, reason):
        if not self._mqtt_run(ident):
            return
        firing = self.db.execute('SELECT memory FROM firings WHERE id=?', (ident,)).fetchone()
        last = self.db.execute('SELECT timestamp FROM readings WHERE firing_id=? ORDER BY id DESC LIMIT 1', (ident,)).fetchone()
        self._queue_mqtt('coccion/event', dict(tipo='FIN', run_id=ident, timestamp=stamp,
            memoria=firing['memory'], motivo=reason, confirmado=confirmed,
            descartada=False, clasificacion='coccion', ultima_lectura=last['timestamp'] if last else None))

    def enable_mqtt_history(self):
        with self.lock, self.db:
            self.mqtt_history_enabled = True
            for row in self.db.execute('SELECT id FROM firings WHERE ended_at IS NULL').fetchall():
                self._announce_firing(row['id'])

    def mqtt_history_batch(self, limit=32):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                'SELECT * FROM mqtt_history_outbox ORDER BY sequence LIMIT ?', (limit,))]

    def mqtt_history_ack(self, sequence):
        with self.lock, self.db:
            self.db.execute('DELETE FROM mqtt_history_outbox WHERE sequence=?', (sequence,))

    def mqtt_history_pending(self):
        with self.lock:
            return self.db.execute('SELECT count(*) FROM mqtt_history_outbox').fetchone()[0]

    def firings(self):
        with self._read_snapshot() as db:
            rows = db.execute('''SELECT f.*, coalesce(r.samples,0) AS samples,
              r.pv_max,r.first_reading,r.last_reading FROM firings f LEFT JOIN
              (SELECT firing_id,count(*) AS samples,max(pv) AS pv_max,
              min(timestamp) AS first_reading,max(timestamp) AS last_reading
              FROM readings GROUP BY firing_id) r ON r.firing_id=f.id ORDER BY f.started_at DESC''').fetchall()
        data = []
        for row in rows:
            item = dict(row)
            item['curve_key'] = curve_key(json.loads(item.pop('snapshot')))
            data.append(item)
        return data

    def update_firing(self, ident, data):
        if not isinstance(data, dict):
            raise ValueError('Se esperaba nombre y observaciones.')
        name, notes = data.get('name'), data.get('notes')
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ValueError('El nombre es obligatorio y admite hasta 120 caracteres.')
        if not isinstance(notes, str) or len(notes) > 4000:
            raise ValueError('Las observaciones admiten hasta 4000 caracteres.')
        with self.lock, self.db:
            if not self.db.execute('SELECT id FROM firings WHERE id=?', (ident,)).fetchone():
                raise KeyError('Cocción no encontrada.')
            self.db.execute('UPDATE firings SET name=?,notes=? WHERE id=?', (name.strip(), notes, ident))
        return {'id': ident, 'name': name.strip(), 'notes': notes}

    def firing_photo(self, ident):
        with self.lock:
            row = self.db.execute('SELECT photo FROM firing_photos WHERE firing_id=?', (ident,)).fetchone()
            if row is None:
                raise KeyError('Esta cocción no tiene foto.')
            return row['photo']

    def change_firing_photo(self, ident, photo):
        with self.lock, self.db:
            row = self.db.execute('SELECT ended_at FROM firings WHERE id=?', (ident,)).fetchone()
            if row is None:
                raise KeyError('Cocción no encontrada.')
            if row['ended_at'] is None:
                raise ValueError('Puedes guardar la foto cuando acabe la cocción.')
            if photo is None:
                self.db.execute('DELETE FROM firing_photos WHERE firing_id=?', (ident,))
            else:
                self.db.execute("""INSERT INTO firing_photos(firing_id,photo) VALUES(?,?)
                    ON CONFLICT(firing_id) DO UPDATE SET photo=excluded.photo""", (ident, photo))

    def delete_firing(self, ident):
        with self.lock:
            with self.db:
                row = self.db.execute('SELECT ended_at FROM firings WHERE id=?', (ident,)).fetchone()
                if row is None:
                    raise KeyError('Cocción no encontrada.')
                if row['ended_at'] is None:
                    raise ValueError('No se puede eliminar una cocción en curso.')
                self.db.execute('DELETE FROM readings WHERE firing_id=?', (ident,))
                self.db.execute('DELETE FROM events WHERE firing_id=?', (ident,))
                self.db.execute('UPDATE start_results SET firing_id=NULL WHERE firing_id=?', (ident,))
                self.db.execute('DELETE FROM mqtt_history_runs WHERE run_id=?', (ident,))
                # Already queued MQTT messages are independent of the local history.
                self.db.execute('DELETE FROM firings WHERE id=?', (ident,))
            with self._closed_charts_lock:
                self._history_generation += 1
                self._closed_charts.pop(ident, None)

    @contextmanager
    def _read_snapshot(self):
        # WAL lets the history read one consistent snapshot while the worker keeps recording.
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=SQLITE_TIMEOUT_SECONDS)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db

    @contextmanager
    def firing_csv_rows(self, ident):
        with self._read_snapshot() as db:
            firing = db.execute("SELECT snapshot FROM firings WHERE id=?", (ident,)).fetchone()
            if firing is None:
                raise KeyError("Cocción no encontrada.")
            times = segment_observed_times(db.execute(
                "SELECT timestamp,memory,step FROM readings WHERE firing_id=? ORDER BY id", (ident,)))
            rows = db.execute(
                "SELECT timestamp,pv,sv,state,step,minutes,memory FROM readings WHERE firing_id=? ORDER BY id", (ident,))
            yield (json.loads(firing["snapshot"]), times, self._capture(db, ident), rows)

    def repeatable_program(self, ident):
        if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{32}', ident):
            raise ValueError("Identificador de cocción no válido.")
        with self.lock:
            row = self.db.execute("SELECT name,ended_at,snapshot FROM firings WHERE id=?", (ident,)).fetchone()
        if row is None:
            raise KeyError("Cocción no encontrada.")
        segments = json.loads(row["snapshot"])
        if row["ended_at"] is None or not segments:
            raise ValueError("Solo se puede repetir una cocción cerrada que conserve su programa.")
        return profile({"name": row["name"], "segments": segments})

    def firing(self, ident, chart=False, *, compact=False):
        with self._closed_charts_lock:
            generation = self._history_generation
        with self._read_snapshot() as db:
            row = db.execute('''SELECT f.*, EXISTS(
                SELECT 1 FROM firing_photos p WHERE p.firing_id=f.id
                ) AS has_photo FROM firings f WHERE id=?''', (ident,)).fetchone()
            if row is None:
                raise KeyError("Cocción no encontrada.")
            cacheable = compact and row['ended_at'] is not None and row['status'] in ('ended', 'interrupted', 'imported')
            cached = None
            if cacheable:
                with self._closed_charts_lock:
                    if generation == self._history_generation:
                        cached = self._closed_charts.get(ident)
                    if cached is not None:
                        self._closed_charts.move_to_end(ident)
            if cached is None:
                all_rows = db.execute('SELECT * FROM readings WHERE firing_id=? ORDER BY id', (ident,)).fetchall()
            events = db.execute('SELECT * FROM events WHERE firing_id=? ORDER BY id DESC', (ident,)).fetchall()
            capture = self._capture(db, ident)
        data = dict(row)
        data["configuration"] = capture
        data['has_photo'] = bool(data['has_photo'])
        data["snapshot"] = json.loads(data["snapshot"])
        data['curve_key'] = curve_key(data['snapshot'])
        data["events"] = [dict(event) for event in events]
        if cached is None:
            origin = datetime.fromisoformat(data['started_at']) if compact else None
            readings, timeline = chart_data(all_rows, reduced=chart or compact, origin=origin)
            cached = {('points' if compact else 'readings'): readings, 'timeline': timeline,
                      'statistics': summarize(all_rows), 'samples': len(all_rows)}
            if cacheable:
                with self._closed_charts_lock:
                    if generation == self._history_generation:
                        self._closed_charts[ident] = cached
                        self._closed_charts.move_to_end(ident)
                        if len(self._closed_charts) > MAX_CLOSED_CHARTS:
                            self._closed_charts.popitem(last=False)
        data.update(cached)
        return data

    def restore_backup(self, path):
        tables = ('profiles', 'simulator_memories', 'memory_observations', 'memory_proposals',
                  'firings', 'firing_photos', 'readings', 'events')
        saved = self.path.with_name(f'cjd.pre-restore-{uuid.uuid4().hex}.sqlite3')
        saved_created = committed = False
        try:
            uri = path.resolve().as_uri() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True, timeout=SQLITE_TIMEOUT_SECONDS)) as source, self.lock:
                source.execute('PRAGMA trusted_schema=OFF')
                source.execute('BEGIN')
                if source.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
                    raise ValueError('La copia debe usar la misma versión del esquema SQLite que el panel.')
                source_tables = {row[0] for row in source.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table'")}
                # Optional extension of schema 6. Older copies preserve local controller profiles.
                if 'firing_configurations' in source_tables:
                    tables += ('firing_configurations',)
                    for raw, in source.execute('SELECT capture FROM firing_configurations'):
                        validate_capture(raw)
                if 'configuration_observations' in source_tables:
                    tables += ('configuration_observations', 'configuration_proposals')
                    for raw, in source.execute('SELECT registers FROM configuration_observations'):
                        full_configuration(raw)
                    for ident, raw, settings in source.execute('SELECT id,baseline,settings FROM configuration_proposals'):
                        if not isinstance(ident, str) or not re.fullmatch(r'[0-9a-f]{32}', ident):
                            raise ValueError('Identificador de ajustes pendientes no válido.')
                        validate_settings(json.loads(settings), full_configuration(raw))
                if 'controller_presets' in source_tables:
                    tables += ('controller_presets',)
                    for raw, in source.execute('SELECT registers FROM controller_presets'):
                        try:
                            regs = json.loads(raw)
                            if not isinstance(regs, dict) or not {'B7', 'C2'} <= regs.keys() or any(
                                    type(v) is not int or not -32768 <= v <= 32767 for v in regs.values()):
                                raise ValueError()
                        except (TypeError, ValueError):
                            raise ValueError('Perfil del programador no válido.') from None
                if any(table not in source_tables for table in tables):
                    raise ValueError('La copia no contiene todas las tablas del panel.')
                if source.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                    raise ValueError('La copia SQLite contiene errores.')
                for table in tables:
                    expected = {row[1] for row in self.db.execute(f'PRAGMA table_info({table})')}
                    actual = {row[1] for row in source.execute(f'PRAGMA table_info({table})')}
                    if expected != actual:
                        raise ValueError('La estructura de la copia no coincide con la base del panel.')

                for table in ('profiles', 'firings', 'memory_proposals'):
                    if any(not isinstance(ident, str) or not re.fullmatch(r'[0-9a-f]{32}', ident)
                           for (ident,) in source.execute(f'SELECT id FROM {table}')):
                        raise ValueError('La copia contiene identificadores no válidos.')
                simulator_rows = []
                for memory, raw in source.execute('SELECT memory,segments FROM simulator_memories'):
                    try:
                        integer(memory, "Memoria", 1, 4)
                        segments = memory_pairs(json.loads(raw))
                    except (ValueError, TypeError, RecursionError):
                        raise ValueError('La copia contiene una memoria del simulador no válida.') from None
                    simulator_rows.append((memory, json.dumps(segments)))

                # Copy data into the existing schema so a file cannot install schema objects.
                saved.touch(mode=0o600, exist_ok=False)
                saved_created = True
                self.backup(saved)
                with self.db:
                    # Do not replay old mobile alerts from either database.
                    self.db.execute('DELETE FROM start_results')
                    self.db.execute('DELETE FROM configuration_proposals')
                    self.db.execute('DELETE FROM configuration_observations')
                    self.db.execute('DELETE FROM offline_update_stop')
                    for table in reversed(tables):
                        self.db.execute(f'DELETE FROM {table}')
                    for table in tables:
                        if table == 'simulator_memories':
                            self.db.executemany('INSERT INTO simulator_memories(memory,segments) VALUES (?,?)',
                                                simulator_rows)
                            continue
                        names = [row[1] for row in self.db.execute(f'PRAGMA table_info({table})')]
                        fields = ','.join(f'"{name}"' for name in names)
                        placeholders = ','.join('?' for _ in names)
                        rows = source.execute(f'SELECT {fields} FROM {table}')
                        self.db.executemany(f'INSERT INTO {table} ({fields}) VALUES ({placeholders})', rows)
                    self.db.execute("""
                        UPDATE firings SET status='interrupted',
                        ended_at=COALESCE((SELECT MAX(timestamp) FROM readings WHERE firing_id=firings.id), started_at)
                        WHERE ended_at IS NULL
                    """)
                    # The restore imports historical data, not the other installation's MQTT state.
                    self.db.execute('UPDATE mqtt_event_cursors SET event_id=?', (self._last_allocated_event_id(),))
                    self.db.execute(
                        "INSERT INTO events(timestamp,kind,origin,message) VALUES (?,?,?,?)",
                        (utcnow(), 'backup_restored', 'system', 'Copia de seguridad SQLite restaurada.'))
                committed = True
                with self._closed_charts_lock:
                    self._closed_charts.clear()
                    self._history_generation += 1
        except sqlite3.DatabaseError as error:
            raise ValueError('No se pudo restaurar una copia SQLite válida del panel.') from error
        finally:
            if saved_created and not committed:
                try:
                    saved.unlink(missing_ok=True)
                except OSError:
                    logger.exception('No se pudo limpiar la copia previa de una restauración fallida.')
        return saved.name

    def backup(self, destination):
        with self.lock:
            with closing(sqlite3.connect(destination)) as target:
                self.db.backup(target)

    def close(self):
        with self.lock:
            self.db.close()
