# Home Assistant y las tarjetas de referencia

El panel Python y Android funcionan de forma autónoma. Si ya tienes Home Assistant y quieres integrar el horno, empieza por **MQTT Discovery**.

## Integración que ofrece el panel actual

1. Configura la integración MQTT de Home Assistant con tu broker.
2. Activa MQTT en el panel Linux con los datos del mismo broker, según la [guía de MQTT](MQTT.md).
3. Comprueba que el dispositivo CJD aparece en la integración MQTT y que llegan sus sensores. Añade al panel de Home Assistant las entidades que quieras consultar. Si tienes varias instancias, usa identificadores y prefijos MQTT distintos.

[Documentación oficial de MQTT en Home Assistant](https://www.home-assistant.io/integrations/mqtt/)

## Tarjetas de la instalación antigua

Los archivos de la carpeta [tarjetas Home Assistant](../fuentes_referencia/tarjetas_homeassistant/) son el código de la interfaz anterior. La instalación actual publica MQTT Discovery y dispone de su propio historial SQLite. Las tarjetas antiguas requieren además servicios y entidades de la instalación para la que se hicieron.

| Archivo | Tipo de tarjeta | Requisitos comprobados en su código |
|---|---|---|
| `cjd9000p-curves-card-reference.js` | `custom:cjd9000p-curves-card-621` | Servicios `cjd9000p_curves.create_profile`, `update_profile`, `duplicate_profile`, `delete_profile` y `load_profile`. Sensores de perfiles y memorias, más estados de Modbus y MQTT. |
| `cjd9000p-control-card-reference.js` | `custom:cjd9000p-control-card-621` | Entidades de estado, curvas físicas, eventos y comunicaciones. Usa MQTT y el servicio `cjd9000p_curves.send_command`. Los controles auxiliares de la instalación antigua, incluidos los de Telegram, requieren sus propios ayudantes. |
| `cjd9000p-cocciones-card-reference.js` | `custom:cjd9000p-cocciones-card` | Backend WebSocket `cjd9000p_history` para listar, abrir y gestionar cocciones. La función de integridad usa MQTT y un sensor de respuesta, por defecto `sensor.cjd9000p_recuperacion_integridad`. |

### Registrar las tarjetas en una instalación compatible

1. Confirma los servicios, las entidades y el backend de historial de la tabla antes de cargar las tarjetas.
2. Copia los archivos que vayas a usar a `www/cjd/`, dentro de la configuración de Home Assistant.
3. En los recursos del panel, registra cada ruta, por ejemplo `/local/cjd/cjd9000p-curves-card-reference.js`, como módulo JavaScript. Después añade una tarjeta con el tipo correspondiente.
4. Ajusta las entidades de cada tarjeta a las de tu instalación. Empieza comprobando que se muestran datos del simulador. Los nombres ya configurados por defecto se pueden consultar en `setConfig` o en el constructor de cada archivo.

La parte del servidor que registraba los servicios `cjd9000p_curves` y `cjd9000p_history` no se distribuye con esas tarjetas. Si partes de cero, usa las entidades MQTT del panel actual y consulta curvas e historial desde CJD Control Panel. [Cómo carga Home Assistant sus tarjetas personalizadas](https://developers.home-assistant.io/docs/frontend/custom-ui/custom-card/)
