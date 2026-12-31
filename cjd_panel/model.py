"""Validación de curvas y fechas UTC, independiente del transporte."""
from datetime import datetime, timezone
from unicodedata import category


MAX_PROFILE_TEMPERATURE = 1200


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name}: introduce un entero entre {low} y {high}.")
    return value


def memory_pairs(segments):
    """Validate captured registers without treating them as a runnable profile."""
    if not isinstance(segments, list) or len(segments) != 20:
        raise ValueError("Una memoria debe contener 20 puntos C01–C20.")
    pairs = []
    for i, point in enumerate(segments, 1):
        if isinstance(point, dict):
            temperature, minutes = point.get('temperature'), point.get('minutes')
        elif isinstance(point, (list, tuple)) and len(point) == 2:
            temperature, minutes = point
        else:
            raise ValueError(f"Punto {i} incorrecto.")
        pairs.append([integer(temperature, f"C{i:02}", -32768, 32767),
                      integer(minutes, f"t{i:02}", 0, 32767)])
    return pairs


def profile(data, *, max_temperature=MAX_PROFILE_TEMPERATURE):
    if not isinstance(data, dict):
        raise ValueError("El perfil debe ser un objeto.")
    name = data.get("name", "")
    notes = data.get("notes", "")
    if not isinstance(name, str):
        raise ValueError("El nombre es obligatorio y admite hasta 120 caracteres.")
    name = name.strip()
    if not name or len(name) > 120:
        raise ValueError("El nombre es obligatorio y admite hasta 120 caracteres.")
    if any(category(character) in ("Cc", "Cs") for character in name):
        raise ValueError("El nombre contiene caracteres de control o Unicode no válido.")
    if not isinstance(notes, str) or len(notes) > 4000:
        raise ValueError("Las notas admiten hasta 4000 caracteres.")
    if any(category(character) in ("Cc", "Cs") and character not in "\t\r\n" for character in notes):
        raise ValueError("Las notas contienen caracteres de control o Unicode no válido.")
    integer(max_temperature, "Temperatura máxima del perfil", 0, MAX_PROFILE_TEMPERATURE)
    segments = data.get("segments")
    if not isinstance(segments, list) or len(segments) != 20:
        raise ValueError("Una curva debe contener exactamente 20 puntos C01–C20.")
    clean = []
    for i, s in enumerate(segments, 1):
        if not isinstance(s, dict):
            raise ValueError(f"Punto {i} incorrecto.")
        clean.append({"temperature": integer(s.get("temperature"), f"C{i:02}", 0, max_temperature),
                      "minutes": integer(s.get("minutes"), f"t{i:02}", 0, 32767)})
    # El tiempo t_i corresponde a C_i -> C_(i+1), no a un mantenimiento implícito.
    if clean[-1]["minutes"] != 0:
        raise ValueError("t20 debe ser 0: el último punto no tiene transición siguiente.")
    if not any(s["minutes"] > 0 for s in clean[:-1]):
        raise ValueError("La curva necesita al menos una transición con tiempo positivo.")
    return {"name": name, "notes": notes, "segments": clean}
