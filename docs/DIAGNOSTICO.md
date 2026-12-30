# Solución de problemas

Empieza por comprobar en qué parte se interrumpe el recorrido: navegador o Android → servidor Linux → USB/RS485 → programador.

| Síntoma | Qué comprobar |
|---|---|
| El navegador no abre el panel ni en el Linux que lo aloja | Abre la URL que indicó el instalador y comprueba `/healthz`. Revisa el servicio y su registro. |
| Abre en el Linux, pero falla en otro dispositivo | Comprueba IP, puerto, red local o Tailscale y cortafuegos. En Android escribe la IP o la URL, según tu configuración. |
| El panel abre, pero muestra **Modbus · Sin comunicación** | Pulsa la **i roja** junto a **Sin comunicación con el programador** para ver el último diagnóstico y las posibles causas. Confirma que has elegido el horno físico. Comprueba que el programador está encendido y que Linux detecta el adaptador USB. Consulta el detalle de **Actividad reciente**. |
| El adaptador aparece pero el CJD no responde | Comprueba el puerto asignado, los permisos, que solo haya un proceso usando el bus y que la configuración serie coincida con la del programador. |
| **Iniciar** aparece deshabilitado | Comprueba si hay curvas en la biblioteca, si el panel está comunicado y en reposo, o si ya hay una cocción programada. Si figura **Finalizado**, confirma con **OK**. |
| Cambié una temperatura y la gráfica no cambia | Revisa la duración del tramo. Las filas finales de **0 min** aparecen como **Sin programar**. Cambia la temperatura final del último tramo con duración o asigna tiempo a un nuevo tramo. |
| Android abre el panel y no avisa | Revisa el perfil del horno, el permiso de notificaciones, los avisos elegidos y si había una cocción activa. Comprueba el alcance del móvil con la pantalla bloqueada. |
| No aparece **Actualizar programa** | Comprueba si existe una actualización, si Linux puede consultar GitHub y si el panel está parado, comunicado y sin inicio programado. Android separa la actualización de la app de la del servidor. |
| El horno está apagado y no aparece **Actualizar sin Modbus** | Busca la actualización en **Ajustes → Actualizaciones** o en la tarjeta individual de Android. Se necesita el panel 0.7.130 o posterior, una parada registrada antes de la desconexión y ninguna cocción abierta, programada o pendiente de aceptar. Consulta [Actualizar desde el panel](../INSTALLACION.md#actualizar-desde-el-panel). |
| Se ven enlaces de hornos, pero no se pueden editar | Comprueba que el coordinador del catálogo esté disponible. La lista guardada permanece accesible. |

## Comprobaciones en Linux

Los comandos sirven para el servicio estándar. Para el simulador dedicado sustituye la unidad por `cjd-panel-simulador.service` y usa su dirección.

```sh
systemctl --user status cjd-panel.service
journalctl --user -u cjd-panel.service -n 50 --no-pager
curl -fsS http://localhost:8080/healthz
ls -l /dev/serial/by-id/ /dev/serial/by-path/
id -nG
```

`/healthz` confirma la respuesta HTTP y la versión. El indicador **Modbus** o **Simulador** indica el estado de comunicación del programador correspondiente.

Si vas a comunicar un fallo, incluye la versión, la distribución, si es simulador o físico, qué hiciste y el mensaje exacto que apareció. Omite contraseñas, claves, archivos privados e IP que no quieras compartir.

[Acceso por red](ACCESO_RED.md) · [Modbus USB](MODBUS_USB.md) · [Android](ANDROID.md) · [Abrir una incidencia](https://github.com/CJD-9000P/ControlPanel/issues)
