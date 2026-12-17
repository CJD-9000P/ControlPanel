"""Configuración local privada del despliegue; nunca se publica mediante la API."""
from dataclasses import asdict, dataclass
import json
import re
from urllib.parse import urlsplit
from pathlib import Path
from .model import integer


def panel_service(instance):
    if not isinstance(instance, str) or not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,29})?', instance):
        raise ValueError('El identificador del servicio debe usar minúsculas, números o guiones.')
    return f'cjd-panel-{instance}.service' if instance else 'cjd-panel.service'


@dataclass(frozen=True)
class PanelConfig:
    host: str = '127.0.0.1'
    port: int = 8080
    mqtt_enabled: bool = False
    auth_required: bool = False
    data_dir: str = 'data'
    mqtt_config: str = '.mqtt.json'
    modbus_config: str = '.modbus.json'
    auth_file: str = '.web-auth.json'
    instance: str = ''
    oven_name: str = ''
    peer_name: str = ''
    peer_url: str = ''
    fixed_serial_port: str = ''
    dedicated_mode: str = ''
    tailscale_proxy_port: int | None = None

    def __post_init__(self):
        panel_service(self.instance)
        for label in (self.oven_name, self.peer_name):
            if not isinstance(label, str) or len(label) > 48 or (label and not label.isprintable()):
                raise ValueError('Nombre de horno no válido.')
        if not isinstance(self.peer_url, str) or len(self.peer_url) > 512:
            raise ValueError('Dirección del otro horno no válida.')
        if self.peer_name or self.peer_url:
            if not self.oven_name.strip() or not self.peer_name.strip() or not self.peer_url.isprintable():
                raise ValueError('Indica el nombre de este horno y el nombre y dirección del otro.')
            if self.peer_name.casefold() == self.oven_name.casefold():
                raise ValueError('Usa un nombre distinto para cada horno.')
            address = urlsplit(self.peer_url)
            if (address.scheme not in ('http', 'https') or not address.hostname
                    or address.username is not None or address.password is not None
                    or address.path not in ('', '/') or address.query or address.fragment
                    or address.port == 0 or any(c.isspace() or c == chr(92) for c in self.peer_url)):
                raise ValueError('La dirección del otro horno debe ser una URL HTTP o HTTPS sin ruta ni credenciales.')
        if self.dedicated_mode not in ('', 'simulator', 'physical'):
            raise ValueError('Dedica la instalación al simulador o al programador físico.')
        if not isinstance(self.fixed_serial_port, str):
            raise ValueError('Puerto USB no válido.')
        if self.fixed_serial_port:
            stable = re.fullmatch(r'/dev/serial/by-(?:id|path)/[^/\s\x00-\x1f]+', self.fixed_serial_port)
            dedicated_usb = self.dedicated_mode == 'physical' and re.fullmatch(
                r'/dev/tty(?:USB|ACM)[0-9]+', self.fixed_serial_port)
            if not (stable or dedicated_usb):
                raise ValueError('Asigna un adaptador con una ruta /dev/serial/by-id/ o /dev/serial/by-path/.')
        if self.dedicated_mode == 'physical' and not self.fixed_serial_port:
            raise ValueError('Asigna un adaptador fijo al horno físico.')
        if self.host not in ('127.0.0.1','0.0.0.0','localhost'):
            raise ValueError('Dirección HTTP no compatible.')
        integer(self.port,'Puerto HTTP',1024,65535)
        if self.tailscale_proxy_port is not None:
            integer(self.tailscale_proxy_port, 'Puerto local PROXY de Tailscale', 1024, 65535)
        if type(self.mqtt_enabled) is not bool or type(self.auth_required) is not bool:
            raise ValueError('Opciones de configuración no válidas.')
        for name in ('data_dir','mqtt_config','modbus_config','auth_file'):
            value=getattr(self,name)
            if not isinstance(value,str) or not value or any(c in value for c in '\0\n\r'):
                raise ValueError('Ruta de configuración no válida.')

    @property
    def service_unit(self):
        return panel_service(self.instance)

    def resolve(self,root,name):
        path=Path(getattr(self,name)).expanduser()
        return path if path.is_absolute() else Path(root)/path

    def as_dict(self):
        data = asdict(self)
        if self.tailscale_proxy_port is None:
            del data['tailscale_proxy_port']
        return data

    @classmethod
    def read(cls,path):
        try:
            file=Path(path)
            if file.stat().st_size>65536:raise ValueError('Archivo demasiado grande')
            return cls(**json.loads(file.read_text()))
        except (OSError,ValueError,TypeError):
            raise ValueError('No se pudo leer la configuración privada del panel.') from None
