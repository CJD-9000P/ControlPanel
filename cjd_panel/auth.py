"""Contraseña web: hash salado, comparación segura y caché limitada de aciertos."""
import base64
from collections import OrderedDict
import hashlib
import hmac
import json
import os
from pathlib import Path
import threading
import time

ITERATIONS=600000
PROTECTED_ACTIONS = frozenset(('apply_configuration', 'run', 'run_library', 'repeat_firing',
                               'schedule_start', 'reschedule_start', 'resume'))


def password_record(password):
    if not isinstance(password,str) or not 8<=len(password)<=1024:
        raise ValueError('La contraseña debe tener entre 8 y 1024 caracteres.')
    try:
        encoded = password.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError('La contraseña contiene texto Unicode no válido.') from exc
    salt=os.urandom(16)
    digest=hashlib.pbkdf2_hmac('sha256',encoded,salt,ITERATIONS)
    return dict(algorithm='pbkdf2_sha256',iterations=ITERATIONS,salt=salt.hex(),digest=digest.hex())


def validate_record(record):
    try:
        if record['algorithm']!='pbkdf2_sha256' or type(record['iterations']) is not int or not 100000<=record['iterations']<=2000000:
            raise ValueError('Hash no compatible')
        if len(bytes.fromhex(record['salt']))!=16 or len(bytes.fromhex(record['digest']))!=32:
            raise ValueError('Hash incompleto')
        return dict(record)
    except (KeyError,TypeError,ValueError):
        raise ValueError('Archivo de contraseña web no válido.') from None


def read_record(path):
    try:
        file=Path(path)
        if file.stat().st_size>4096:raise ValueError('Archivo demasiado grande')
        return validate_record(json.loads(file.read_text()))
    except (OSError,TypeError,ValueError):
        raise ValueError('No se pudo leer la contraseña web configurada.') from None


def supplied_password(header):
    if not isinstance(header,str):return None
    if header.startswith('Bearer '):return header[7:]
    if header.startswith('Basic '):
        try:
            value=base64.b64decode(header[6:],validate=True).decode('utf-8')
            user,sep,password=value.partition(':')
            return password if sep and not user else None
        except (ValueError,UnicodeError):pass
    return None


class PasswordVerifier:
    def __init__(self,record):
        self.record=validate_record(record)
        self.cache=OrderedDict()
        self.lock=threading.Lock()

    def verify(self,candidate):
        if not isinstance(candidate,str) or not 1<=len(candidate)<=1024:return False
        try:
            encoded = candidate.encode('utf-8')
        except UnicodeEncodeError:
            return False
        key=hashlib.sha256(encoded).digest()
        now=time.monotonic()
        with self.lock:
            if self.cache.get(key,0)>now:return True
        digest=hashlib.pbkdf2_hmac('sha256',encoded,
            bytes.fromhex(self.record['salt']),self.record['iterations'])
        ok=hmac.compare_digest(digest,bytes.fromhex(self.record['digest']))
        if ok:
            with self.lock:
                self.cache[key]=now+300
                self.cache.move_to_end(key)
                while len(self.cache)>16:self.cache.popitem(last=False)
        return ok


def action_record(secret):
    if not isinstance(secret, str) or not 4 <= len(secret) <= 128:
        raise ValueError('La clave de órdenes debe tener entre 4 y 128 caracteres.')
    return password_record('cjd-action-v1:' + secret)


class ActionAccess:
    """A fresh check per action; bounded attempts shared by all clients of this panel."""
    def __init__(self, path, web, token):
        self.pin = PasswordVerifier(read_record(path)) if path and path.exists() else None
        self.web, self.token = web, token
        self.kind = 'pin' if self.pin else 'password' if web or token else 'unset'
        self.failed = []
        self.lock = threading.Lock()

    def verify(self, secret):
        if not isinstance(secret, str) or not 1 <= len(secret) <= 1024:
            return False
        try:
            encoded = secret.encode('utf-8')
        except UnicodeEncodeError:
            return False
        with self.lock:
            now = time.monotonic()
            self.failed = [stamp for stamp in self.failed if stamp > now-300]
            if len(self.failed) >= 5:
                raise ValueError('Demasiados intentos. Espera cinco minutos antes de volver a intentarlo.')
            if self.pin:
                ok = self.pin.verify('cjd-action-v1:' + secret)
            elif self.web:
                ok = self.web.verify(secret)
            else:
                ok = bool(self.token) and hmac.compare_digest(self.token.encode(), encoded)
            if ok:
                self.failed.clear()
            else:
                self.failed.append(now)
            return ok


if __name__ == '__main__':
    import argparse
    import getpass
    import tempfile
    parser = argparse.ArgumentParser(description='Establece la clave de órdenes de una instancia CJD.')
    parser.add_argument('data', type=Path)
    folder = parser.parse_args().data.resolve()
    if not (folder/'cjd.sqlite3').is_file():
        parser.error('Selecciona el directorio de datos de una instancia instalada.')
    secret = getpass.getpass('Nueva clave de órdenes: ')
    if secret != getpass.getpass('Repite la clave: '):
        parser.error('Las claves no coinciden.')
    record = action_record(secret)
    with tempfile.NamedTemporaryFile(mode='w', dir=folder, delete=False) as tmp:
        json.dump(record, tmp)
    os.replace(tmp.name, folder/'.action-auth.json')
    print('Clave guardada. Reinicia el servicio cuando el horno esté parado.')
