# Home Assistant y las tarjetas de referencia

CJD Control Panel gestiona el horno desde el servidor Linux. Home Assistant puede recibir sus datos por MQTT, añadir automatizaciones y mostrar un resumen del taller. El panel web y Android funcionan también con MQTT desactivado.

## Qué cambió respecto a las tarjetas antiguas

| Área | CJD Control Panel 0.7.98 | Tarjetas antiguas de Home Assistant |
|---|---|---|
| Curvas | Biblioteca SQLite con favoritos, importación y exportación. El panel reutiliza una memoria que coincida con la curva elegida o propone cargarla en la memoria 4. | La tarjeta de curvas depende de los servicios `cjd9000p_curves` y de sensores de perfiles y memorias propios de la instalación original. |
| Control | Selector de hornos, elección desde la biblioteca, inicio programado, confirmación por Modbus y estado **Finalizado** hasta pulsar **OK**. | La tarjeta de control combina entidades antiguas, órdenes MQTT, `cjd9000p_curves.send_command` y, según la configuración, ayudantes de Telegram. |
| Historial | Cocciones en SQLite con programa y lecturas, comparación, tiempos de tramo, notas, fotos y repetición desde un programa guardado. | La tarjeta de historial consulta el backend WebSocket `cjd9000p_history`. Su comprobación de integridad también necesita un consumidor MQTT y una entidad de respuesta. |

