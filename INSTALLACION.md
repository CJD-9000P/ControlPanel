# Instalar el servidor Python de CJD Control Panel

## Antes de empezar

Para el horno real necesitas el **programador CJD‑9000P**, un **convertidor RS485–USB** y un **equipo Linux junto al programador**. Instala el servidor en ese equipo y conecta allí el adaptador. El simulador permite hacer una primera prueba sin equipo físico.

Si solo vas a usar el navegador en el propio Linux, basta el acceso local. El puerto habitual del panel físico es **8080**. El simulador dedicado usa **8090** por defecto. Para entrar desde otro dispositivo, usa una dirección accesible por LAN o Tailscale. En Android puedes escribir solo la IP para buscar ambos puertos. Si accedes desde el navegador del móvil, añade `/movil`. [Acceso por red](docs/ACCESO_RED.md) · [Android](docs/ANDROID.md)

## Asistente de instalación

Desde la carpeta del paquete descomprimido, como usuario normal:

```bash
./instalar.sh
```

En Fedora utiliza `./instalar-fedora.sh` y sigue la [guía específica](docs/FEDORA.md), que incluye permisos USB y firewalld opcionales. Fedora Atomic/Silverblue necesita otro procedimiento, pendiente de comprobar.

El asistente pregunta carpeta de destino, activación de MQTT (IP/nombre, puerto, usuario, contraseña y TLS), acceso local o desde la red, puerto HTTP, contraseña web opcional, soporte Modbus USB y servicio con arranque automático. Muestra las opciones para confirmar antes de instalar. No muestra ni pasa contraseñas en argumentos de procesos. Puedes conservar las credenciales existentes al actualizar.

Requiere Linux y Python 3.11 o posterior. Si faltan Python, SQLite, SSL o venv, el lanzador ofrece instalar paquetes mediante apt en Debian/Ubuntu o dnf en Fedora, usando sudo solo para los paquetes del sistema. La instalación de la aplicación y su servicio se realizan con el usuario normal. El proyecto se ejecuta en Debian y Fedora. El instalador específico de Fedora tiene su propia guía. La instalación integral del asistente en Ubuntu sigue pendiente de comprobar.

El servidor HTTP y SQLite están incluidos en Python: no necesitan Apache, nginx, PostgreSQL ni un servicio de base de datos. Se crea `.venv` aislado. Solo se descargan las dependencias opcionales elegidas, con versiones y hashes fijados en los requisitos y `installer-wheels.json`. pip es herramienta de instalación; no es necesario para ejecutar el modo básico.

Los ajustes quedan en `.panel.json`; MQTT en `.mqtt.json`; la contraseña web se guarda como hash PBKDF2 salado en `.web-auth.json`. Los tres archivos tienen permisos 0600 y se excluyen de Git y del paquete. La contraseña MQTT debe guardarse para autenticarse contra el broker. No se incorporan los secretos ni los datos de la máquina desde la que se distribuye el instalador. HTTP no cifra el tráfico; para acceso fuera de la red de confianza utiliza un túnel o un proxy HTTPS.

Una instalación nueva que permite cambiar de modo arranca en el simulador. En ese caso, **Conexión** permite elegir el adaptador detectado después de instalar el soporte USB. En un horno físico dedicado se asigna el adaptador al instalarlo. El simulador dedicado tiene su propia URL. Usa el selector de hornos para abrir otro panel. Consulta [cómo identificar y asignar el adaptador](docs/MODBUS_USB.md).

Una actualización conserva el modo existente. La base se inicializa en `data/cjd.sqlite3`. Si ya existe, el instalador guarda una copia consistente `data/cjd.pre-install-*.bak` antes de abrirla y conserva las curvas y cocciones.

Para actualizar una carpeta que está funcionando, detén primero el panel:

```bash
systemctl --user stop cjd-panel.service
./instalar.sh
```

Selecciona su carpeta y conserva la opción de servicio si ya lo tenía. El asistente rechaza actualizar datos usados por un proceso activo y no sustituye un servicio que pertenezca a otra carpeta. Si la instalación falla, corrige la causa y repítela; no se anuncia como completa. Guarda también una copia externa de `data` y los archivos privados antes de actualizar.

El servicio systemd de usuario usa el entorno `.venv`, respeta contraseña, puerto y MQTT del asistente, se habilita y se comprueba mediante `/healthz`. Para arrancar sin iniciar sesión requiere `Linger=yes`. El instalador intenta habilitarlo; si el sistema exige administrador muestra el comando exacto pendiente (`sudo loginctl enable-linger USUARIO`). No configura el arranque del contenedor en Proxmox ni abre automáticamente el navegador.

Sin servicio, inicia con `./iniciar.sh` desde la carpeta instalada. Con servicio:

```bash
systemctl --user status cjd-panel.service
journalctl --user -u cjd-panel.service
```

