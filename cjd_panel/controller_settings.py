"""Whitelist of supported CJD register values, expressed as raw FC03/FC16 integers."""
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
