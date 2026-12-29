"""Whitelist of supported CJD register values, expressed as raw FC03/FC16 integers."""
import csv
from datetime import datetime
import io
import re

from .model import integer

# Code, lower bound, upper bound, discrete values (when applicable).
LIMITS = {
    'A0': ('SPC', 1, 4), 'A1': ('CYC', 0, 200), 'A2': ('Sn', 0, 16),
    'A4': ('dIL', -1999, 9999), 'A5': ('dIH', -1999, 9999), 'A6': ('FiLt', 0, 20),
    'A7': ('ScL', -1999, 9999), 'A9': ('CtrL', 0, 2), 'AA': ('oPt', 0, 1),
    'AB': ('dFct', 1, 2000), 'AC': ('SF', 0, 100), 'AD': ('oPL', 0, 1000),
    'AE': ('oPH', 0, 1000), 'AF': ('P', 1, 9999), 'B0': ('I', 0, 6000),
    'B1': ('d', 0, 3600), 'B2': ('t', 1, 120), 'B3': ('ALt', 0, 6),
    'B4': ('AL1', -1999, 9999), 'B6': ('AL3', -1999, 9999), 'B7': ('AL4', 0, 9999),
    'B8': ('ALP', 0, 2, (0, 2)), 'B9': ('ALr', 0, 2), 'BA': ('dF1', 1, 2000),
    'C1': ('CF', 0, 4111), 'C2': ('run', 0, 4212), 'C3': ('Loc', 0, 9999),
}
DIGITS = {'C1': (4, 1, 1, 1), 'C2': (4, 2, 1, 2)}
PAIRS = (('A4', 'A5'), ('AD', 'AE'))
TRANSFER_HEADER = ['CJD-9000P', 'configuracion-v1']
TRANSFER_COLUMNS = ['Registro', 'Parametro', 'Valor']
TRANSFER_ORIGINS = ('lectura', 'sin-confirmar', 'reconstruida', 'simulador')


def configuration_csv(oven, snapshot):
    """Portable settings only. Never include a USB path, credentials or program data."""
    registers = snapshot['registers']
    if registers.get('A3') != 0:
        raise ValueError('Solo se pueden transferir ajustes con la escala entera del panel (dP 0).')
    settings = {k: registers[k] for k in LIMITS}
    validate_settings(settings, settings)
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    writer.writerow([*TRANSFER_HEADER, 'Origen · ' + oven, snapshot['timestamp'], snapshot['origin']])
    writer.writerow(TRANSFER_COLUMNS)
    for k, value in settings.items():
        writer.writerow(['0x' + k, LIMITS[k][0], f'{value:04d}' if k in DIGITS else value])
    return out.getvalue().encode('utf-8-sig')


def parse_configuration_csv(text):
    if not isinstance(text, str) or not text or len(text.encode('utf-8')) > 16384:
        raise ValueError('Elige una configuración CJD en CSV de hasta 16 KB.')
    rows = csv.reader(io.StringIO(text.removeprefix('\ufeff')), strict=True)
    header = next(rows, [])
    if (len(header) != 5 or header[:2] != TRANSFER_HEADER or not header[2].startswith('Origen · ')
            or header[4] not in TRANSFER_ORIGINS or next(rows, []) != TRANSFER_COLUMNS):
        raise ValueError('Selecciona el CSV de configuración del CJD-9000P exportado desde el engranaje.')
    name = header[2].removeprefix('Origen · ').strip()
    if not name or len(name) > 120 or not name.isprintable():
        raise ValueError('Nombre de horno no válido.')
    try:
        if datetime.fromisoformat(header[3]).tzinfo is None:
            raise ValueError()
    except ValueError:
        raise ValueError('Fecha de configuración no válida.') from None
    settings = {}
    for row in rows:
        if len(row) != 3 or not re.fullmatch(r'0x[A-F0-9]{2}', row[0]):
            raise ValueError('Fila de configuración no válida.')
        key = row[0][2:]
        if key not in LIMITS or row[1] != LIMITS[key][0] or key in settings:
            raise ValueError('Parámetro desconocido, de solo lectura o repetido.')
        if not re.fullmatch(r'-?[0-9]{1,5}', row[2]):
            raise ValueError(f'El valor de {row[1]} debe ser un entero.')
        settings[key] = int(row[2])
    if settings.keys() != LIMITS.keys():
        raise ValueError('Faltan parámetros en la configuración.')
    return dict(name=name, timestamp=header[3], kind='import-' + header[4],
                registers=validate_settings(settings, settings))


def validate_settings(target, current):
    if not isinstance(target, dict) or not target or not target.keys() <= LIMITS.keys() & current.keys():
        raise ValueError('Hay parámetros desconocidos o de solo lectura.')
    for key, value in target.items():
        name, low, high, *choices = LIMITS[key]
        integer(value, name, low, high)
        if choices and value not in choices[0]:
            raise ValueError(f'{name} solo admite 0 o 2.')
        if key in DIGITS and any(int(d) > limit for d, limit in zip(f'{value:04d}', DIGITS[key])):
            raise ValueError(f'Combinación de dígitos de {name} no válida.')
    final = current | target
    if target.keys() & {'A4', 'A5'} and final['A4'] >= final['A5']:
        raise ValueError('dIL debe ser inferior a dIH.')
    if target.keys() & {'AD', 'AE'} and final['AD'] > final['AE']:
        raise ValueError('oPL no puede superar oPH.')
    return target


def ordered_changes(target, current):
    changes = {key: value for key, value in target.items() if current[key] != value}
    # Expand an interval before moving its opposite end. Apply keyboard lock last.
    first = {hi for lo, hi in PAIRS if lo in changes and hi in changes and changes[lo] >= current[hi]}
    return sorted(changes, key=lambda k: (k == 'C3', k not in first, k))