Abre `http://localhost:PUERTO` en el equipo instalado, o `http://IP_DEL_EQUIPO:PUERTO` si elegiste acceso por red. Sin MQTT la aplicación funciona igualmente.

Para instalación sin Internet, prepara en otro equipo los wheels exactos enumerados en `installer-wheels.json` y ejecuta `./instalar.sh --wheelhouse /ruta/wheels`. Se comprueban sus hashes igualmente; los paquetes del sistema deben estar ya disponibles.

## Lanzador descargable y requisitos mínimos

En una copia local del proyecto puedes comprobar sin instalar ni descargar:

```bash
./bin/instalar-cjd.sh --check
```

Para descargar el lanzador publicado y abrir el asistente desde una terminal Bash, con curl disponible, una sola línea:

```bash
bash -c 'f=$(mktemp) && curl -fL https://raw.githubusercontent.com/CJD-9000P/ControlPanel/main/bin/instalar-cjd.sh -o "$f" && sh "$f"'
```

Usa tu usuario normal, sin sudo. Evita `curl | sh`: el asistente necesita conservar la entrada del teclado para sus preguntas. El lanzador comprueba Linux, Fedora/Debian/Ubuntu, usuario sin privilegios y ausencia de Atomic/Silverblue; verifica curl, tar, mktemp y Python >=3.11 con SQLite, SSL y venv. Si faltan paquetes ofrece instalarlos con apt o DNF, con elevación puntual. El comando de descarga inicial necesita curl y mktemp; si faltan, un administrador debe instalarlos antes. systemd es necesario solo si eliges servicio; MQTT y USB conservan sus opciones del asistente. No se fija un mínimo de RAM o disco no medido.

Descarga el código de su propia rama `version/VERSION`, comprueba la versión sin ejecutar el Python descargado y abre el asistente. Los temporales se conservan para diagnóstico. No ejecuta el panel, no modifica credenciales ni conecta al horno antes de las opciones y confirmaciones del asistente. Si falta la publicación de esa versión o falla la descarga, no instala. HTTPS y comprobación de versión no equivalen a una firma criptográfica del paquete.

`python3 packaging/generate_launcher.py` genera el archivo en `bin` a partir de `packaging/instalar-cjd.sh.in`. `python3 packaging/build.py` lo llama automáticamente. La versión sale exclusivamente de `cjd_panel/__init__.py`: si coincide con la del archivo generado, no lo reescribe ni cambia su fecha, aunque cambie la plantilla. Para publicar cambios del lanzador hay que incrementar la versión. El flujo de publicación debe subir el código y crear su rama de versión antes de anunciar el comando de instalación.


## Actualizar desde el panel

Con el servicio de usuario instalado, **Actualizar programa** aparece en la barra superior cuando el panel detecta una versión nueva y confirma que el programador está parado, comunicado y sin una cocción programada. La consulta de versiones necesita Internet en el PC del panel. Durante las pruebas, el servicio admite la actualización desde la red privada o Tailscale aunque el panel esté configurado sin contraseña. Abre la dirección raíz del panel. Si hay una contraseña configurada, sigue siendo necesaria.

Con el **horno apagado**, abre **Ajustes → Actualizaciones** y busca una versión nueva. Desde la 0.7.130, **Actualizar sin Modbus** aparece si el panel registró **Parado** antes de perder la comunicación y no hay cocciones abiertas, programadas ni pendientes de aceptar con **OK**. Comprueba el nombre del horno y la hora de la última lectura. Confirma solo si sabes que está apagado. **Nunca actualices durante una cocción, aunque esté en pausa.** Si vuelve la comunicación, se invalida la confirmación.

Desde la 0.7.134, **Actualizar sin programador** se ofrece en una instalación sin lecturas del equipo físico si falta el puerto USB configurado y no hay cocciones abiertas o programadas. Confirma la ausencia del programador en la tarjeta de ese panel. Si vuelve a aparecer el puerto antes de instalar, el servidor vuelve a comprobar el estado. Android necesita la 0.4.35 para mostrar la opción.

Para instalar por primera vez una versión que admita ese caso, usa el instalador de terminal. Si ese panel ya trabajó con un programador, el flujo de desconexión sigue requiriendo haber confirmado **Parado**.

Al confirmar, el servicio descarga el código publicado, repite las comprobaciones y guarda una copia de SQLite en el directorio de datos. Después reinicia el panel y comprueba la versión instalada. Si la versión requiere cambiar dependencias o el panel se ejecuta manualmente, usa el instalador de terminal. Los errores de aplicación se registran en `journalctl --user -u cjd-panel-update.service`.

## Comprobar el acceso y resolver fallos

Si el panel abre en el servidor pero falla desde otro dispositivo, consulta [Acceso por red local y Tailscale](docs/ACCESO_RED.md). Incluye el caso de publicar el 8080 por Tailscale y mantener el puerto PROXY interno aparte. Si el panel abre y el horno aparece sin comunicación, consulta [Solución de problemas](docs/DIAGNOSTICO.md).
