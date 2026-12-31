"""Adaptador físico opcional: parámetros históricos y cliente exclusivo del worker."""
from dataclasses import dataclass
import errno
import fcntl
import hashlib
import importlib
from importlib.util import find_spec
import inspect
import json
import math
import os
from pathlib import Path
import stat
import sys
import termios
import time

from .model import integer
from .modbus import CommunicationError


class _UnsupportedDynamicBlock(CommunicationError):
    pass


class _DynamicBlockTimeout(CommunicationError):
    pass


@dataclass(frozen=True)
class SerialConfig:
    port: str = '/dev/ttyUSB1'
    baudrate: int = 9600
    bytesize: int = 8
    parity: str = 'N'
    stopbits: int = 2
    device_id: int = 1
    timeout: float = 2.0
    settle_seconds: float = 5.0
    reconnect_seconds: float = 5.0

    def __post_init__(self):
        if not isinstance(self.port, str) or not self.port.startswith('/dev/') or '\0' in self.port:
            raise ValueError('El puerto Modbus debe ser una ruta absoluta de /dev/.')
        integer(self.baudrate, 'Baudrate', 1200, 115200)
        integer(self.device_id, 'Dirección Modbus', 1, 247)
        if (type(self.bytesize) is not int or self.bytesize != 8 or self.parity not in ('N','E','O')
                or type(self.stopbits) is not int or self.stopbits not in (1,2)):
            raise ValueError('Parámetros serie no compatibles.')
        for key in ('timeout','settle_seconds','reconnect_seconds'):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value < 0 or value > 30:
                raise ValueError(f'{key} no válido.')
        if self.timeout <= 0:
            raise ValueError('El timeout Modbus debe ser positivo.')

    @classmethod
    def read(cls, path):
        try:
            return cls(**json.loads(Path(path).read_text()))
        except (OSError, TypeError, ValueError):
            raise ValueError('No se pudo cargar la configuración Modbus.') from None


def available_serial_ports():
    """Prefer stable USB identifiers and avoid listing their tty aliases twice."""
    stable = sorted(path for path in Path('/dev/serial/by-id').glob('*')
                    if path.is_symlink() and path.exists())
    targets = {path.resolve() for path in stable}
    devices = sorted(path for pattern in ('ttyUSB*', 'ttyACM*')
                     for path in Path('/dev').glob(pattern)
                     if path.is_char_device() and path.resolve() not in targets)
    return [str(path) for path in stable + devices]


def serial_dependencies_available():
    if all(find_spec(module) is not None for module in ('pymodbus', 'serial')):
        return True
    folder = Path(__file__).resolve().parent.parent / '.serial-deps'
    return all((folder / module / '__init__.py').is_file() for module in ('pymodbus', 'serial'))


def serial_client(config):
    try:
        module = importlib.import_module('pymodbus.client')
    except ModuleNotFoundError:
        folder = Path(__file__).resolve().parent.parent/'.serial-deps'
        if folder.is_dir():
            sys.path.insert(0,str(folder))
        try:
            module = importlib.import_module('pymodbus.client')
        except ModuleNotFoundError:
            raise CommunicationError('Faltan dependencias del puerto físico; instala requirements-modbus.txt.') from None
    return module.ModbusSerialClient(port=config.port,baudrate=config.baudrate,
        bytesize=config.bytesize,parity=config.parity,stopbits=config.stopbits,
        timeout=config.timeout,retries=0)


def device_argument(client):
    # Mismo mecanismo del comunicador recuperado: detectar la firma, no reintentar
    # una escritura capturando TypeError de una llamada que pudo haber salido.
    read = inspect.signature(client.read_holding_registers).parameters
    write = inspect.signature(client.write_registers).parameters
    for name in ('device_id','slave','unit'):
        if name in read and name in write:
            return name
    raise CommunicationError('API de PyModbus no compatible con el comunicador.')