Conservaría las tres tarjetas como referencia para instalaciones que ya tienen esos servicios. Para una instalación nueva, empezaría con una tarjeta **Entidades** de Home Assistant con PV, SV, estado y tramo, una **Gráfica de historial** para PV y SV y un enlace al panel CJD. Así puedes ver el horno junto a otros equipos del taller y abrir el panel para gestionar curvas, programar o comparar cocciones. [Tarjeta Entidades](https://www.home-assistant.io/dashboards/entities/) · [Gráfica de historial](https://www.home-assistant.io/dashboards/history-graph/)

## Conectar el horno por MQTT

1. Configura la integración MQTT de Home Assistant con tu broker.
2. Activa MQTT en el panel Linux con los datos del mismo broker, siguiendo la [guía de MQTT](MQTT.md). Si publicas desde varios paneles, asigna un `topic_prefix`, `client_id` y `device_id` distintos a cada uno. Puedes mantener el simulador con MQTT desactivado.
3. En **Ajustes → Dispositivos y servicios → MQTT**, abre el dispositivo **CJD Control Panel** y comprueba que muestra valores cuando el CJD responde. Si hay varios, nómbralos por horno en Home Assistant para distinguir sus entidades.
4. Si el dispositivo aparece pero sus sensores están indisponibles, comprueba los dos enlaces. `mqtt/availability` indica si el panel llega al broker. `modbus/availability` indica si el panel confirma lecturas del programador. Con Modbus caído puedes tener MQTT conectado y seguir sin temperaturas actuales.

[Documentación oficial de MQTT Discovery y disponibilidad](https://www.home-assistant.io/integrations/mqtt/)

## Automatizaciones y mandos disponibles

| Uso | Señal que puedes emplear |
|---|---|
| Consultar varios hornos o ver el taller de un vistazo | Discovery crea seis sensores por instancia. Temperatura real (PV), consigna (SV), tramo, contador del programador en minutos, memoria activa y estado. |
| Enviar un aviso de fin natural | Usa `coccion/event` y filtra `tipo: FIN`, `motivo: finalizado` y `confirmado: true`. Una parada manual también produce un evento FIN, con motivo `parado`. |
| Avisar de un corte durante la cocción | Guarda en Home Assistant el último estado válido y dispara el aviso tras un margen de tiempo si se pierde Modbus o MQTT mientras ese estado era **FUNCIONANDO** o **PAUSADO**. Así puedes distinguir pérdida del programador de pérdida del puente. |
| Ver una tendencia o registrar temperaturas con el resto del taller | El registrador de Home Assistant puede guardar el historial de las entidades PV y SV según su configuración. La copia de SQLite del panel conserva los datos de las cocciones, incluido el programa cuando está guardado. |
| Ejecutar un mando manual | Discovery ofrece **Iniciar memoria 1–4**, **Pausar**, **Reanudar** y **Parar**. El inicio se refiere a una memoria del programador. Para elegir una curva de la biblioteca o programar una hora, abre el panel CJD. |

Los botones MQTT se habilitan según la comunicación y el estado del CJD. Si integras mandos, reserva su uso para una intervención deliberada y comprueba el resultado observado. Para un panel compartido de consulta, empieza por las entidades de lectura. [Registrador de Home Assistant](https://www.home-assistant.io/integrations/recorder/) · [Órdenes, relectura y resultado MQTT](MQTT.md#órdenes-recibidas)

### Ejemplo de aviso de fin

El ejemplo crea una notificación en Home Assistant. Cambia el prefijo del tema por el de tu horno. Si envías avisos al móvil, puedes usar una acción de la app de Home Assistant en su lugar.

```yaml
alias: CJD · Cocción completada
triggers:
  - trigger: mqtt
    topic: horno/cjd9000p/coccion/event
conditions:
  - condition: template
    value_template: >-
      {% set evento = trigger.payload | from_json({}) %}
      {{ evento is mapping and evento.get('tipo') == 'FIN'
         and evento.get('motivo') == 'finalizado'
         and evento.get('confirmado') == true
         and evento.get('run_id') }}
actions:
  - action: persistent_notification.create
    data:
      title: Horno · Cocción completada
      message: El panel ha confirmado el fin de la cocción.
      notification_id: "cjd_horno_fin_{{ trigger.payload_json.run_id }}"
```

El evento puede llegar con retraso si el panel estuvo desconectado del broker. El identificador de notificación hace que una repetición del mismo evento actualice la entrada existente. Si lo adaptas para enviar avisos al móvil, puedes deduplicar con `run_id` antes de enviar el aviso. [Disparador MQTT](https://www.home-assistant.io/triggers/mqtt/) · [Notificación persistente](https://www.home-assistant.io/integrations/persistent_notification/)

## Tarjetas de la instalación antigua

Los archivos de [tarjetas Home Assistant](../fuentes_referencia/tarjetas_homeassistant/) conservan la interfaz anterior. La distribución del panel incluye el JavaScript de referencia. Los servicios `cjd9000p_curves` y `cjd9000p_history` pertenecen a la instalación antigua y se necesitan por separado. MQTT Discovery añade entidades y el puente publica eventos y lecturas con `run_id`. Para alimentar el historial de la tarjeta se requiere el consumidor que escribía en su base de datos. El puente actual tampoco reenvía automáticamente todas las cocciones anteriores.

| Archivo | Tipo de tarjeta | Dependencias |
|---|---|---|
| `cjd9000p-curves-card-reference.js` | `custom:cjd9000p-curves-card-621` | `cjd9000p_curves.create_profile`, `update_profile`, `duplicate_profile`, `delete_profile` y `load_profile`, más sensores de perfiles y memorias. |
| `cjd9000p-control-card-reference.js` | `custom:cjd9000p-control-card-621` | Entidades de estado, curvas, eventos y comunicaciones. Usa `mqtt.publish` y `cjd9000p_curves.send_command`. |
| `cjd9000p-cocciones-card-reference.js` | `custom:cjd9000p-cocciones-card` | Backend `cjd9000p_history` y, para integridad, MQTT y una entidad como `sensor.cjd9000p_recuperacion_integridad`. |

### Registrar las tarjetas en una instalación compatible

1. Confirma los servicios, las entidades y el backend de historial de la tabla antes de cargar las tarjetas.
2. Copia los archivos que vayas a usar a `www/cjd/`, dentro de la configuración de Home Assistant.
3. En los recursos del panel, registra cada ruta, por ejemplo `/local/cjd/cjd9000p-curves-card-reference.js`, como módulo JavaScript. Después añade una tarjeta con el tipo correspondiente.
4. Ajusta las entidades de cada tarjeta a las de tu instalación. Empieza comprobando que se muestran datos del simulador. Los nombres ya configurados por defecto se pueden consultar en `setConfig` o en el constructor de cada archivo.

[Cómo carga Home Assistant sus tarjetas personalizadas](https://developers.home-assistant.io/docs/frontend/custom-ui/custom-card/)
