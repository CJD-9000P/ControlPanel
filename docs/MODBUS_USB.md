# Horno físico, simulador y conexión Modbus USB

## Funcionamiento

En la cabecera web, el menú lateral **☰ → Mis hornos** abre otro panel. El desplegable **Conexión** cambia el modo dentro del panel que ya tienes abierto. Solo aparece en instalaciones que permiten alternar entre el simulador y USB.

| Instalación | Qué encontrarás |
|---|---|
| **Horno físico dedicado** | Trabaja siempre con el adaptador USB asignado al instalarlo. Si el CJD está apagado o el adaptador no está disponible, el panel espera en modo físico. |
| **Simulador dedicado** | Tiene su propia URL, biblioteca, memorias simuladas e historial. Puedes pasar al horno físico desde **Mis hornos** si está en el catálogo. |
| **Panel con modos intercambiables** | Abre **Conexión** y elige **Simulador** o el adaptador. La elección se guarda en el servidor en `data/connection.json` y se conserva al reiniciar. Una instalación nueva de este tipo arranca en el simulador. |

El horno real muestra **MODBUS · Conectado** cuando el panel ha confirmado la comunicación con el CJD y sincronizado su estado y las cuatro memorias. Mientras espera o falla la lectura, muestra **Esperando conexión**, **Sin comunicación** o **Sin confirmar**, según el estado. El simulador operativo muestra **SIMULADOR · Activo**. El indicador MQTT aparece cuando MQTT está habilitado y refleja una conexión independiente.

## Identificar y seleccionar el adaptador

1. Activa el soporte [Modbus USB al instalar](../INSTALLACION.md). El modo físico dedicado lo activa automáticamente.
2. En Linux, localiza la ruta del adaptador:

   ```sh
   ls -l /dev/serial/by-id/ /dev/serial/by-path/
   ls -l /dev/ttyUSB* /dev/ttyACM*
   ```

3. Para un horno dedicado, asigna preferentemente una ruta estable de `/dev/serial/by-id/` o `/dev/serial/by-path/`. Una ruta como `/dev/ttyUSB1` también es válida si corresponde al adaptador de ese equipo, pero su numeración puede cambiar.
4. Si el panel permite cambiar de modo, elige el adaptador en **Conexión**. Puede aparecer como **USB 1** cuando se identifica por una ruta estable o como **ttyUSB1** si usa el nombre del dispositivo. Comprueba la ruta completa en la opción.

Ejemplo de instalación dedicada. Sustituye la ruta por la que encontraste en tu equipo:

```sh
./instalar.sh --dedicated-mode physical --fixed-serial-port "/dev/serial/by-id/ADAPTADOR_DEL_HORNO"
```

El asistente de Fedora utiliza los mismos argumentos con `./instalar-fedora.sh`. Si tienes varios hornos, consulta [cómo instalar instancias y compartir el selector](USO_PYTHON.md#varios-hornos).

## Avisos al conectar el programador

Los avisos de cambio de modo corresponden a instalaciones que permiten alternar entre USB y simulador:

- Con el **simulador en reposo**, el panel puede ofrecer el cambio a USB cuando el CJD responde a una lectura de prueba. Si eliges **Mantener el simulador**, espera a que se pierda y se recupere la respuesta antes de ofrecerlo otra vez.
- Al iniciar en **USB** sin confirmación durante aproximadamente un minuto, el panel puede ofrecer **Seguir esperando** o **Pasar al simulador**. El mensaje distingue entre adaptador ausente, puerto inaccesible y programador sin respuesta confirmada.
- Si el CJD empieza a responder, el aviso de espera se retira. Si la comunicación vuelve durante la comprobación previa al cambio a simulador, el panel conserva el modo físico.

Los paneles dedicados esperan o se mantienen en el modo que se les asignó. Si el programador ya tenía una cocción en marcha al conectar, se empieza a registrar desde la primera lectura confirmada.

## Parámetros y configuración

Los valores de ejemplo son **9600 baudios, 8 bits, paridad N, 2 bits de parada y dirección Modbus 1**. La plantilla usa `/dev/ttyUSB1` como ruta inicial. Confirma los parámetros en el programador y la ruta en el servidor antes de usar esa configuración. [Plantilla Modbus](../modbus.example.json)

El archivo privado `.modbus.json` permite ajustar los parámetros serie. También puedes indicar otro archivo con `--modbus-config RUTA`. Si la instalación tiene un adaptador fijo, su ruta tiene prioridad sobre la que figura en `.modbus.json`. El instalador prepara las dependencias serie en el entorno Python del panel. Para una instalación manual, usa [requirements-modbus.txt](../requirements-modbus.txt) en ese entorno.

## Reconexión, escrituras e historial

Mantén un solo maestro en el bus RS485. Antes de poner en servicio este panel con un horno real, detén cualquier otro comunicador que esté usando el mismo bus, aunque se ejecute en otro ordenador.

El panel recupera la comunicación mediante lecturas. El cambio de modo y la reconexión no envían órdenes de inicio ni de parada. Si una escritura pierde su acuse, el panel intenta confirmar el resultado mediante relectura y evita repetirla automáticamente. Si no puede confirmarla, comprueba el estado antes de dar otra orden.

El historial conserva el origen de cada cocción, físico o simulado. Las memorias del simulador se guardan en la base del panel. Las memorias del horno físico se leen del CJD. [Solución de problemas](DIAGNOSTICO.md) · [Copias y recuperación](COPIAS_Y_RECUPERACION.md)