def _lock_directories():
    # All panels of this user must use the same directory, regardless of their data directories.
    uid = os.geteuid()
    runtime = Path('/run/user') / str(uid)
    try:
        info = runtime.stat(follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o077:
            yield runtime / 'cjd-control-panel-modbus'
    yield Path('/tmp') / f'cjd-control-panel-modbus-{uid}'


def _open_port_lock(port):
    folders = tuple(_lock_directories())
    for folder in folders[:-1]:
        try:
            return _open_lock_in(folder, port)
        except OSError as exc:
            if exc.errno not in (errno.EROFS, errno.EACCES, errno.EPERM):
                raise
    return _open_lock_in(folders[-1], port)


def _open_lock_in(folder, port):
    folder.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise CommunicationError('El directorio de bloqueos Modbus debe ser privado y pertenecer al usuario del panel.')
        key = hashlib.sha256(os.fsencode(os.path.realpath(port))).hexdigest()
        return os.open(key + '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    finally:
        os.close(directory)


class PhysicalRTU:
    mode = 'physical'
    def __init__(self, config=None):
        self.config = config or SerialConfig()
        self.timeout = self.config.timeout
        self.port = self.config.port
        self.client = None
        self.id_argument = None
        self.lock_fd = None
        self.identity = None
        self.next_attempt = 0.0
        self.ready_at = 0.0
        self.last_error = 'Esperando conexión Modbus.'
        self.connection_issue = 'port_unavailable'
        self.connection_attempt = 0
        self.epoch = 0
        self.dynamic_block_supported = None
        self._block_timeouts = 0

    def _identity(self):
        status = os.stat(self.port)
        return status.st_dev,status.st_ino,status.st_rdev

    def _close_port(self):
        client, self.client = self.client, None
        try:
            if client is not None:
                sock = getattr(client,'socket',None)
                if sock is not None and getattr(sock,'is_open',False):
                    try:
                        fcntl.ioctl(sock.fileno(),termios.TIOCNXCL)
                    except OSError:
                        pass
                client.close()
        except OSError:
            pass  # El USB puede haberse retirado antes de cerrar el descriptor.
        finally:
            self.identity = None
            self.dynamic_block_supported = None
            if self.lock_fd is not None:
                lock_fd, self.lock_fd = self.lock_fd, None
                os.close(lock_fd)

    def _connected(self):
        sock = getattr(self.client,'socket',None)
        return bool(sock is not None and sock.is_open)

    def _ensure(self):
        now = time.monotonic()
        if self._connected():
            try:
                same = self.identity == self._identity()
            except OSError:
                same = False
            if not same:
                self._close_port()
                self.next_attempt = 0
            elif now < self.ready_at:
                raise CommunicationError('Esperando estabilización del puerto USB; todavía sin sincronizar.')
            else:
                return
        elif self.client is not None or self.lock_fd is not None:
            self._close_port()
        if now < self.next_attempt:
            raise CommunicationError(self.last_error)
        self.next_attempt = now+self.config.reconnect_seconds
        try:
            self.connection_issue = 'usb_missing'
            if not Path(self.port).exists():
                raise CommunicationError(f'Puerto {self.port} ausente; esperando USB.')
            self.connection_issue = 'port_unavailable'
            self.lock_fd = _open_port_lock(self.port)
            fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.client = serial_client(self.config)
            self.id_argument = device_argument(self.client)
            if not self.client.connect():
                raise CommunicationError(f'No se pudo abrir {self.port}; comprueba permisos y adaptador USB.')
            self.client.socket.exclusive = True
            fcntl.ioctl(self.client.socket.fileno(),termios.TIOCEXCL)
            self.identity = self._identity()
            self.epoch += 1
            self.ready_at = time.monotonic()+self.config.settle_seconds
        except Exception as exc:
            self.connection_attempt += 1
            self.last_error = f'Puerto {self.port} ocupado por otro comunicador.' if isinstance(exc, BlockingIOError) else str(exc)
            self._close_port()
            raise CommunicationError(self.last_error) from None
        if self.config.settle_seconds:
            self.connection_issue = 'settling'
            raise CommunicationError('Esperando estabilización del puerto USB; todavía sin sincronizar.')

    def _validate(self, response):
        if response is None:
            raise CommunicationError('Respuesta Modbus nula.')
        if getattr(response,'dev_id',self.config.device_id) != self.config.device_id:
            raise CommunicationError('Respuesta de otra dirección Modbus.')
        if response.isError():
            raise CommunicationError('Respuesta Modbus de excepción.')

    def read(self, address, count=1):
        if address == 0xC9 and count == 6:
            if self.dynamic_block_supported is False:
                return self._read_dynamic_registers()
            if self._block_timeouts < 2:
                try:
                    values = self._read(address,count)
                    self.dynamic_block_supported = True
                    self._block_timeouts = 0
                    return values
                except _DynamicBlockTimeout:
                    self._block_timeouts += 1
                    raise
                except _UnsupportedDynamicBlock:
                    pass
            # Respaldo del comunicador: C9/CA, CC y CD/CE; CB no se utiliza.
            # Algunos equipos no responden al bloque completo. Confirma los parciales
            # antes de fijar el respaldo y da una segunda oportunidad tras un microcorte.
            values = self._read_dynamic_registers()
            self.dynamic_block_supported = False
            self._block_timeouts = 0
            return values
        return self._read(address,count)

    def _read_dynamic_registers(self):
        return self._read(0xC9, 2) + [0] + self._read(0xCC, 1) + self._read(0xCD, 2)

    def _read(self, address, count=1):
        self._ensure()
        try:
            self.connection_attempt += 1
            self.connection_issue = 'no_response'
            response = self.client.read_holding_registers(address=address,count=count,
                **{self.id_argument:self.config.device_id})
            if response is not None:
                self.connection_issue = 'invalid_response'
            if (address == 0xC9 and count == 6 and response is not None
                    and getattr(response, 'dev_id', self.config.device_id) == self.config.device_id
                    and response.isError() and getattr(response, 'exception_code', None) in (1, 2, 3)):
                raise _UnsupportedDynamicBlock('El programador no admite la lectura conjunta de los registros dinámicos.')
            self._validate(response)
            if not hasattr(response,'registers') or len(response.registers) != count:
                raise CommunicationError('Número de registros Modbus incorrecto.')
            if any(type(value) is not int or not 0 <= value <= 65535 for value in response.registers):
                raise CommunicationError('Valor de registro Modbus incorrecto.')
            self.connection_issue = None
            return [value-65536 if value & 0x8000 else value for value in response.registers]
        except _UnsupportedDynamicBlock:
            raise
        except Exception as exc:
            detail = str(exc)
            error = (_DynamicBlockTimeout if address == 0xC9 and count == 6
                     and self.connection_issue == 'no_response' else CommunicationError)
            if 'No response received after ' in detail:
                detail = 'El programador no responde por RS485. El panel seguirá intentando leer su estado.'
            self.last_error = f'Lectura Modbus fallida: {detail}'
            self._close_port()
            self.next_attempt = time.monotonic()+self.config.reconnect_seconds
            raise error(self.last_error) from None

    def probe_response(self):
        """Probar respuesta y valores CJD sin enviar ninguna escritura."""
        try:
            step, state = self._read(0xC9, 2)
            memory = self._read(0xA0)[0]
            scale = self._read(0xA3)[0]
        except CommunicationError:
            return self.connection_issue or 'invalid_response'
        if not 1 <= step <= 20 or state not in (0, 1, 2) or not 1 <= memory <= 4 or scale != 0:
            return 'invalid_response'
        return None

    def write(self, address, values):
        integer(address, 'Dirección del registro Modbus', 0, 65535)
        integer(len(values), 'Cantidad de registros Modbus', 1, min(123, 65536 - address))
        for value in values:
            integer(value, 'Valor del registro Modbus', -32768, 65535)
        # Nunca abrir/reconectar desde una escritura: primero debe sincronizar lectura.
        if not self._connected() or time.monotonic()<self.ready_at:
            raise CommunicationError('Puerto no sincronizado para escribir; no se envió la orden.')
        attempted = False
        try:
            if self.identity != self._identity():
                raise CommunicationError('El dispositivo USB cambió antes de escribir.')
            encoded = [v & 0xffff for v in values]
            attempted = True
            response = self.client.write_registers(address=address, values=encoded,
                                                   **{self.id_argument: self.config.device_id})
            self._validate(response)
            if response.address != address or response.count != len(values):
                raise CommunicationError('ACK Modbus incorrecto.')
        except Exception as exc:
            prefix = 'Escritura no confirmada' if attempted else 'Escritura no enviada'
            self.last_error = f'{prefix}: {exc}'
            self._close_port()
            # Permitir la relectura inmediata del worker, nunca el reenvío de la escritura.
            self.next_attempt = 0
            raise CommunicationError(self.last_error) from None

    def simulate(self, action):
        raise ValueError('Las herramientas del simulador están desactivadas en modo físico.')

    def close(self):
        self._close_port()
