"""Único propietario Modbus: sondeo, cola de órdenes y confirmación por relectura."""
from collections import deque
from concurrent.futures import Future
import copy
from datetime import datetime, timezone
from itertools import takewhile
import json
import os
from pathlib import Path
import queue
import threading
import time
import uuid
from .auth import PROTECTED_ACTIONS
from .analysis import chart_items, curve_key, grouped_chart_indices
from .controller_settings import LIMITS, DIGITS, validate_settings, ordered_changes, parse_configuration_csv
from .model import integer, profile, utcnow
from .modbus import CommunicationError, MEMORIES


PROBE_INTERVAL_SECONDS = 2
USB_PROMPT_SECONDS = 60
MAX_LIVE_MINUTES = 13 * 60
READING_GAP_SECONDS = 5


class Worker:
    def __init__(self, adapter, store, interval=1, *, adapter_factory=None, settings_path=None,
                 serial_ports=None, selected_port=None, default_port=None, probe_factory=None, dedicated=False):
        self.adapter, self.store, self.interval = adapter, store, interval
        self.adapter_factory = adapter_factory
        self.dedicated = dedicated
        self.serial_ports = serial_ports
        self.selected_port = selected_port
        self.default_port = default_port
        self.settings_path = Path(settings_path) if settings_path else None
        self.mode = getattr(adapter, 'mode', 'simulator')
        self.generation = 0
        self.configuration_reads = {}
        self.action_permit = None
        self.command_adapter_epoch = None
        self.queue = queue.Queue(maxsize=32)
        self.stop_event = threading.Event()
        self.update_until = 0
        self.lock = threading.RLock()
        # Serialize schedule persistence before taking the state lock.
        self._schedule_lock = threading.Lock()
        self.state = {"online": False, "mode": self.mode, "error": "Conectando con el programador…"}
        self.memories = {}
        self.next_memory_observation = 0
        self.power = None
        self._schedules = store.recover_starts(time.time())
        self.recent = deque(maxlen=600)
        self.live_samples = deque(maxlen=MAX_LIVE_MINUTES * 60 + 1)
        self.live_group = 0
        self.segment_run_seconds = {}
        self.final_minute_since = None
        self.completed_memory = None
        self.completed_firing = None
        self.completed_firing_id = None
        self.active = None
        self.active_program = None
        self.command_origin = "app"
        self.command_deadline = None
        self.command_guard = None
        self.previous = None
        self.last_success = None
        self.last_sample_time = None
        self.offline_reported = False
        self.freshness_limit = max(10, interval * 3 + getattr(adapter, 'timeout', .8) * 10 + 6)
        self.thread = threading.Thread(target=self._run, name="modbus-worker", daemon=True)
        self._probe_factory = probe_factory
        self._connection_probe = None
        self._next_probe_at = 0
        self._connection_prompt = None
        self._pending_usb_switch = None
        self._prompt_declined = False
        self._physical_started_at = None
        self._physical_confirmed = False
        self._last_usb_diagnosis = None
        self._usb_removed = False
        self._usb_was_present = False
        self._stop_observed_at = None
        self._offline_offer = None
        self._initial_offer = None
        self._physical_seen = self.store.has_physical_reference()
        if self.mode == 'physical':
            if self._physical_seen:
                # Preserve evidence from earlier versions even if a backup is restored later.
                self.store.mark_physical_seen()
            stamp = self.store.offline_stop(self._memory_source())
            if stamp:
                # Restarting the server never restores a live Modbus state or a user's consent.
                self._offline_offer = {'id': uuid.uuid4().hex, 'stopped_at': stamp}

    def offline_update_offer(self):
        with self.lock:
            if (self.mode != 'physical' or not self.offline_reported
                    or not self.thread.is_alive() or self.stop_event.is_set() or self.state['online']
                    or self.state.get('state', 0) != 0 or self.active is not None
                    or self.completed_firing is not None or self._schedules
                    or time.monotonic() < self.update_until or not self.store.update_clear()):
                self._initial_offer = None
                return None
            if self._offline_offer:
                return self._offline_offer.copy()
            port = getattr(self.adapter, 'port', None)
            if (self._physical_seen or self.store.has_physical_reference()
                    or getattr(self.adapter, 'connection_issue', None) != 'usb_missing'
                    or not port or not Path(port).is_absolute() or Path(port).exists()):
                self._initial_offer = None
                return None
            if not self._initial_offer:
                self._initial_offer = {'id': uuid.uuid4().hex, 'kind': 'unconnected'}
            return self._initial_offer.copy()

    def check_update(self, offline_id=None):
        if offline_id is not None:
            offer = self.offline_update_offer()
            if not offer or offer['id'] != offline_id:
                raise ValueError('Ha cambiado el estado del horno. Vuelve a buscar la actualización.')
        elif not self.snapshot(compact=True)['update_idle'] or not self.store.update_clear():
            raise ValueError('El programador debe estar parado y comunicado, sin una cocción programada.')

    def _invalidate_stop(self):
        self._stop_observed_at = None
        self._initial_offer = None
        if self._offline_offer is not None:
            self.store.remember_offline_stop(self._memory_source(), None)
            self._offline_offer = None

    def _schedule_origin(self):
        port = (getattr(self.adapter, 'port', None) or self.selected_port or self.default_port
                if self.mode == 'physical' else None)
        return self.mode, port

    def _memory_source(self):
        return json.dumps(self._schedule_origin(), separators=(',', ':'))

    def _memory_updates_allowed(self, state):
        return (state['online'] and state.get('state') == 0 and not self.active
                and self.scheduled is None and self.completed_firing is None
                and time.monotonic() >= self.update_until)

    def profile_memory_targets(self, ident):
        with self.lock:
            state = self.snapshot(compact=True)
            source = self._memory_source()
            available = self._memory_updates_allowed(state)
        selected = self.store.get_profile(ident)
        return dict(version=selected['updated_at'], generation=state['mode_generation'],
                    available=available, online=state['online'],
                    targets=self.store.memory_targets(source, selected))

    @property
    def scheduled(self):
        with self.lock:
            return self._schedules.get(self._schedule_origin())

    def _save_schedule(self, value, previous):
        origin = value['origin']
        with self._schedule_lock:
            with self.lock:
                now = time.time()
                if (self._schedule_origin() != origin or self._schedules.get(origin) is not previous
                        or (previous is not None and previous['timestamp'] <= now)):
                    raise ValueError('La programación ha cambiado o ya llegó su hora de inicio.')
                if value['timestamp'] <= now:
                    raise ValueError("Elige una fecha y hora futura.")
            self.store.save_start(origin, value)
            with self.lock:
                self._schedules[origin] = value

    @staticmethod
    def _schedule_summary(schedule, *, include_program=False):
        result = {key: schedule[key] for key in ('id', 'start_at', 'memory', 'source')}
        if schedule.get('needs_confirmation'):
            result['needs_confirmation'] = True
        if library := schedule.get('library'):
            result['profile_name'] = library['name']
            if include_program:
                result['program'] = copy.deepcopy(library['segments'])
        return result

    def start(self):
        if self.mode == 'physical':
            self._physical_started_at = time.monotonic()
        self.thread.start()

    def submit(self, operation, payload=None, *, origin="app", deadline=None, guard=None):
        if operation == 'apply_configuration' and deadline is None:
            deadline = time.monotonic() + 10
        future = Future()
        with self.lock:
            if self.stop_event.is_set():
                raise ValueError('Servicio detenido; no se admiten órdenes.')
            try:
                self.queue.put_nowait((operation, payload or {}, future, origin, deadline, guard, self.generation))
            except queue.Full:
                raise ValueError("Hay demasiadas órdenes pendientes.")
        return future

    def live_readings(self, minutes):
        if not 1 <= minutes <= MAX_LIVE_MINUTES:
            raise ValueError("Elige un intervalo de 1 minuto a 13 horas de lecturas.")
        with self.lock:
            end = int(time.time())
            origin = end - minutes * 60
            recent = takewhile(lambda sample: sample['second'] >= origin, reversed(self.live_samples))
            samples = [sample for sample in recent if sample['second'] <= end]
            generation = self.generation
        samples.reverse()
        offsets = [sample['second'] - origin for sample in samples]
        indices = grouped_chart_indices(samples, offsets)
        # Keep the samples on either side of gaps when the chart is reduced.
        gaps = [i for i in range(1, len(samples)) if samples[i - 1]['group'] != samples[i]['group']]
        for i in chart_items(gaps, reduced=True):
            indices.update((i - 1, i))
        return {"mode_generation": generation, "points": [
            [offsets[i], samples[i]['pv'], samples[i]['sv'], samples[i]['group']]
            for i in sorted(indices)
        ]}

    def snapshot(self, *, compact=False, include_recent=True):
        with self.lock:
            origin = self._schedule_origin()
            scheduled = self._schedules.get(origin)
            age = None if self.last_success is None else max(0, time.monotonic()-self.last_success)
            result = copy.deepcopy({**self.state, "memories": self.memories,
                                    "active_firing": self.active,
                                    "completed_memory": self.completed_memory,
                                    "completed_firing_id": self.completed_firing_id,
                                    "finish_pending": self.completed_firing is not None})
            if not compact:
                if include_recent:
                    result["recent"] = copy.deepcopy(list(self.recent))
                result.update(active_program=copy.deepcopy(self.active_program),
                              completed_firing=copy.deepcopy(self.completed_firing),
                              segment_run_seconds=copy.deepcopy(self.segment_run_seconds),
                              connection_prompt=copy.deepcopy(
                                  self._connection_prompt if self._can_show_connection_prompt() else None))
            status = 'online' if result['online'] else 'offline' if self.offline_reported else 'connecting'
            if result['online'] and (not self.thread.is_alive() or age is None or age > self.freshness_limit):
                result.update(online=False, error='Sin lecturas recientes confirmadas; control bloqueado.')
                status = 'stale'
            result.update(server_power=copy.deepcopy(self.power), communication_status=status, last_success_age_seconds=age,
                          freshness_limit_seconds=self.freshness_limit, physical_usb_supported=self.adapter_factory is not None or self.mode=='physical',
                          dedicated_oven=self.dedicated,
                          simulator_enabled=self.mode == 'simulator', mode_generation=self.generation,
                          scheduled_start=scheduled and self._schedule_summary(scheduled, include_program=not compact),
                          port=getattr(self.adapter, 'port', None),
                          configured_port=self.selected_port or self.default_port,
                          serial_ports=[])
            pending = time.monotonic() < self.update_until
            result.update(update_pending=pending, update_idle=(
                result['online'] and result.get('state') == 0 and self.active is None and self.completed_firing is None
                and not self._schedules and not pending
            ))
            if not compact:
                source = self._memory_source()
                physical = self.mode == 'physical'
                result['memory_source'] = source
                result['memory_updates_available'] = self._memory_updates_allowed(result)
                result['inactive_scheduled_starts'] = [self._schedule_summary(schedule)
                    for key, schedule in self._schedules.items() if key != origin]
        if not compact:
            result['serial_ports'] = self.serial_ports() if self.serial_ports else []
            result['memory_proposals'] = self.store.memory_proposals(source)
            if physical:
                result['configuration_pending'] = self.store.configuration_notice(source)
                if not result['online']:
                    result['last_memory_reads'] = self.store.memory_observations(source)
        return result

    def _run(self):
        next_poll = 0
        try:
            while not self.stop_event.is_set():
                if time.monotonic() >= next_poll:
                    try:
                        self._poll(refresh_memories=False)
                    except Exception as exc:
                        self._offline(exc)
                    interval = min(self.interval, 0.25) if self.mode == "simulator" else self.interval
                    next_poll = time.monotonic() + interval
                if self.stop_event.is_set():
                    break
                self._start_if_due()
                try:
                    operation, data, future, origin, deadline, guard, generation = self.queue.get(timeout=0.05)
                except queue.Empty:
                    self._check_connection_prompt()
                    continue
                try:
                    if not future.set_running_or_notify_cancel():
                        continue
                    if self.stop_event.is_set():
                        future.set_exception(RuntimeError("Servicio detenido."))
                        break
                    try:
                        if generation != self.generation and operation != 'read':
                            raise ValueError('Orden cancelada: se cambió el origen de comunicación.')
                        if deadline is not None and time.monotonic() > deadline:
                            raise ValueError('command_expired: la orden caducó en cola.')
                        if guard is not None and not guard():
                            raise ValueError('Orden cancelada: la conexión MQTT cambió antes de ejecutar.')
                        self.command_origin, self.command_deadline, self.command_guard = origin, deadline, guard
                        result = self._execute(operation, data, origin=origin, deadline=deadline, guard=guard)
                        future.set_result(result)
                    except Exception as exc:
                        if isinstance(exc, OSError):
                            exc = CommunicationError(f'Error de E/S RTU: {exc}')
                        self.store.event("command_error", origin, f"{operation}: {exc}", self.active)
                        if isinstance(exc, (CommunicationError, OSError)):
                            self._offline(exc)
                        future.set_exception(exc)
                    finally:
                        self.command_origin, self.command_deadline, self.command_guard = 'app', None, None
                        self.command_adapter_epoch = None
                    if operation not in ('read_configuration', 'save_configuration', 'delete_configuration',
                                          'queue_configuration', 'discard_configuration',
                                          'export_configuration', 'import_configuration'):
                        next_poll = 0
                finally:
                    self.queue.task_done()
        finally:
            with self.lock:
                self.stop_event.set()
            try:
                try:
                    self._close_connection_probe()
                finally:
                    self.adapter.close()
            finally:
                while True:
                    try:
                        _, _, future, _, _, _, _ = self.queue.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        if future.set_running_or_notify_cancel():
                            future.set_exception(RuntimeError("Servicio detenido."))
                    finally:
                        self.queue.task_done()

    def _offline(self, exc):
        with self.lock:
            was_online = self.state.get("online")
            self.state = {**self.state, "online": False, "error": str(exc)}
            if self.mode == 'physical':
                if not isinstance(exc, (CommunicationError, OSError)):
                    self._invalidate_stop()
                elif (was_online and self._stop_observed_at and self.state.get('state') == 0
                      and self.active is None and self.completed_firing is None):
                    self.store.remember_offline_stop(self._memory_source(), self._stop_observed_at)
                    self._offline_offer = {'id': uuid.uuid4().hex, 'stopped_at': self._stop_observed_at}
                for reading in self.configuration_reads.values():
                    reading['epoch'] = None
                issue = getattr(self.adapter, 'connection_issue', None) or 'invalid_response'
                # Reopening the USB port does not change the outcome of the last read.
                if issue != 'settling':
                    self.state['modbus_diagnosis'] = {'reason': issue, 'detail': str(exc)}
                    if not self._physical_confirmed:
                        self._last_usb_diagnosis = issue
            report = was_online or not self.offline_reported
            self.offline_reported = True
            active = self.active
        if report:
            self.store.event("offline", "observed", str(exc), active)

    def _can_show_connection_prompt(self):
        if self.dedicated:
            return False
        if self.active or self.completed_firing is not None or self.scheduled is not None or time.monotonic() < self.update_until:
            return False
        if self.mode == 'simulator':
            return self.state.get('online') and self.state.get('state') == 0
        return not self._physical_confirmed and self.state.get('state') not in (1, 2)

    def _set_connection_prompt(self, kind=None, port=None, reason=None):
        with self.lock:
            if kind is None:
                self._connection_prompt = None
                return
            previous = self._connection_prompt
            ident = (previous['id'] if previous and (previous['kind'], previous['port']) == (kind, port)
                     else uuid.uuid4().hex)
            self._connection_prompt = {'id': ident, 'kind': kind, 'port': port, 'reason': reason}

    def _usb_present(self, port):
        if not port or not self.serial_ports:
            return False
        target = os.path.realpath(port)
        return any(os.path.realpath(candidate) == target for candidate in self.serial_ports())

    def _close_connection_probe(self):
        if self._connection_probe is not None:
            probe, self._connection_probe = self._connection_probe, None
            probe.close()

    def _physical_probe_response(self, port):
        if not self._usb_present(port):
            self._close_connection_probe()
            return 'usb_missing'
        if self._connection_probe is None:
            self._connection_probe = self._probe_factory(port)
        return self._connection_probe.probe_response()

    def _check_connection_prompt(self):
        now = time.monotonic()
        if self._probe_factory is None or now < self._next_probe_at:
            return
        self._next_probe_at = now + PROBE_INTERVAL_SECONDS
        if not self._can_show_connection_prompt():
            self._close_connection_probe()
            self._pending_usb_switch = None
            self._set_connection_prompt()
            return
        if self.mode == 'simulator':
            port = self.selected_port or self.default_port
            try:
                reason = self._physical_probe_response(port)
            except (CommunicationError, OSError):
                reason = 'port_unavailable'
                self._close_connection_probe()
            if reason not in (None, 'settling'):
                self._prompt_declined = False
            if reason is None and not self._prompt_declined:
                self._set_connection_prompt('physical_available', port)
            else:
                self._set_connection_prompt()
            return

        port = getattr(self.adapter, 'port', None) or self.selected_port or self.default_port
        present = self._usb_present(port)
        if self._usb_was_present and not present:
            self._usb_removed = True
            self._last_usb_diagnosis = None
            self._pending_usb_switch = None
            self._set_connection_prompt()
        elif present:
            self._usb_removed = False
        self._usb_was_present = present
        if self._pending_usb_switch is not None and present:
            if self.adapter.connection_attempt != self._pending_usb_switch:
                self._pending_usb_switch = None
                try:
                    self._execute('set_mode', {'mode': 'simulator'})
                except (ValueError, OSError, CommunicationError) as exc:
                    self.store.event('command_error', 'app', f'No se pudo cambiar a simulador: {exc}', self.active)
            return
        if self._physical_started_at is None or now - self._physical_started_at < USB_PROMPT_SECONDS:
            return
        if not self._prompt_declined and not self._usb_removed:
            if not present:
                self._set_connection_prompt('physical_unavailable', port, 'usb_missing')
            elif self._last_usb_diagnosis not in (None, 'usb_missing'):
                self._set_connection_prompt('physical_unavailable', port, self._last_usb_diagnosis)
            else:
                self._set_connection_prompt()

    def _respond_connection_prompt(self, data):
        action = data.get('action')
        if action not in ('keep', 'switch'):
            raise ValueError('Respuesta de conexión no válida.')
        prompt = self._connection_prompt
        if not prompt or prompt['id'] != data.get('prompt_id') or not self._can_show_connection_prompt():
            raise ValueError('El estado de la conexión ha cambiado. Este aviso ya no está disponible.')
        if action == 'keep':
            self._prompt_declined = True
            self._pending_usb_switch = None
            self._set_connection_prompt()
            message = ('Se mantiene el simulador.' if self.mode == 'simulator'
                       else 'El panel sigue esperando respuesta del programador.')
            return {'message': message, 'state': self.snapshot()}
        if prompt['kind'] == 'physical_available':
            try:
                reason = self._physical_probe_response(prompt['port'])
            except (CommunicationError, OSError):
                reason = 'port_unavailable'
                self._close_connection_probe()
            if reason is not None:
                self._set_connection_prompt()
                raise ValueError('El programador ya no confirma la comunicación. Se mantiene el simulador.')
            return self._execute('set_mode', {'mode': 'physical', 'port': prompt['port']})
        if self._usb_present(prompt['port']):
            attempt = getattr(self.adapter, 'connection_attempt', None)
            if self._pending_usb_switch is not None:
                return {'message': 'Esperando una nueva comprobación del programador.', 'state': self.snapshot()}
            try:
                self._poll(refresh_memories=False)
            except (CommunicationError, OSError) as exc:
                self._offline(exc)
                if attempt is not None and self.adapter.connection_attempt == attempt:
                    with self.lock:
                        self._pending_usb_switch = attempt
                        self._connection_prompt = {**prompt, 'checking': True}
                    return {'message': 'Esperando una nueva comprobación del programador.', 'state': self.snapshot()}
            else:
                raise ValueError('El programador vuelve a responder. Se mantiene el modo USB.')
        elif self._usb_was_present:
            self._usb_removed = True
            self._set_connection_prompt()
            raise ValueError('Se ha retirado el adaptador. Se mantiene el modo USB.')
        return self._execute('set_mode', {'mode': 'simulator'})

    def _memory(self, memory):
        values = self.adapter.read(MEMORIES[memory], 40)
        return [{"temperature": values[i], "minutes": values[i+1]} for i in range(0, 40, 2)]

    def _completed_after_reset(self, previous, current, now):
        """Recognize physical controllers that go straight from their last segment to STOP at T1."""
        last_step = max((i for i, segment in enumerate(self.active_program[:-1], 1)
                         if segment["minutes"] > 0), default=0)
        if not last_step:
            return False
        planned = self.active_program[last_step - 1]["minutes"]
        continuous = (previous.get("online") and self.last_success is not None
                      and 0 <= now - self.last_success <= READING_GAP_SECONDS
                      and previous.get("memory") == current["memory"]
                      and previous.get("state") == 1)
        if current["state"] == 0:
            return (continuous and current["step"] == 1 and current["minutes"] == 0
                    and previous["step"] == last_step and (
                        previous["minutes"] >= planned
                        or (previous["minutes"] == planned - 1 and self.final_minute_since is not None
                            and now - self.final_minute_since >= 60 - READING_GAP_SECONDS)))

        if (not continuous or current["state"] != 1 or current["step"] != last_step
                or current["minutes"] != planned - 1):
            self.final_minute_since = None
        elif previous["step"] != last_step or previous["minutes"] < current["minutes"]:
            # Measure from the observed counter advance. Time spent in preparation
            # before the counter reaches this minute does not count towards it.
            self.final_minute_since = now
        return False

    def _poll(self, origin="observed", name=None, *, refresh_memories=True, manual_stop=False):
        v = self.adapter.read(0xC9, 6)
        # A partial response cannot establish that the previous stop still applies.
        with self.lock:
            self._invalidate_stop()
            if self.mode == 'physical' and not self._physical_seen:
                self.store.mark_physical_seen()
                self._physical_seen = True
        memory = self.adapter.read(0xA0)[0]
        cyc = self.adapter.read(0xA1)[0]
        dp = self.adapter.read(0xA3)[0]
        if v[1] not in (0, 1, 2) or not 1 <= v[0] <= 20 or memory not in MEMORIES or dp != 0:
            raise CommunicationError("Estado, segmento, memoria o dP no compatibles; se bloquea el control.")
        s = {"online": True, "mode": self.mode, "timestamp": utcnow(), "pv": v[4], "sv": v[5],
             "step": v[0], "state": v[1], "minutes": v[3], "memory": memory, "cyc": cyc, "dp": dp, "error": None}
        memories = self.memories.copy()
        # CLOCK_MONOTONIC can exclude time in suspend. Recheck all memories after a long gap.
        gap = self.last_sample_time is not None and time.time() - self.last_sample_time > self.freshness_limit
        reconnected = not self.state.get("online") or gap
        observe_idle = s['state'] == 0 and self.scheduled is None and time.monotonic() >= self.next_memory_observation
        if refresh_memories or reconnected or observe_idle:
            to_read = MEMORIES
        elif memory != self.state.get("memory") or (s["state"] in (1, 2) and not self.active):
            to_read = (memory,)
        else:
            to_read = ()
        if to_read:
            memories.update((i, self._memory(i)) for i in to_read)
            # Confirmar el estado y la selección tras leer las curvas.
            latest = self.adapter.read(0xC9, 6)
            latest_memory = self.adapter.read(0xA0)[0]
            latest_dp = self.adapter.read(0xA3)[0]
            if (latest[1] not in (0, 1, 2) or not 1 <= latest[0] <= 20
                    or latest_memory != memory or latest_dp != 0):
                raise CommunicationError('Estado o memoria cambiaron durante la sincronización; esperando nueva lectura.')
            s.update(timestamp=utcnow(), pv=latest[4], sv=latest[5], step=latest[0],
                     state=latest[1], minutes=latest[3])
        capture_id = None
        if not self.state.get("online"):
            # A complete read after the deadline cannot establish availability at the scheduled time.
            self._cancel_due_start_without_communication()
            self.store.event("online", "observed", "Comunicación y cuatro memorias sincronizadas.", self.active)
        with self.lock:
            if to_read:
                self.store.observe_memories(self._memory_source(), {i: memories[i] for i in to_read},
                                            s['timestamp'], reconnected=reconnected)
                if to_read is MEMORIES:
                    self.next_memory_observation = time.monotonic() + 20
            if self.completed_memory is not None and (
                    self.memories.get(self.completed_memory) != memories.get(self.completed_memory)):
                self.completed_memory = None
            if reconnected and self.mode == 'physical' and self.active and s['state'] in (1, 2):
                previous = self.state
                if (memory != previous['memory'] or memories[memory] != self.active_program or
                        (s['step'], s['minutes']) < (previous['step'], previous['minutes'])):
                    self.store.interrupt(self.active,
                        f"Posible reinicio o cambio de programa tras perder Modbus. "
                        f"Memoria {previous['memory']} T{previous['step']} ({previous['minutes']} min) → "
                        f"memoria {memory} T{s['step']} ({s['minutes']} min). Se abre un registro separado.")
                    self.active = self.active_program = None
                else:
                    self.store.event('connection_gap', 'observed',
                        'Lecturas recuperadas tras perder Modbus. La continuidad durante el intervalo no está confirmada.', self.active)
            if s["state"] in (1, 2) and not self.active:
                self.segment_run_seconds.clear()
                self.final_minute_since = None
                self.completed_memory = None
                self.completed_firing = None
                self.completed_firing_id = None
                self.active = self.store.start(name or f"Memoria {memory}", memory, memories[memory], origin, mode=self.mode)
                capture_id = self.active
                self.active_program = copy.deepcopy(memories[memory])
                self.store.event("started", origin, "Cocción observada y registrada.", self.active)
            now = time.monotonic()
            completion = None
            if self.active:
                previous = self.state
                seconds = self.segment_run_seconds.setdefault(memory, {})
                if s["state"] == 1:
                    seconds.setdefault(s["step"], 0)
                if (previous.get("online") and self.last_success is not None
                    and previous.get("state") == 1 and s["state"] in (0, 1)
                    and previous["memory"] == memory):
                    elapsed = now - self.last_success
                    if 0 < elapsed <= READING_GAP_SECONDS:
                        # The next confirmed sample closes the previously observed running interval.
                        step = previous["step"]
                        seconds[step] = seconds.get(step, 0) + elapsed
                self.store.record(self.active, s)
                reset_at_end = self.mode == "physical" and self._completed_after_reset(previous, s, now)
                if s["state"] == 0 and not manual_stop and previous.get("memory") == memory:
                    completed = getattr(self.adapter, "program_completed", None)
                    if s["step"] == 20 or reset_at_end or (completed and completed(
                            sum(segment["minutes"] for segment in self.active_program))):
                        completion = {"id": self.active, "memory": memory, "program": self.active_program}
            if self.previous is not None and s["state"] != self.previous:
                label = 'FINALIZADO' if completion else ['PARADO', 'FUNCIONANDO', 'PAUSADO'][s['state']]
                self.store.event("state", origin, f"Estado confirmado: {label}", self.active)
            if self.active and s["state"] == 0:
                self.store.finish(self.active, reason='finalizado' if completion else 'parado')
                if completion is not None:
                    self.completed_firing_id = completion['id']
                    self.completed_memory = memory
                    self.completed_firing = completion
                self.active = None
                self.active_program = None
                self.final_minute_since = None
            self.previous = s["state"]
            self.state, self.memories = s, memories
            if self.mode == 'physical':
                if s['state'] == 0:
                    self._stop_observed_at = s['timestamp']
                self._physical_confirmed = True
                self._connection_prompt = None
                self._pending_usb_switch = None
            second = int(time.time())
            if self.live_samples and second < self.live_samples[-1]['second']:
                self.live_samples.clear()
            if not self.live_samples or reconnected or now - self.last_success > 5:
                self.live_group += 1
            sample = {'second': second, 'pv': s['pv'], 'sv': s['sv'], 'group': self.live_group}
            if self.live_samples and self.live_samples[-1]['second'] == second:
                self.live_samples[-1] = sample
            else:
                self.live_samples.append(sample)
            self.last_success = now
            self.last_sample_time = time.time()
            self.offline_reported = False
            self.recent.append(s)
        # Once per observed firing, after recording its first sample and outside the state lock.
        if capture_id:
            try:
                registers = self._configuration_block()
                if registers.get('A0') != memory:
                    raise CommunicationError('La memoria cambió durante la captura.')
            except CommunicationError:
                self.store.event('configuration_missing', 'system',
                                 'No se pudo leer la configuración al detectar la cocción.', capture_id)
            else:
                self.store.capture_configuration(capture_id, registers)
                self._observe_configuration(registers, utcnow())
        elif (reconnected and self.mode == 'physical' and not self._schedules
              and not self.active and self.store.configuration_notice(self._memory_source())):
            # Compare once on reconnection. This never grants a write token.
            try:
                self._observe_configuration(self._configuration_block(), utcnow())
            except CommunicationError:
                self.store.event('configuration_missing', 'system',
                                 'No se pudieron comparar los ajustes pendientes. Abre Configuración.')
        return s

    def _consume_start(self, schedule, result):
        origin = schedule['origin']
        with self._schedule_lock:
            with self.lock:
                current = self._schedules.get(origin)
                if current is None or current['id'] != schedule['id']:
                    return False
            self.store.consume_start(schedule, result)
            with self.lock:
                self._schedules.pop(origin, None)
        return True

    def _cancel_start(self, reason, result, *, expected_id=None, only_due=False):
        with self.lock:
            scheduled = self.scheduled
            if expected_id is not None and (scheduled is None or scheduled['id'] != expected_id):
                raise ValueError('La programación ha cambiado. Consulta la hora actual antes de cancelarla.')
            if scheduled is None or (only_due and scheduled['timestamp'] > time.time()):
                return
        if self._consume_start(scheduled, result):
            self.store.event("schedule_cancelled", "system", reason)
        elif expected_id is not None:
            raise ValueError('La programación ha cambiado. Consulta la hora actual antes de cancelarla.')

    def _cancel_due_start_without_communication(self):
        self._cancel_start("Cancelada la próxima cocción: no se confirmó la comunicación Modbus a la hora programada.",
                           "no_modbus", only_due=True)

    def _expire_inactive_schedules(self):
        with self.lock:
            now, current = time.time(), self._schedule_origin()
            expired = [schedule for origin, schedule in self._schedules.items()
                       if origin != current and schedule['timestamp'] <= now]
        for schedule in expired:
            if self._consume_start(schedule, 'inactive'):
                self.store.event('schedule_cancelled', 'system',
                                 f"Venció la cocción programada en {schedule['source']}: el origen estaba inactivo.")

    def _start_if_due(self):
        self._expire_inactive_schedules()
        with self.lock:
            scheduled = self.scheduled
            if scheduled is None or self.stop_event.is_set():
                return
            remaining = scheduled['timestamp'] - time.time()
            memory_changed = self.memories.get(scheduled['memory']) != scheduled['segments']
            reason = None
            if not self.state.get('online'):
                if remaining > 0:
                    return
                result = 'no_modbus'
                reason = "Cancelada la próxima cocción: no se confirmó la comunicación Modbus a la hora programada."
            elif self.state.get('state') != 0 or self._schedule_origin() != scheduled['origin'] or memory_changed:
                result = 'memory_changed' if memory_changed else 'state_changed'
                reason = "Cancelada la próxima cocción: cambió el estado, la conexión o el programa."
            elif remaining > 0:
                return
            elif scheduled.get('needs_confirmation'):
                result = 'not_confirmed'
                reason = 'Inicio vencido sin confirmar tras reiniciar el servidor.'
            elif remaining < -30:
                result = 'expired'
                reason = "Cancelada la próxima cocción: pasó la hora programada."
            else:
                result = 'attempting'
            deadline = time.monotonic() + 30 + remaining
        if not self._consume_start(scheduled, result):
            return
        if reason is not None:
            self.store.event('schedule_cancelled', 'system', reason)
            return
        self.command_deadline = deadline
        try:
            self._execute("run", {"memory": scheduled["memory"]}, deadline=self.command_deadline,
                          scheduled=scheduled)
        except Exception as exc:
            self.store.complete_start(scheduled['id'], None)
            self.store.event("schedule_error", "system", f"Inicio programado: {exc}", self.active)
            if isinstance(exc, (CommunicationError, OSError)):
                self._offline(exc)
        else:
            confirmed = self.state.get('state') == 1 and self.state.get('memory') == scheduled['memory']
            self.store.complete_start(scheduled['id'], self.active if confirmed else None)
        finally:
            self.command_deadline = None
            self.command_adapter_epoch = None

    def _stopped(self):
        if self.adapter.read(0xCA)[0] != 0:
            self._invalidate_stop()
            raise ValueError("El programador debe estar PARADO para modificar memorias.")
        if self.adapter.read(0xA3)[0] != 0:
            raise ValueError("Solo se admite dP=0; escala decimal pendiente de comprobar.")

    def _guard_command(self):
        if self.stop_event.is_set():
            raise ValueError('Servicio detenido antes de escribir en el programador.')
        if self.command_adapter_epoch is not None and self.command_adapter_epoch != getattr(self.adapter, 'epoch', 0):
            raise ValueError('El puerto se reconectó durante la orden; vuelve a sincronizar antes de escribir.')
        if self.command_deadline is not None and time.monotonic() > self.command_deadline:
            raise ValueError('command_expired: la orden caducó antes de escribir.')
        if self.command_guard is not None and not self.command_guard():
            raise ValueError('Orden cancelada antes de escribir: conexión MQTT cambiada.')

    def _write_verified(self, address, values, readback=None):
        # Nunca repetir una escritura automáticamente: un ACK perdido puede haberla aplicado.
        failure = None
        self._guard_command()
        try:
            self.adapter.write(address, values)
        except CommunicationError as exc:
            failure = exc
        observed = self.adapter.read(address, len(values)) if readback is None else readback()
        if observed != values:
            raise CommunicationError("Escritura no confirmada por relectura; no se reintentará automáticamente.")
        if failure:
            self.store.event("ack_recovered", self.command_origin, "ACK perdido: escritura confirmada por relectura exacta.", self.active)

    def _load(self, memory, segments, *, expected=None):
        scheduled = self.scheduled
        if scheduled is not None and scheduled['memory'] == memory:
            raise ValueError(f'La memoria {memory} está reservada para una cocción programada. Elige otra memoria.')
        self._stopped()
        pv = self.adapter.read(0xCD)[0]
        integer(pv, "PV inicial", 0, 1200)
        target = copy.deepcopy(segments)
        target[0]["temperature"] = pv
        actual = self._memory(memory)
        if expected is not None and actual != expected:
            raise ValueError("La memoria de destino cambió. Vuelve a revisar su contenido.")
        if actual != target:
            self._stopped()
            values = [v for s in target for v in (s["temperature"], s["minutes"])]
            if actual[1:] == target[1:] and actual[0]["minutes"] == target[0]["minutes"]:
                self._write_verified(MEMORIES[memory], [pv])
            else:
                self._write_verified(MEMORIES[memory], values)
            if self._memory(memory) != target:
                raise CommunicationError("Los 40 registros no coinciden; RUN bloqueado.")
        self.store.event("memory_loaded", self.command_origin, f"Memoria {memory} verificada; C01 adaptada a PV={pv} °C. Biblioteca intacta.", self.active)
        return target

    def _control(self, action):
        command, allowed, target = {"run": (1, {0}, 1), "stop": (2, {0,1,2}, 0),
                                    "pause": (3, {1}, 2), "resume": (4, {2}, 1)}[action]
        # RUN may reach the controller even if the acknowledgement is lost.
        self._invalidate_stop()
        state = self.adapter.read(0xCA)[0]
        if state == target:
            return
        if state not in allowed:
            raise ValueError("Orden incompatible con el estado actual.")
        failure = None
        self._guard_command()
        try:
            self.adapter.write(0xC4, [command])
        except CommunicationError as exc:
            failure = exc
        limit = time.monotonic() + 6
        while not self.stop_event.is_set() and time.monotonic() < limit:
            if self.adapter.read(0xCA)[0] == target:
                if failure:
                    self.store.event("ack_recovered", self.command_origin, "ACK perdido: orden confirmada por CAH.", self.active)
                return
            self.stop_event.wait(min(0.3, max(0, limit - time.monotonic())))
        if self.stop_event.is_set():
            raise CommunicationError("Servicio detenido antes de confirmar CAH; resultado incierto.")
        raise CommunicationError("Estado final no confirmado en CAH; resultado incierto.")

    def _switch_mode(self, mode, port=None):
        if self.dedicated:
            raise ValueError('Este panel está dedicado a un solo horno. Usa el selector de hornos para cambiar de panel.')
        if mode not in ('simulator','physical') or self.adapter_factory is None:
            raise ValueError('Modo de comunicación no disponible.')
        if port is not None and (mode != 'physical' or not self.serial_ports
                                 or port not in self.serial_ports()
                                 and port not in (self.selected_port, self.default_port)):
            raise ValueError('El puerto USB seleccionado no está disponible.')
        if mode == self.mode and (port is None or port == getattr(self.adapter, 'port', None)):
            return {'message': 'El modo ya está seleccionado.', 'state': self.snapshot()}
        if self.state.get('online'):
            try:
                self._poll()  # Observar un posible RUN físico antes de cerrar el puerto.
            except (CommunicationError,OSError) as exc:
                self._offline(exc)
        if self.active or self.state.get('state') in (1,2):
            raise ValueError('No se puede cambiar de modo durante una cocción en marcha o pausada.')
        selected_port = port or self.selected_port
        if self.settings_path:
            connection = {'mode': mode}
            if selected_port:
                connection['port'] = selected_port
            temporary = self.settings_path.with_suffix('.tmp')
            fd = os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,'w') as f:
                json.dump(connection,f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary,self.settings_path)
        with self.lock:
            self._invalidate_stop()
            self.state = {**self.state,'online':False,'error':'Cambiando el origen de comunicación…'}
        self._close_connection_probe()
        self.adapter.close()
        adapter = (self.adapter_factory(mode, selected_port)
                   if mode == 'physical' and selected_port else self.adapter_factory(mode))
        # A schedule whose time passed while its adapter was inactive never runs late.
        self._expire_inactive_schedules()
        with self.lock:
            self.adapter = adapter
            self.mode = mode
            self.selected_port = selected_port
            self.generation += 1
            self.state = dict(online=False,mode=mode,error='Conectando con el programador…')
            self.memories = {}
            self.recent.clear()
            self.live_samples.clear()
            self.segment_run_seconds.clear()
            self.completed_memory = None
            self.completed_firing = None
            self.completed_firing_id = None
            self.previous = self.last_success = None
            self.offline_reported = False
            self._connection_prompt = None
            self._pending_usb_switch = None
            self._prompt_declined = self._physical_confirmed = False
            self._last_usb_diagnosis = None
            self._usb_was_present = self._usb_removed = False
            self._next_probe_at = 0
            self._physical_started_at = time.monotonic() if mode == 'physical' else None
            self.freshness_limit = max(10,self.interval*3+getattr(adapter,'timeout',.8)*10+6)
        self.store.event('mode_changed','app',f'Origen de comunicación: {mode}. No se enviaron órdenes de cocción.')
        try:
            self._poll()
        except Exception as exc:
            self._offline(exc)
        return {'message': 'Simulador activado.' if mode=='simulator' else 'Modo físico seleccionado; consulta el estado de MODBUS.', 'state': self.snapshot()}

    def _start_program_selection(self, data, memory):
        firing_id = data.get('firing_id')
        self._check_start_selection(data, memory)
        if firing_id is not None:
            if data.get('profile_id') is not None:
                raise ValueError("Elige un solo origen para el programa.")
            selected = self.store.repeatable_program(firing_id)
        else:
            selected = self.store.get_profile(data.get('profile_id'))
        if selected['segments'] != data.get('expected_program'):
            raise ValueError("El programa elegido cambió. Vuelve a revisarlo.")
        self._check_start_selection(data, memory)
        return {"name": selected['name'], "segments": selected['segments']}

    def _check_start_selection(self, data, memory):
        with self.lock:
            if data.get('mode_generation') != self.generation:
                raise ValueError("Cambió la conexión. Vuelve a elegir la curva.")
            if data.get('firing_id') is not None and self.completed_firing is not None:
                raise ValueError("Confirma el fin de la cocción anterior antes de continuar.")
            observed = self.memories.get(memory)
            if observed is None or observed != data.get('expected_memory'):
                raise ValueError("La memoria de destino cambió. Vuelve a revisar su contenido.")

    def _resolve_memory_proposal(self, data, *, apply):
        source = self._memory_source()
        if data.get('generation') != self.generation:
            raise ValueError('Cambió el origen de conexión. Vuelve a revisar la actualización.')
        proposal = next((p for p in self.store.memory_proposals(source) if p['id'] == data.get('id')), None)
        if proposal is None:
            raise ValueError('La actualización pendiente ya cambió. Vuelve a consultar la lista.')
        if not apply:
            self.store.discard_memory_proposal(source, proposal['id'])
            return {'message': 'Propuesta descartada. Se conserva la memoria actual.', 'state': self.snapshot()}
        self._poll()
        if not self._memory_updates_allowed(self.state):
            raise ValueError('El horno debe estar parado y comunicado, sin inicio programado.')
        memory = proposal['memory']
        actual = self._memory(memory)
        if curve_key(actual) != curve_key(proposal['program']):
            if actual != data.get('expected'):
                raise ValueError('La memoria cambió. Revisa el contenido antes de actualizar.')
            self.command_adapter_epoch = getattr(self.adapter, 'epoch', 0)
            self._load(memory, proposal['program'], expected=actual)
            self._poll()
            if curve_key(self.memories[memory]) != curve_key(proposal['program']):
                raise CommunicationError('La relectura no confirma la curva propuesta.')
        self.store.discard_memory_proposal(source, proposal['id'])
        return {'message': f'Memoria {memory} actualizada y verificada.', 'state': self.snapshot()}

    def _save_edited_profile(self, data):
        body = data['profile']
        requested = body.get('memory_updates')
        sync = None
        if requested is not None:
            if body.get('mode_generation') != self.generation:
                raise ValueError('Cambió el origen de conexión. Vuelve a revisar el guardado.')
            if (not isinstance(requested, list) or not requested or len(requested) > 4
                    or any(type(slot) is not int or not 1 <= slot <= 4 for slot in requested)):
                raise ValueError('Elige las memorias que quieres actualizar.')
            sync = (self._memory_source(), sorted(set(requested)), body.get('expected_profile_version'))
        creation_id = body.get('creation_id') if data['id'] is None else None
        return self.store.save_profile(body, data['id'], creation_id=creation_id, sync=sync)

    def _configuration_block(self):
        # One FC03 request for SPC through Loc, excluding the command register C4.
        values = self.adapter.read(0xA0, 36)
        if len(values) != 36:
            raise CommunicationError('Lectura de configuración incompleta.')
        return {f'{i:02X}': value for i, value in enumerate(values, 0xA0)
                if self.mode == 'physical' or f'{i:02X}' in LIMITS or i == 0xA3}

    def _observe_configuration(self, registers, stamp):
        if self.mode == 'physical' and self.store.observe_configuration(self._memory_source(), registers, stamp):
            self.store.event('configuration_matched', 'system',
                             'Los ajustes del CJD coinciden con la propuesta. Ya no quedan cambios pendientes.')

    def _configuration_view(self, registers, *, timestamp=None, confirmed=True, reconstructed=False):
        token = uuid.uuid4().hex
        source = self._memory_source()
        if timestamp is None:
            timestamp = utcnow()
            self._observe_configuration(registers, timestamp)
        proposal = self.store.configuration_proposal(source) if self.mode == 'physical' else None
        if len(self.configuration_reads) >= 32:
            self.configuration_reads.pop(next(iter(self.configuration_reads)))
        export_id = uuid.uuid4().hex if registers else None
        self.configuration_reads[token] = dict(source=source, generation=self.generation, export_id=export_id,
            epoch=getattr(self.adapter, 'epoch', 0) if confirmed else None, registers=registers and registers.copy(),
            timestamp=timestamp, reconstructed=reconstructed, proposal_id=proposal and proposal['id'])
        return dict(registers=registers, timestamp=timestamp, mode=self.mode, token=token, limits=LIMITS, digits=DIGITS,
                    confirmed=confirmed, reconstructed=reconstructed, proposal=proposal, export_id=export_id,
                    presets=self.store.controller_presets(source))

    @staticmethod
    def _configuration_target(data, registers):
        target = data.get('settings', {'B7': data.get('al4'), 'C2': data.get('run')})
        return validate_settings(target, registers)

    def _configuration_read_confirmed(self, saved):
        epoch = getattr(self.adapter, 'epoch', 0)
        confirmed = (saved['epoch'] is not None and saved['epoch'] == epoch
                     and self.snapshot(compact=True)['online'])
        return confirmed, epoch

    def _configuration_preconditions(self, source, data, saved):
        pending = self.store.configuration_proposal(source)
        proposal_id = pending['id'] if pending else None
        if proposal_id != saved['proposal_id'] or data.get('proposal_id') != proposal_id:
            raise ValueError('Los ajustes pendientes han cambiado. Vuelve a abrir la configuración.')
        confirmed, epoch = self._configuration_read_confirmed(saved)
        return pending, confirmed, epoch

    def _configuration(self, operation, data):
        source = self._memory_source()
        if operation == 'export_configuration':
            # The download URL has its own identifier and cannot authorize any edit.
            ident = data.get('id')
            saved = next((r for r in self.configuration_reads.values()
                          if ident and r['export_id'] == ident and r['source'] == source
                          and r['generation'] == self.generation), None)
            if not saved:
                raise ValueError('Vuelve a abrir la configuración antes de exportar.')
            origin = 'sin-confirmar'
            if self.mode == 'simulator':
                origin = 'simulador'
            elif saved['reconstructed']:
                origin = 'reconstruida'
            elif (saved['epoch'] is not None and saved['epoch'] == getattr(self.adapter, 'epoch', 0)
                  and self.snapshot(compact=True)['online']):
                origin = 'lectura'
            return dict(registers=saved['registers'].copy(), timestamp=saved['timestamp'], origin=origin)
        if data.get('mode_generation') != self.generation:
            raise ValueError('Ha cambiado la conexión. Vuelve a abrir la configuración.')
        if operation == 'read_configuration':
            if not self.snapshot(compact=True)['online']:
                if self.mode == 'physical' and data.get('allow_cached') is True:
                    cached = self.store.last_configuration(source)
                    if not cached and data.get('include_presets') is True:
                        return self._configuration_view(None, timestamp='', confirmed=False)
                    return self._configuration_view(**cached, confirmed=False) if cached else None
                raise ValueError('Sin comunicación con el programador.')
            return self._configuration_view(self._configuration_block())
        token = data.get('token')
        saved = self.configuration_reads.get(token) if isinstance(token, str) else None
        if not saved or saved['source'] != source or saved['generation'] != self.generation:
            raise ValueError('La lectura ya no es válida. Vuelve a abrir la configuración.')
        registers, stamp = saved['registers'], saved['timestamp']
        if operation == 'delete_configuration':
            ident = data.get('id')
            if not isinstance(ident, str):
                raise ValueError('Selecciona un perfil o una copia.')
            self.store.remove_controller_preset(source, ident)
            return self.store.controller_presets(source)
        if operation == 'import_configuration':
            preset = parse_configuration_csv(data.get('csv'))
            if data.get('confirmed') is not True:
                return preset
            added = self.store.save_controller_preset(source, **preset)
            return dict(added=added, presets=self.store.controller_presets(source))
        if not registers:
            raise ValueError('Se necesita una lectura del programador de destino antes de editar ajustes.')
        if operation == 'save_configuration':
            kind = data.get('kind')
            name = data.get('name')
            if kind == 'profile' and isinstance(name, str) and 1 <= len(name.strip()) <= 60:
                profile = {'B7': registers['B7'], 'C2': registers['C2']} | self._configuration_target(data, registers)
                self.store.save_controller_preset(source, kind, name.strip(), profile, utcnow())
            elif kind == 'backup':
                confirmed, _ = self._configuration_read_confirmed(saved)
                if not confirmed:
                    raise ValueError('Espera a tener una lectura confirmada para crear una copia.')
                self.store.save_controller_preset(source, kind, 'Copia manual', registers, stamp)
            else:
                raise ValueError('Escribe un nombre de perfil de hasta 60 caracteres.')
            return self.store.controller_presets(source)

        pending, confirmed, epoch = self._configuration_preconditions(source, data, saved)
        if operation in ('queue_configuration', 'discard_configuration'):
            if self.mode != 'physical' or data.get('confirmed') is not True:
                raise ValueError('Confirma los cambios pendientes del horno físico.')
            if operation == 'discard_configuration':
                if not pending:
                    raise ValueError('No hay ajustes pendientes.')
                self.store.discard_configuration(source, pending['id'])
            else:
                target = self._configuration_target(data, registers)
                changes = ordered_changes(target, registers)
                if not changes:
                    raise ValueError('No hay cambios para dejar pendientes.')
                if set(changes) & {'C3', 'C1', 'A9', 'A2', 'AA'} and len(changes) > 1:
                    raise ValueError('Modifica Sn, CtrL, oPt, CF y Loc de uno en uno, sin otros cambios.')
                # Preserve the original comparison until the operator explicitly reviews a live reading.
                baseline = registers if confirmed or not pending else pending['baseline']
                self.store.queue_configuration(source, baseline, {k:target[k] for k in changes})
            return self._configuration_view(registers, timestamp=stamp, confirmed=confirmed,
                                            reconstructed=saved['reconstructed'])
        if not confirmed:
            raise ValueError('Vuelve a leer los ajustes del CJD antes de enviarlos.')
        target = self._configuration_target(data, registers)
        if data.get('confirmed') is not True or not self.snapshot(compact=True)['update_idle']:
            raise ValueError('Confirma los cambios con el horno parado, comunicado y sin programación.')
        changes = ordered_changes(target, registers)
        if pending and {k:target[k] for k in changes} != {
                k:v for k,v in pending['settings'].items() if v != registers[k]}:
            raise ValueError('Guarda o descarta la edición pendiente antes de enviar otros valores.')
        if self.mode == 'physical' and registers['C3'] not in (1, 712) and set(changes) != {'C3'}:
            raise ValueError('El teclado está bloqueado. Comprueba Loc antes de modificar otros ajustes.')
        if set(changes) & {'C3', 'C1', 'A9', 'A2', 'AA'} and len(changes) > 1:
            raise ValueError('Modifica Sn, CtrL, oPt, CF y Loc de uno en uno, sin otros cambios.')
        self.command_adapter_epoch = epoch
        if not changes:
            raise ValueError('No hay cambios que aplicar.')
        if self._configuration_block() != registers:
            raise ValueError('La configuración cambió. Vuelve a abrirla antes de aplicar cambios.')
        self._stopped()
        self._guard_command()
        self.store.save_controller_preset(source, 'automatic', 'Antes del cambio', registers, utcnow())
        self.configuration_reads.clear()
        for key in changes:
            value = target[key]
            address = int(key, 16)
            label = LIMITS[key][0]
            if self.adapter.read(address) != [registers[key]]:
                raise ValueError('Ha cambiado el ajuste. Revisa la configuración antes de continuar.')
            self._stopped()
            self._write_verified(address, [value])
            self.store.event('configuration', 'app', f'{label} verificado: {registers[key]} → {value}.')
        final = self._configuration_block()
        if any(final[k] != v for k, v in target.items()):
            raise CommunicationError('La lectura final no coincide. Comprueba los ajustes.')
        return self._configuration_view(final)

    @staticmethod
    def _parse_start_time(raw):
        if not isinstance(raw, str):
            raise ValueError("Indica una fecha y hora de inicio.")
        try:
            when = datetime.fromisoformat(raw)
            utc = when.astimezone(timezone.utc) if when.tzinfo is not None else None
            timestamp = utc.timestamp() if utc is not None else None
        except (ValueError, OverflowError, OSError) as exc:
            raise ValueError("Indica una fecha y hora de inicio válida en formato ISO con zona horaria.") from exc
        if utc is None:
            raise ValueError("Indica una fecha y hora de inicio con zona horaria.")
        if timestamp <= time.time():
            raise ValueError("Elige una fecha y hora futura.")
        return utc.isoformat(), timestamp

    def _execute(self, operation, data, *, origin="app", deadline=None, guard=None, scheduled=None):
        if (self.mode == 'physical' and self.action_permit is not None and scheduled is None
                and operation in PROTECTED_ACTIONS
                and (data.get('_permit') is not self.action_permit or data.get('mode_generation') != self.generation)):
            raise ValueError('La orden requiere confirmación con clave desde el panel.')
        if operation in ('read_configuration', 'save_configuration', 'delete_configuration', 'apply_configuration',
                         'queue_configuration', 'discard_configuration', 'import_configuration', 'export_configuration'):
            if origin != 'app' or time.monotonic() < self.update_until:
                raise ValueError('Configuración no disponible.')
            return self._configuration(operation, data)
        saved_program_run = operation in ('run_library', 'repeat_firing')
        if saved_program_run:
            historical = data.get('firing_id') is not None
            if historical != (operation == 'repeat_firing'):
                raise ValueError("El origen del programa no corresponde a la orden.")
            operation = 'run'
        if operation == 'restore_backup':
            restore = data.get('restore')
            if not callable(restore) or not self.snapshot()['update_idle']:
                raise ValueError('El programador debe estar parado, comunicado y sin cocciones programadas.')
            self._poll()
            if not self.snapshot()['update_idle']:
                raise ValueError('El estado del programador ha cambiado. La copia no se ha restaurado.')
            with self.lock:
                saved = restore()
                # Invalidate commands queued against the previous library and reread the memories.
                self.generation += 1
                self.memories = {}
                self.completed_memory = self.completed_firing_id = None
                if self.mode == 'simulator' and self.adapter_factory:
                    replacement = self.adapter_factory('simulator')
                    self.adapter.close()
                    self.adapter = replacement
                self.state = {**self.state, 'online': False}
            return {'message': 'Copia de seguridad restaurada.', 'previous_backup': saved}
        if operation == 'prepare_update':
            launch = data.get('launch')
            offline_id = data.get('offline_id')
            if origin != 'app' or not callable(launch):
                raise ValueError('Solicitud de actualización no válida.')
            self.check_update(offline_id)
            try:
                self._poll()
            except (CommunicationError, OSError):
                if offline_id is None:
                    raise
                # Only a still-unanswered poll can retain the original offline offer.
            self.check_update(offline_id)
            if offline_id is not None:
                offer = self.offline_update_offer()
                if not offer or offer['id'] != offline_id:
                    raise ValueError('Ha cambiado el estado del horno. Vuelve a buscar la actualización.')
                message = ('Actualización de instalación sin programador. El usuario confirmó que el CJD no está conectado.'
                           if offer.get('kind') == 'unconnected' else
                           'Actualización sin Modbus. El usuario confirmó que el horno estaba apagado.')
                self.store.event('update_offline', 'app', message)
            with self.lock:
                self.update_until = time.monotonic() + 120
            try:
                launch()
            except Exception:
                with self.lock:
                    self.update_until = 0
                raise
            return None
        if time.monotonic() < self.update_until and operation not in ('read', 'stop'):
            raise ValueError('Actualización del programa en curso.')
        if operation == 'import_profiles':
            import_batch = data.get('import_batch')
            if not callable(import_batch):
                raise ValueError('Pulsa Importar y selecciona el archivo.')
            return import_batch(source=self._memory_source(), generation=self.generation,
                                available=self._memory_updates_allowed(self.snapshot(compact=True)))
        if operation == 'save_edited_profile':
            return self._save_edited_profile(data)
        if operation in ('apply_memory_proposal', 'discard_memory_proposal'):
            return self._resolve_memory_proposal(data, apply=operation=='apply_memory_proposal')
        if operation == 'acknowledge_finish':
            with self.lock:
                if self.completed_firing is None or self.completed_firing['id'] != data.get('firing_id'):
                    raise ValueError('El aviso de fin de cocción ha cambiado.')
                self.completed_firing = None
            return {"message": "Fin de cocción confirmado.", "state": self.snapshot()}
        if operation == 'cancel_start':
            if 'schedule_id' in data and data['schedule_id'] is None:
                raise ValueError('La programación ha cambiado. Consulta la hora actual antes de cancelarla.')
            self._cancel_start("Cocción programada cancelada desde el panel.", "cancelled",
                               expected_id=data.get('schedule_id'))
            return {"message": "Programación cancelada.", "state": self.snapshot()}
        if operation in ('schedule_start', 'reschedule_start'):
            start_at, timestamp = self._parse_start_time(data.get('start_at'))
        if (self.mode == 'physical' and self.action_permit is not None
                and operation in ('run', 'resume', 'schedule_start', 'reschedule_start')):
            control = self.adapter.read(0xA9)[0]
            system = self.adapter.read(0xC1)[0]
            if control != 2 or system % 10 or system // 100 % 10:
                raise ValueError('El panel requiere CtrL 2, calefacción y tramos en minutos. Revisa CF.')
        if operation in ('schedule_start', 'reschedule_start'):
            editing = operation == 'reschedule_start'
            with self.lock:
                current = previous = self.scheduled
            if editing:
                if current is None or current['id'] != data.get('schedule_id') or current['timestamp'] <= time.time():
                    raise ValueError('La programación ha cambiado o ya llegó su hora de inicio.')
                memory = current['memory']
                if current.get('needs_confirmation'):
                    self._poll()
                    with self.lock:
                        if (self.state['state'] != 0 or self.memories.get(memory) != current['segments']
                                or self.scheduled is not current or current['timestamp'] <= time.time()):
                            raise ValueError('Ha cambiado el estado o la memoria. Revisa la programación.')
                    current = current.copy()
                    del current['needs_confirmation']
            elif current is not None:
                raise ValueError("Ya hay una cocción programada.")
            else:
                memory = integer(data.get('memory'), "Memoria", 1, 4)
            if not editing:
                self._poll()
            if not editing:
                with self.lock:
                    if self.state["state"] != 0:
                        raise ValueError("El programador debe estar PARADO para programar la próxima cocción.")
                    segments = self.memories[memory]
                use_saved_program = data.get('profile_id') is not None or data.get('firing_id') is not None
                if not use_saved_program:
                    profile({"name": "Memoria", "segments": segments})
                origin_key = self._schedule_origin()
                source = 'Simulador' if origin_key[0] == 'simulator' else (origin_key[1] or 'USB')
                current = {"memory": memory, "origin": origin_key, "source": source, "segments": segments}
                if use_saved_program:
                    current['library'] = self._start_program_selection(data, memory)
            self._save_schedule({**current, "id": uuid.uuid4().hex, "start_at": start_at,
                                 "timestamp": timestamp}, previous)
            action = 'reprogramado' if editing else 'programado'
            self.store.event("scheduled_start", origin, f"Inicio {action} en {current['source']} para memoria {memory} ({start_at}).")
            message = 'Hora de inicio modificada.' if editing else 'Cocción programada.'
            return {"message": message, "state": self.snapshot()}
        if operation == 'run':
            with self.lock:
                if self.scheduled is not None:
                    raise ValueError("Cancela primero la cocción programada.")
        if operation == 'respond_connection_prompt':
            return self._respond_connection_prompt(data)
        if operation == 'set_mode':
            return self._switch_mode(data.get('mode'), data.get('port'))
        if operation == "simulate":
            if self.mode != 'simulator':
                raise ValueError('Las herramientas del simulador están desactivadas en modo físico.')
            self.adapter.simulate(data.get("action"))
            # Origen intencionalmente no atribuido a botones: el sondeo no puede distinguirlo.
            return {"message": "Acción aplicada al simulador."}
        if operation not in {"load", "load_segments", "select", "run", "stop", "pause", "resume", "read"}:
            raise ValueError("Operación desconocida.")
        if operation == "read":
            return self._poll()
        if operation == 'run' and 'memory' not in data:
            raise ValueError('Elige explícitamente la memoria que se va a iniciar.')
        if operation == 'run' and not saved_program_run and (data.get('profile_id') or data.get('firing_id')):
            raise ValueError('Carga el perfil en una memoria antes de iniciar; Cargar e Iniciar son acciones distintas.')
        self._poll()  # Conciliar cambios externos ANTES de atribuir una orden a la app.
        self.command_adapter_epoch = getattr(self.adapter,'epoch',0)
        if deadline is not None and time.monotonic() > deadline:
            raise ValueError('command_expired: la orden caducó durante la sincronización.')
        if guard is not None and not guard():
            raise ValueError('Orden cancelada antes de escribir: conexión MQTT cambiada.')
        requested_memory = data["memory"] if "memory" in data else self.adapter.read(0xA0)[0]
        memory = integer(requested_memory, "Memoria", 1, 4)
        name = None
        if operation in {"load", "load_segments", "select", "run"}:
            self._stopped()
        if operation == "load":
            selected = self.store.get_profile(data.get("profile_id"))
            self._load(memory, selected["segments"])
        elif operation == 'load_segments':
            validated = profile({'name': 'Curva de Home Assistant', 'segments': data.get('segments')})
            self._load(memory, validated['segments'])
        elif operation == "select":
            self._write_verified(0xA0, [memory])
        elif operation == "run":
            with self.lock:
                if self.scheduled is not None:
                    raise ValueError("Cancela primero la cocción programada.")
                observed = self.memories.get(memory)
                if scheduled is not None and (self._schedule_origin() != scheduled["origin"]
                                              or observed != scheduled["segments"]):
                    raise ValueError("Cambió el programa de la memoria seleccionada.")
            library = (self._start_program_selection(data, memory) if saved_program_run
                       else (scheduled or {}).get('library'))
            expected = scheduled['segments'] if scheduled is not None else data.get('expected_memory', observed)
            actual = self._memory(memory)
            if actual != expected:
                raise ValueError("La memoria de destino cambió. Vuelve a revisar su contenido.")
            if library:
                name, segments = library['name'], library['segments']
            else:
                segments = actual
                candidates = [p for p in self.store.profiles() if all(
                    a['minutes'] == b['minutes'] and (i == 0 or a['temperature'] == b['temperature'])
                    for i, (a, b) in enumerate(zip(p['segments'], segments)))]
                if len(candidates) == 1:
                    name = candidates[0]['name']
            profile({"name": "Memoria", "segments": segments})
            integer(self.adapter.read(0xCD)[0], "PV inicial", 0, 1200)
            self._stopped()
            self._write_verified(0xA0, [memory])
            target = self._load(memory, segments, expected=actual)
            pv = self.adapter.read(0xCD)[0]
            if pv != target[0]["temperature"]:
                self._load(memory, target, expected=target)
            self._stopped()
            if self.adapter.read(0xA0)[0] != memory:
                raise ValueError("La memoria cambió durante la preparación; RUN cancelado.")
            self._control("run")
        else:
            self._control(operation)
        self._poll(origin=origin, name=name, manual_stop=operation=="stop")
        self.store.event("command", origin, f"{operation.upper()} confirmada por relectura.", self.active)
        return {"message": "Operación confirmada por el programador.", "state": self.snapshot()}

    def close(self):
        self.stop_event.set()
        self.thread.join(12)
        if self.thread.is_alive():
            raise RuntimeError("El worker no terminó en 12 segundos; el cierre del adaptador sigue a cargo del worker.")
