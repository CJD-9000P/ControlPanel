"""Transporte RTU del simulador incluido; el adaptador físico está separado."""
from concurrent.futures import Future, TimeoutError
import importlib.util
import logging
import os
from pathlib import Path
import queue
import select
import sqlite3
import struct
import sys
import threading
import time

from .controller_settings import LIMITS

SOURCE = Path(__file__).resolve().parent.parent / "fuentes_referencia/cjd9000p_simulador_modbus_demo_v7_5_1.py"
MEMORIES = {1: 0x00, 2: 0x28, 3: 0x50, 4: 0x78}
logger = logging.getLogger(__name__)
_reference_lock = threading.Lock()
_reference = None


class CommunicationError(RuntimeError):
    pass


class _PersistentFurnace:
    """Persistencia y ajustes añadidos al horno de referencia."""
    def __init__(self, store, *, segment_seconds):
        super().__init__(segment_seconds=segment_seconds)
        self.store = store
        # Volatile demonstration settings only. They never start the simulator.
        for key, (_, low, *_) in LIMITS.items():
            address = int(key, 16)
            self.registers[address] = max(low, self.registers[address])
        self.registers[0xA5] = 1200
        self.registers[0xAE] = 1000
        self.registers[0xA9] = 2
        self.registers[0xC3] = 712
        for memory, segments in (store.simulator_memories() if store else {}).items():
            self.set_memory(memory, segments)

    def write(self, address, values):
        limits = LIMITS.get(f'{address:02X}')
        if address != 0xA0 and limits is not None and len(values) == 1:
            _, low, high, *choices = limits
            value = values[0]
            signed = value if value < 0x8000 else value - 0x10000
            if (self.registers[0xCA] != 0 or not low <= signed <= high
                    or (choices and signed not in choices[0])):
                return 3
            self.registers[address] = value
            return 0
        memory = next((memory for memory, base in MEMORIES.items() if base == address), None)
        if memory is None:
            return super().write(address, values)

        previous = self.segments(memory)
        log_size = len(self.write_log)
        code = super().write(address, values)
        if code:
            return code
        current = self.segments(memory)
        if current != previous and self.store is not None:
            try:
                self.store.save_simulator_memory(memory, current)
            except sqlite3.Error:
                # The RTU server has not replied yet. Readback must still show the old curve.
                self.set_memory(memory, previous)
                del self.write_log[log_size:]
                logger.exception('No se pudo guardar la memoria %d del simulador.', memory)
                return 4  # Fallo del dispositivo Modbus.
        return 0


def _simulator_reference():
    global _reference
    with _reference_lock:
        if _reference is not None:
            return _reference
        spec = importlib.util.spec_from_file_location("cjd_reference_simulator", SOURCE)
        if spec is None or spec.loader is None:
            raise CommunicationError("No se encontró el módulo del simulador RTU.")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)

            class Furnace(_PersistentFurnace, module.Furnace):
                pass
        except BaseException as exc:
            sys.modules.pop(spec.name, None)
            if not isinstance(exc, Exception):
                raise
            raise CommunicationError(f"No se pudo cargar el simulador RTU: {exc}") from exc
        _reference = module, Furnace
        return _reference


