# MQTT opcional con Home Assistant

## Alcance actual

El servidor Linux publica las lecturas del CJD‑9000P o del simulador y puede recibir órdenes de un broker MQTT. El panel web local sigue funcionando si Home Assistant o el broker no están disponibles. El trabajador de Modbus gestiona las lecturas, escrituras, adaptación C01/PV y confirmación de las órdenes.

El prefijo predeterminado es `horno/cjd9000p`. Si sustituyes al comunicador histórico, detén su publicador antes de reutilizar esos temas. Si publicas varios hornos en el mismo broker, asigna un `topic_prefix`, `client_id` y `device_id` propios a cada instancia.

## Configuración privada y dependencia opcional

`.mqtt.json` contiene host, puerto y credenciales del broker. Queda fuera del repositorio y del paquete. En una instalación manual que necesite la dependencia opcional, ejecuta `python3 -m pip install --require-hashes -r requirements-mqtt.txt` dentro del entorno Python del panel. Una instalación con MQTT desactivado puede funcionar sin esa dependencia.

Copia `mqtt.example.json` como `.mqtt.json`, ajusta los valores y ejecuta `chmod 600 .mqtt.json`. La plantilla pública no contiene las credenciales reales. El esquema es:

```json
{
  "host": "IP_BROKER",
  "port": 1883,
  "username": "USUARIO_MQTT",
  "password": "CONTRASENA_MQTT",
  "topic_prefix": "horno/cjd9000p",
  "client_id": "cjd-control-panel-local",
  "discovery_prefix": "homeassistant",
  "device_id": "cjd9000p_local",
  "tls": false
}
```

Introduce las credenciales del broker MQTT. Con `tls: true` el cliente usa TLS y valida el certificado con las autoridades del sistema. Usa el puerto que el broker tenga configurado para TLS.

## Arranque

Si instalaste el panel como servicio, aplica la configuración en su carpeta de instalación y reinicia el servicio cuando el horno esté en reposo. La configuración privada del panel también controla si MQTT está habilitado. En un arranque manual, `--mqtt-config RUTA` permite elegir el archivo privado y `--no-mqtt` desactiva el puente aunque ese archivo exista.

El indicador MQTT aparece cuando está habilitado. Su estado es independiente de Modbus. Una caída de MQTT deja disponibles los mandos locales cuando Modbus sigue operativo. La API ofrece un resumen del estado de MQTT sin credenciales.

## Temas publicados

| Tema relativo a `horno/cjd9000p/` | Contenido |
|---|---|
| `state` | `timestamp`, `pv`, `sv`, `segmento`, `estado`, `estado_texto`, `finalizado`, `tiempo_cjd`, `memoria`, `mode` (`physical` o `simulator`) y versión |
| `config` | `curva`, `spc`, `cyc`, `dp`, modo y versión; retenido |
| `curva` | `memoria_activa`, cuatro `memorias` con 20 puntos `segmento`/`temperatura`/`tiempo`; retenido |
| `status` | Disponibilidad separada de MQTT/Modbus, modo y versión; retenido |
| `mqtt/availability` | `online`/`offline`; testamento MQTT y cierre ordenado |
| `modbus/availability` | `online` solo con lectura RTU completa y reciente; retenido |
| `coccion/event` | `INICIO`, `PAUSA`, `REANUDACION`, `FIN` con `run_id` y metadatos históricos; QoS 1 sin retención |
| `coccion/state` | Lecturas registradas de cocción con `run_id`; QoS 1 sin retención |
| `event` | Eventos locales/observados y `RESULTADO_ORDEN` con identificador, estado y resultado confirmado; no retenido |
| `controls/run/availability`, `controls/pause/availability`, `controls/resume/availability`, `controls/stop/availability` | Disponibilidad específica según estado RTU confirmado |

`state` se publica sin retención; una muestra antigua no convierte una desconexión en comunicación válida. Los sensores descubiertos expiran si dejan de recibir estado. Las memorias y configuración retenidas se acompañan siempre de disponibilidad; no sustituyen las relecturas RTU ni SQLite.

