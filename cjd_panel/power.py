"""Observación local de la alimentación del servidor, independiente del bus RTU."""
import logging
from pathlib import Path
import threading
import time


def read_power(root=Path('/sys/class/power_supply')):
    def read(device, name):
        try:
            return (device/name).read_text().strip()
        except (OSError, UnicodeError):
            return None

    try:
        devices = list(root.iterdir())
    except OSError:
        return None
    mains, batteries = [], []
    for device in devices:
        kind = read(device, 'type')
        if kind == 'Mains':
            mains.append(read(device, 'online'))
        elif kind == 'Battery' and read(device, 'present') != '0' and read(device, 'scope') != 'Device':
            raw = read(device, 'capacity')
            if raw and raw.isascii() and raw.isdigit() and 0 <= int(raw) <= 100:
                batteries.append(int(raw))
    if not mains and not batteries:
        return None
    external = True if '1' in mains else False if mains and set(mains) == {'0'} else None
    return dict(external=external, battery_percent=min(batteries, default=None))


class PowerMonitor(threading.Thread):
    def __init__(self, worker):
        super().__init__(name='server-power', daemon=True)
        self.worker = worker
        self.stop_event = threading.Event()
        self.previous = None
        self.since = None
        self.warning = None

    def observe(self, sample):
        with self.worker.lock:
            self.worker.power = sample
            firing = self.worker.active
        if not sample or sample['external'] is None:
            return
        external, percent = sample['external'], sample['battery_percent']
        now = time.monotonic()
        suffix = '' if percent is None else f' Batería del servidor al {percent} %.'
        if external != self.previous:
            if external:
                if self.previous is False:
                    elapsed = round(now-self.since)
                    self.worker.store.event('power_restored', 'system',
                        f'El servidor vuelve a tener alimentación externa tras {elapsed//60} min {elapsed%60} s observados.'+suffix, firing)
                self.warning = None
            else:
                self.worker.store.event('power_lost', 'system',
                    'Servidor sin alimentación externa. Comprueba el suministro del horno.'+suffix, firing)
                self.since = now
            self.previous = external
        if not external and percent is not None:
            level = 10 if percent <= 10 else 20 if percent <= 20 else None
            if level and (not self.warning or level < self.warning):
                self.worker.store.event('battery_low', 'system',
                    f'Batería del servidor al {percent} %. Puede interrumpirse el registro de la cocción.', firing)
                self.warning = level

    def run(self):
        while not self.stop_event.is_set():
            try:
                self.observe(read_power())
            except Exception:
                logging.getLogger(__name__).exception('Fallo al comprobar la alimentación del servidor')
            self.stop_event.wait(5)