class SimulatedRTU:
    """Servidor PTY y cliente FC03/FC16; un único worker es dueño del cliente."""
    mode = 'simulator'
    def __init__(self, segment_seconds=10, timeout=0.8, *, store=None):
        self.timeout = timeout
        self.commands = queue.Queue()
        self.stop_event = threading.Event()
        self._command_lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._simulator, furnace = _simulator_reference()
        self.furnace = furnace(store, segment_seconds=segment_seconds)
        self.server = self._simulator.RTUServer(self.furnace)
        self.fd = None
        self.thread = None
        try:
            self.fd = os.open(self.server.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            self.thread = threading.Thread(target=self._serve, name="simulador-rtu", daemon=True)
            self.thread.start()
        except BaseException:
            self._stop()
            if self.thread is None or not self.thread.is_alive():
                with self._io_lock:
                    self._close_descriptors()
            raise

    def program_completed(self, programmed_minutes):
        # The simulator keeps the last segment at STOP, even on natural completion.
        return (programmed_minutes > 0
                and self.furnace.virtual_seconds_total + 1e-6 >= programmed_minutes * 60)

    def _serve(self):
        previous = time.monotonic()
        try:
            while not self.stop_event.is_set():
                self._serve_commands()
                now = time.monotonic()
                self.furnace.tick(now - previous)
                previous = now
                ready, _, _ = select.select([self.server.master_fd], [], [], 0.02)
                if ready:
                    incoming = os.read(self.server.master_fd, 4096)
                    if not incoming:
                        raise CommunicationError("El servidor PTY dejó de recibir datos.")
                    self.server.buffer.extend(incoming)
                    self.server._consume_frames()
        except Exception:
            if not self.stop_event.is_set():
                logger.exception("El servidor RTU del simulador se detuvo.")
        finally:
            self._stop()
            # Only close the descriptors after any client exchange has released them.
            with self._io_lock:
                self._close_descriptors()

    def _serve_commands(self):
        while not self.stop_event.is_set():
            try:
                action, result = self.commands.get_nowait()
            except queue.Empty:
                break
            if not result.set_running_or_notify_cancel():
                continue
            try:
                self._check_running()
                if action in ("offline", "online"):
                    self.furnace.faulty = action == "offline"
                elif action == "lost_ack":
                    self.furnace.drop_next_write_reply = True
                else:
                    self.furnace.write(0xC4, [{"run": 1, "stop": 2, "pause": 3, "resume": 4}[action]])
            except Exception:
                result.set_exception(CommunicationError("No se pudo ejecutar la acción del simulador."))
                raise
            else:
                result.set_result(None)

    def _stop(self):
        with self._command_lock:
            self.stop_event.set()
            while True:
                try:
                    _, result = self.commands.get_nowait()
                except queue.Empty:
                    break
                if result.set_running_or_notify_cancel():
                    result.set_exception(CommunicationError("El servidor RTU del simulador está detenido."))

    def _check_running(self):
        if self.stop_event.is_set():
            raise CommunicationError("El servidor RTU del simulador está detenido.")

    def simulate(self, action):
        if action not in {"offline", "online", "lost_ack", "run", "stop", "pause", "resume"}:
            raise ValueError("Acción de simulador desconocida.")
        result = Future()
        with self._command_lock:
            self._check_running()
            self.commands.put_nowait((action, result))
        try:
            result.result(timeout=2)
        except TimeoutError as exc:
            result.cancel()
            raise CommunicationError("El simulador no respondió.") from exc

    def _exchange(self, function, data, expected):
        with self._io_lock:
            self._check_running()
            try:
                return self._exchange_frame(function, data, expected)
            except OSError as exc:
                raise CommunicationError(f"Error de E/S del simulador RTU: {exc}") from exc

    def _exchange_frame(self, function, data, expected):
        end = time.monotonic() + self.timeout
        # Drenar respuestas atrasadas: nunca reutilizar un ACK de otra transacción.
        while select.select([self.fd], [], [], 0)[0]:
            self._check_running()
            if time.monotonic() >= end:
                raise CommunicationError("El drenaje de respuestas RTU agotó el tiempo de espera.")
            try:
                if not os.read(self.fd, 4096):
                    raise CommunicationError("El puerto del simulador RTU está cerrado.")
            except BlockingIOError:
                break

        pending = memoryview(self._simulator.frame_with_crc(bytes((1, function)) + data))
        while pending:
            self._check_running()
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise CommunicationError("Solicitud RTU incompleta por tiempo de espera.")
            if not select.select([], [self.fd], [], min(0.05, remaining))[1]:
                continue
            self._check_running()
            try:
                sent = os.write(self.fd, pending)
            except BlockingIOError:
                continue
            pending = pending[sent:]

        reply = bytearray()
        while True:
            self._check_running()
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            if not select.select([self.fd], [], [], min(0.05, remaining))[0]:
                continue
            try:
                incoming = os.read(self.fd, 4096)
            except BlockingIOError:
                continue
            if not incoming:
                raise CommunicationError("El puerto del simulador RTU está cerrado.")
            reply.extend(incoming)
            size = 5 if len(reply) >= 2 and reply[1] & 0x80 else expected
            if len(reply) >= size:
                break
        if len(reply) < 5 or not self._simulator.is_valid_frame(reply):
            raise CommunicationError("Sin respuesta RTU válida; resultado de escritura posiblemente incierto.")
        if reply[0] != 1 or reply[1] not in (function, function | 0x80):
            raise CommunicationError("Respuesta RTU ajena a la solicitud.")
        if reply[1] & 0x80:
            raise CommunicationError(f"Excepción Modbus {reply[2]}.")
        if len(reply) != expected:
            raise CommunicationError("Longitud RTU incorrecta.")
        return bytes(reply)

    def read(self, address, count=1):
        result = self._exchange(3, struct.pack(">HH", address, count), 5 + 2 * count)
        if result[2] != 2 * count:
            raise CommunicationError("Número de registros incorrecto.")
        return list(struct.unpack(">" + "h" * count, result[3:-2]))

    def write(self, address, values):
        if not 1 <= len(values) <= 123:
            raise ValueError("Una escritura RTU debe contener de 1 a 123 registros.")
        for value in values:
            if not isinstance(value, int) or isinstance(value, bool) or not -32768 <= value <= 65535:
                raise ValueError("Cada registro RTU debe ser un entero entre -32768 y 65535.")
        data = struct.pack(">HHB", address, len(values), 2 * len(values))
        data += b"".join(struct.pack(">H", v & 0xFFFF) for v in values)
        reply = self._exchange(16, data, 8)
        if reply[2:6] != data[:4]:
            raise CommunicationError("ACK de escritura incorrecto.")

    def _close_descriptors(self):
        if self.server is None:
            return
        server, self.server = self.server, None
        fd, self.fd = self.fd, None
        try:
            if fd is not None:
                os.close(fd)
        except OSError:
            logger.exception("No se pudo cerrar el puerto cliente del simulador RTU.")
        finally:
            server.close()

    def close(self):
        with self._close_lock:
            self._stop()
            self.thread.join(2)
            if self.thread.is_alive():
                raise CommunicationError("No se pudo detener el servidor PTY del simulador.")