El tema `event` también publica los eventos del servidor `power_lost`, `power_restored`, `battery_low`, `connection_gap`, `possible_restart` y `schedule_recovered` cuando el puente está conectado. No se garantiza entrega si cae la red. Puedes consultar el último estado de alimentación en `/api/state?view=monitor`, campo `server_power`, con `external` y `battery_percent`. Un valor nulo indica falta de datos.

## Órdenes recibidas

**En el horno físico**, el panel rechaza `run` y `resume` por MQTT y publica ambos mandos como no disponibles. Para estas acciones usa el panel y confirma con la [clave de órdenes](USO_PYTHON.md#clave-de-órdenes). Nunca incluyas esa clave en un mensaje del broker. Se mantienen los datos, la pausa y la parada. En el simulador siguen disponibles las órdenes de inicio y reanudación.

| Tema relativo | `command` y datos |
|---|---|
| `run/set` | `run`, `memoria` explícita 1–4 |
| `pause/set` | `pause` |
| `resume/set` | `resume` |
| `stop/set` | `stop` |
| `curva/activa/set` | `seleccionar_curva`, `memoria` 1–4, solo PARADO |
| `curva/set` | `escritura_curva`, `memoria_destino` (o `memoria`) y 20 `segmentos` con `temperatura`/`tiempo`; solo carga y verifica, nunca inicia |
| `curvas/get` | `{}`; lectura por el worker y republicación de memorias |

Ejemplo de inicio (la fecha y el identificador deben generarse en el momento de pulsar):

```json
{
  "command": "run",
  "command_id": "IDENTIFICADOR_UNICO",
  "issued_at": "FECHA_ISO_CON_ZONA_HORARIA",
  "ttl_seconds": 30,
  "memoria": 1
}
```

Las acciones se publican con `retain=false`. Se rechazan retenidos, payloads inválidos, órdenes caducadas, fechas sin zona o demasiado futuras, RUN sin memoria y comandos incompatibles con el estado. TTL de 1 a 120 segundos, tolerancia futura de 15 segundos, como en el contrato histórico. El worker revalida caducidad y conexión antes de escribir; nunca repite una escritura por reconectar MQTT.

Un diario separado `data/mqtt-commands.sqlite3` conserva hasta 2048 identificadores durante 24 horas. Impide ejecutar un duplicado tras reiniciar; las órdenes pendientes de una ejecución anterior se marcan con resultado incierto y no se recuperan. Esta base es de deduplicación, no reemplaza la biblioteca/historial de `cjd.sqlite3`. La copia de seguridad del panel conserva perfiles e historial; el diario debe conservarse aparte si se traslada el servicio sin querer perder deduplicación.

Resultados: `accepted` significa recibida/encolada; `succeeded` solo se publica después de la relectura RTU; también existen `rejected`, `failed`, `duplicate` y `cancelled`. Si una escritura empezó y pierde confirmación, el resultado es incierto y no debe reenviarse automáticamente. La pérdida de MQTT cancela órdenes que todavía no habían empezado; una operación ya iniciada puede completarse y debe consultarse el estado observado.

## Home Assistant

Para instalar MQTT Discovery y distinguir sus dispositivos de las tarjetas antiguas, consulta [Integración con Home Assistant](HOME_ASSISTANT.md).

El dispositivo descubierto se llama **CJD Control Panel**. Incluye seis sensores y siete botones. Cada botón genera un identificador y hora nuevos y publica la orden sin retenerla. Las entidades combinan la disponibilidad de MQTT y Modbus. Los botones tienen además una disponibilidad ligada al estado del programador. El puente publica la configuración retenida al conectar y al recibir el anuncio de Home Assistant de que está en línea.

## Diagnóstico sin enviar órdenes

Desde la carpeta del panel, usa `python3 scripts/check_mqtt.py --config .mqtt.json` para comprobar autenticación y suscripción. Los ensayos de órdenes del script están destinados a un simulador aislado con su propio prefijo y sin hardware conectado.

## Eventos y lecturas de cocción

El puente publica eventos `tipo=INICIO/PAUSA/REANUDACION/FIN` y lecturas con `run_id` a partir de los datos guardados en SQLite. El registrador de la instalación antigua necesita su propio consumidor para guardar ese flujo.

INICIO contiene `run_id`, `timestamp`, `inicio`, `memoria`, `nombre_curva`, `perfil_id` y `segmentos` (`segmento`, `temperatura`, `tiempo`). El ID de perfil HA no se inventa: `perfil_id=null` mientras no exista un mapeo confirmado; `csv=null` porque la fuente local es SQLite y no existe el fichero del antiguo comunicador. Las lecturas contienen `run_id`, `timestamp`, `pv`, `sv`, `segmento`, `estado`, `estado_texto`, `tiempo_cjd` y memoria. FIN incluye `motivo`, `confirmado`, `descartada`, `clasificacion` y `ultima_lectura`.

Los mensajes se guardan en `mqtt_history_outbox` en la misma transacción que crea la sesión, guarda una lectura o la cierra. Solo se generan al activar el puente o para sesiones que ya se habían anunciado; el funcionamiento exclusivamente local no acumula una cola inútil. Una sesión activa se anuncia al habilitar MQTT, una sola vez. No se reenvía automáticamente todo el historial anterior a esta corrección ni se reconstruyen sesiones antiguas de HA.

La cola se envía ordenada en lotes, con QoS 1 y `retain=false`. Solo se elimina un elemento tras PUBACK. Si la confirmación tarda, se espera al mismo envío pendiente en lugar de publicar otra copia en cada iteración. Un corte justo después del PUBACK y antes del borrado todavía puede retransmitir: el `event_id` estable y el `run_id` permiten reconocerlo. Es entrega al menos una vez, no una garantía de inserción exactamente una vez en PostgreSQL/HA.

El esquema SQLite actual se define en `store.SCHEMA_VERSION`; la migración crea una copia consistente `cjd.sqlite3.pre-schema-N.bak (N es el esquema de destino)` antes de actualizar. Al reiniciar el simulador, una sesión pendiente se cierra con FIN no confirmado y motivo `servicio_reiniciado`; no se presenta como fin térmico natural. Los ensayos breves no se descartan automáticamente por estar fríos: el producto local los guarda como cocciones. Esto difiere deliberadamente de la heurística de falso arranque del comunicador histórico.

Si el broker permanece desconectado durante cocciones, la cola crece en disco hasta poder recibir las confirmaciones. Comprueba el espacio libre y la cola si mantienes MQTT habilitado. La API muestra `mqtt.history_pending`. Un valor cero significa que el broker confirmó la cola, no que el registrador HA haya aceptado las filas. Si HA sigue sin mostrarlas, se necesitan sus registros o el código del consumidor para comprobar sus validaciones concretas; el puente no accede ni modifica directamente esa base.

## Archivo privado y repositorio

IP (`host`), puerto (`port`), usuario (`username`) y contraseña (`password`) se leen exclusivamente de la configuración privada al activar MQTT; no se copian al código ni a la plantilla pública. `.gitignore` excluye `.mqtt.json`. El generador de paquetes excluye expresamente ese nombre aunque aparezca dentro de fuentes y distribuye `mqtt.example.json` como guía. La configuración ya existente no se sobrescribe. Para aplicar cambios de conexión hay que reiniciar el servicio; el código no recarga credenciales durante una cocción.

## Origen de la comunicación

En un panel con modos intercambiables, **Conexión** permite elegir el adaptador o el simulador. Un panel dedicado conserva el origen asignado al instalarlo. Cada panel tiene su propia configuración MQTT. La telemetría identifica el modo actual y el historial conserva el origen de cada sesión. El indicador MQTT solo aparece si está habilitado y se muestra por separado de Modbus. [Conexión Modbus USB](MODBUS_USB.md)

Cuando el panel confirma el término natural de una cocción, `state` publica `estado_texto: FINALIZADO` y `finalizado: true` hasta que se pulsa **OK**. El campo numérico `estado` conserva la lectura del controlador, 0 durante ese periodo. El historial publica el evento `FIN` con motivo `finalizado` para el fin natural y `parado` para una detención manual.
