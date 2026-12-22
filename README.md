# CJD Control Panel

Gestiona curvas, controla y supervisa cocciones y consulta el historial del **programador CJD‑9000P** desde un navegador o desde la app Android.

## Qué necesitas

- Un equipo Linux junto al programador. Ahí se ejecuta el panel y se guardan las curvas y cocciones.
- Para un horno real, un **CJD‑9000P** y un **adaptador RS485–USB**. Puedes empezar solo con Linux y el simulador.
- Para usar otro navegador o Android, ese dispositivo debe poder llegar al servidor Linux por la red local o una red privada. Android y MQTT son opcionales.

## Prueba rápida con el simulador

1. [Instala el panel en Linux](INSTALLACION.md). Para la primera prueba, deja MQTT y Modbus USB desactivados y conserva el simulador. Si instalas el simulador como instancia aparte, el asistente propone el puerto **8090**.
2. Abre la dirección que indique el instalador. Comprueba que has entrado al **simulador** antes de preparar la prueba.
3. En **Mis curvas → Nueva curva**, ponle el nombre **Prueba del simulador**. Escribe **10 min** y **100 °C** como duración y temperatura final del tramo 1. Deja las demás duraciones en **0 min** y guarda. Son datos de prueba para el simulador.
4. En **Control del horno**, selecciona esa curva, pulsa **Iniciar** y confirma **Iniciar ahora**. Si **Iniciar** está deshabilitado, comprueba que la biblioteca de ese panel tiene una curva y que el simulador está activo.
5. En **Mis cocciones**, abre **Ver detalle** para revisar la gráfica y las lecturas registradas.

Al pasar al equipo físico, sigue la [guía Modbus USB](docs/MODBUS_USB.md) y comprueba la comunicación antes de usar los mandos.

## Guías

| Qué quieres hacer | Guía |
|---|---|
| Instalar o actualizar en Linux | [Instalación](INSTALLACION.md) · [Fedora](docs/FEDORA.md) |
| Conectar desde un móvil | [Android](docs/ANDROID.md) · [Red local y Tailscale](docs/ACCESO_RED.md) |
| Crear curvas, controlar el horno y ver cocciones | [Manual del CJD‑9000P y del panel](docs/MANUAL_CJD9000P.md) · [Uso del panel](docs/USO_PYTHON.md) |
| Configurar varios hornos, exportar o restaurar datos | [Varios hornos](docs/ACCESO_RED.md#ejemplo-de-cuatro-paneles-en-dos-servidores) · [Copias y recuperación](docs/COPIAS_Y_RECUPERACION.md) |
| Investigar un fallo | [Solución de problemas](docs/DIAGNOSTICO.md) |
| Integrar con Home Assistant | [Entidades, automatizaciones y tarjetas de Home Assistant](docs/HOME_ASSISTANT.md) · [MQTT](docs/MQTT.md) |

## Uso y limitaciones

La app Android permite consultar remotamente el estado del horno. Las notificaciones pueden retrasarse o perderse. Comprueba siempre el estado directamente en el programador.

La aplicación Android y el servidor Python se proporcionan tal cual y su instalación y uso son responsabilidad de quien los utilice. El autor no asume responsabilidad por daños derivados de su instalación o uso.

## Desarrollo

[Arquitectura](docs/desarrollo/ARQUITECTURA.md) · [Contrato del programador](docs/CONTRATO_COMUNICACION.md) · [Historial de cambios](CHANGELOG.md) · [Código y compilación de Android](https://github.com/CJD-9000P/ControlPanel/tree/codex/android-updates/android/source)
