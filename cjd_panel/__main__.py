import argparse
from contextlib import ExitStack
from dataclasses import replace
import fcntl
from ipaddress import ip_address
import os
import math
import json
from pathlib import Path
import signal
import sys
from threading import Thread
from . import __version__
from .config import PanelConfig
from .auth import read_record
from .modbus import SimulatedRTU
from .serial_adapter import PhysicalRTU, SerialConfig, available_serial_ports, serial_dependencies_available
from .store import Store
from .worker import Worker
from .power import PowerMonitor
from .server import Application, serve, serve_tailscale_proxy
from .updater import ProgramUpdater


def main():
    parser = argparse.ArgumentParser(description="CJD Control Panel · simulador o Modbus RTU/USB")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--no-auth", action="store_true", help="Permitir acceso sin contraseña, también por LAN")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--segment-seconds", type=float, default=30, help="Duración real de cada tramo simulado")
    parser.add_argument('--mqtt-config', type=Path, help='Archivo privado MQTT opcional')
    parser.add_argument('--no-mqtt', action='store_true', help='Desactivar MQTT y usar solo el panel local')
    parser.add_argument('--modbus-config',type=Path,help='Configuración serie opcional; por defecto /dev/ttyUSB1, 9600 8N2, dirección 1')
    parser.add_argument('--config',type=Path,default=Path('.panel.json'),help='Configuración privada generada por el instalador')
    args = parser.parse_args()
    configured=args.config.exists()
    try:
        settings=PanelConfig.read(args.config) if configured else PanelConfig()
        base=args.config.resolve().parent
        args.host=args.host if args.host is not None else settings.host
        args.port=args.port if args.port is not None else settings.port
        if settings.tailscale_proxy_port == args.port:
            raise ValueError('El puerto PROXY de Tailscale debe ser distinto del puerto HTTP.')
        args.data_dir=args.data_dir or settings.resolve(base,'data_dir')
        args.mqtt_config=args.mqtt_config or settings.resolve(base,'mqtt_config')
        args.modbus_config=args.modbus_config or settings.resolve(base,'modbus_config')
        auth_record=read_record(settings.resolve(base,'auth_file')) if configured and settings.auth_required and not args.no_auth else None
        serial_config = SerialConfig.read(args.modbus_config) if args.modbus_config.exists() else SerialConfig()
        if settings.fixed_serial_port:
            serial_config = replace(serial_config, port=settings.fixed_serial_port)
    except ValueError as exc:
        parser.error(str(exc))
    mqtt_config = None
    if not args.no_mqtt and (not configured or settings.mqtt_enabled) and args.mqtt_config.exists():
        from .mqtt_bridge import MQTTConfig
        try:
            mqtt_config = MQTTConfig.read(args.mqtt_config)
        except ValueError as exc:
            parser.error(str(exc))
    token = None if args.no_auth or configured else os.environ.get("CJD_ACCESS_TOKEN")
    anonymous=args.no_auth or configured and not settings.auth_required
    if not anonymous and not auth_record and args.host not in ("127.0.0.1", "localhost") and (not token or len(token) < 20):
        parser.error("Configura CJD_ACCESS_TOKEN con al menos 20 caracteres o usa --no-auth para acceso sin contraseña.")
    if not math.isfinite(args.segment_seconds) or args.segment_seconds <= 0:
        parser.error("--segment-seconds debe ser positivo.")
    args.data_dir.mkdir(parents=True, exist_ok=True)
    with (args.data_dir / "service.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "Ya hay un servicio usando este directorio de datos.\n")
        settings_path = args.data_dir/'connection.json'
        mode = 'simulator'
        selected_port = None
        if settings_path.exists() and not settings.dedicated_mode:
            try:
                connection = json.loads(settings_path.read_text())
                mode = connection['mode']
                selected_port = connection.get('port')
                if selected_port is not None:
                    saved_config = replace(serial_config, port=selected_port)
                    if not settings.fixed_serial_port:
                        serial_config = saved_config
                if mode not in ('simulator','physical'):
                    raise ValueError('modo no válido')
            except (OSError,ValueError,KeyError,TypeError):
                parser.error('No se pudo leer el modo de conexión guardado.')
        if settings.dedicated_mode:
            mode = settings.dedicated_mode
        if settings.fixed_serial_port and mode == 'physical':
            selected_port = settings.fixed_serial_port

        stopping = False

        def stop(signum, frame):
            nonlocal stopping
            stopping = True

        def serve_until_stopped(listener):
            listener.timeout = 0.25
            while not stopping:
                listener.handle_request()

        def join_thread(thread):
            if thread.ident is not None:
                thread.join()

        def stop_worker():
            current_adapter = worker.adapter if worker is not None else adapter
            try:
                if worker is None or worker.thread.ident is None:
                    current_adapter.close()
                else:
                    try:
                        worker.close()
                    finally:
                        join_thread(worker.thread)
            finally:
                # The simulator may still be finishing a SQLite write after a close timeout.
                owned_adapter = worker.adapter if worker is not None else adapter
                if isinstance(owned_adapter, SimulatedRTU):
                    join_thread(owned_adapter.thread)

        def stop_power():
            power.stop_event.set()
            join_thread(power)

        def stop_updater():
            if updater is not None:
                updater.close()

        def adapter_factory(selected, port=None):
            if selected == 'simulator':
                return SimulatedRTU(segment_seconds=args.segment_seconds, store=store)
            return PhysicalRTU(replace(serial_config, port=port) if port else serial_config)

        def probe_factory(port):
            return PhysicalRTU(replace(serial_config, port=port, timeout=min(serial_config.timeout, 1)))

        def serial_ports():
            if settings.dedicated_mode == 'simulator':
                return []
            if settings.fixed_serial_port:
                return [settings.fixed_serial_port] if Path(settings.fixed_serial_port).exists() else []
            return available_serial_ports()

        with ExitStack() as lifetime:
            for sig in (signal.SIGTERM, signal.SIGINT):
                lifetime.callback(signal.signal, sig, signal.signal(sig, stop))
            store = Store(args.data_dir / "cjd.sqlite3")
            lifetime.callback(store.close)
            opened = False

            def record_close():
                if opened:
                    store.event('panel_closed', 'system', f'Panel cerrado · versión {__version__}.')

            lifetime.callback(record_close)
            updater = None
            with ExitStack() as services:
                services.callback(stop_updater)
                try:
                    adapter = adapter_factory(mode, selected_port)
                    worker = None
                    services.callback(stop_worker)
                    worker = Worker(adapter, store,
                                    adapter_factory=adapter_factory, settings_path=settings_path,
                                    serial_ports=serial_ports, selected_port=selected_port,
                                    default_port=serial_config.port,
                                    probe_factory=probe_factory if not settings.dedicated_mode and serial_dependencies_available() else None,
                                    dedicated=bool(settings.dedicated_mode))
                    updater = ProgramUpdater.for_service(base, args.data_dir.resolve(), args.port, worker,
                                                         host=args.host, service=settings.service_unit)
                    power = PowerMonitor(worker)
                    services.callback(stop_power)
                    bridge = None
                    if mqtt_config:
                        from .mqtt_bridge import MQTTBridge
                        bridge = MQTTBridge(worker, store, mqtt_config, args.data_dir/'mqtt-commands.sqlite3')
                        services.callback(bridge.close)
                    try:
                        app = Application(worker, store, token, args.host, bridge, auth_record, updater,
                                          oven_name=settings.oven_name, peer_name=settings.peer_name, peer_url=settings.peer_url,
                                          local_oven_switch=os.environ.get('CJD_LOCAL_OVEN_SWITCH') == '1')
                        services.callback(app.backups.close)
                        if app.oven_directory:
                            services.callback(app.oven_directory.close)
                        server = serve(app, args.host, args.port)
                        services.callback(server.server_close)
                    except OSError as exc:
                        parser.exit(1, f"No se puede abrir el servidor local: {exc}\n")
                    if (not anonymous and not auth_record and (not token or len(token) < 20)
                            and not ip_address(server.server_address[0]).is_loopback):
                        parser.exit(1, "La dirección HTTP real requiere autenticación.\n")
                    if stopping:
                        return 0
                    if settings.tailscale_proxy_port is not None:
                        try:
                            proxy = serve_tailscale_proxy(app, settings.tailscale_proxy_port)
                        except OSError as exc:
                            print(f'No se puede abrir el puerto local PROXY de Tailscale: {exc}', file=sys.stderr, flush=True)
                        else:
                            services.callback(proxy.server_close)
                            proxy_thread = Thread(target=serve_until_stopped, args=(proxy,), name='tailscale-proxy')
                            services.callback(join_thread, proxy_thread)
                            proxy_thread.start()
                    worker.start()
                    power.start()
                    app.backups.thread.start()
                    if bridge:
                        bridge.start()
                        print(f'MQTT opcional: {mqtt_config.host}:{mqtt_config.port} · {mqtt_config.topic_prefix}', flush=True)
                    print(f"CJD Control Panel {__version__} · http://{args.host}:{server.server_port}", flush=True)
                    print(f"Modo inicial: {mode}. Puerto físico configurado: {selected_port or serial_config.port}.", flush=True)
                    store.event('panel_opened', 'system', f'Panel iniciado · versión {__version__}.')
                    opened = True
                    serve_until_stopped(server)
                finally:
                    stopping = True
                    if updater is not None:
                        updater.stopping.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
