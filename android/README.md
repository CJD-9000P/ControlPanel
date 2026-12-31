# Código Android de CJD Control Panel

Para compilar, abre esta carpeta en Android Studio con JDK 17 y la plataforma Android 35. El proyecto declara la versión del complemento de Gradle en `app/build.gradle`. El paquete admite Android 8.0 o posterior.

El script `build-apk.sh` es la alternativa sin Android Studio. Necesita `CJD_JDK`, `CJD_ANDROID_JAR`, `CJD_BUILD_TOOLS` y `CJD_TEST_KEYSTORE`. Pásale como argumento la ruta del APK resultante. La clave usada para firmar los APK publicados queda fuera del repositorio. Una compilación firmada con otra clave no puede actualizar un APK público instalado.

La app enlaza con el servidor Python del CJD‑9000P. En **⋮ → Ajustes → Gestión de hornos**, elige un perfil o pulsa **Añadir horno** e introduce la IP del servidor y, si usas un puerto distinto del estándar, el puerto. La app abre la vista móvil automáticamente. Usa el simulador para probar sin operar el horno. [Guía de instalación y uso](https://github.com/CJD-9000P/ControlPanel/blob/main/docs/ANDROID.md)


## Actualizaciones

Desde Android 0.4.35 y el panel 0.7.134, **Actualizar sin programador** permite actualizar un panel recién instalado sin lectura del equipo físico y sin el puerto USB configurado. Se confirma desde su tarjeta individual.

Abre **⋮ → Actualizaciones** para consultar Android y todos los paneles configurados en el móvil. Cada tarjeta muestra la versión instalada y el resultado de su consulta. La instalación de Android requiere la confirmación del sistema.

Desde Android 0.4.33 y el panel 0.7.130, **Actualizar sin Modbus** se ofrece en la tarjeta individual cuando el servidor sigue accesible, registró **Parado** antes de perder la comunicación y no hay cocciones abiertas, programadas ni pendientes de aceptar. Revisa la hora de la lectura y confirma solo si el horno está apagado. Nunca actualices durante una cocción, aunque esté en pausa. Si vuelve la comunicación, repite la consulta. La actualización en grupo omite estos paneles.

En un panel pulsa **Actualizar** para confirmar el reinicio. Si hay varios disponibles, **Actualizar paneles disponibles** muestra la lista antes de continuar. La aplicación vuelve a comprobar cada panel por turno y omite los que cambien de versión o dejen de admitir la actualización. Mantén abierto el centro hasta que termine. Cerrar el centro cancela los turnos pendientes. El panel que ya está actualizándose continúa. Si el reinicio queda sin confirmar, pulsa **Buscar actualizaciones** para comprobar la versión instalada.

## Historial local y avisos de alimentación

Desde Android 0.4.34, los avisos del horno usan un sonido propio de CJD. Los canales conservan el silencio y, cuando Android permite consultarlo, el sonido personalizado anterior.

En **⋮ → Historial local** se guardan por perfil hasta 150 entradas y 2880 puntos de la última cocción observada. La vigilancia guarda PV y SV aproximadamente cada 30 segundos y al cambiar de tramo o de estado. Los huecos en la gráfica corresponden a periodos sin datos. El registro empieza a partir de la instalación de esta versión. Cambiar de servidor o borrar el perfil elimina su historial local.

### Mis hornos

Pulsa el logotipo CJD o el nombre verde del horno. También puedes deslizar hacia la derecha desde el borde izquierdo o desde el centro de **Mis curvas**. Toca una tarjeta para cambiar de horno. Al pie del menú, **＋ Añadir horno** crea un perfil y lo selecciona al guardar. Para cerrar el menú sin cambiar, desliza hacia la izquierda, pulsa Atrás o toca fuera del menú.

La marca verde identifica el horno seleccionado. Cada tarjeta indica la conexión al servidor, Modbus (o el símbolo azul del simulador), el estado, la temperatura real (PV) y la consigna (SV). Las tarjetas reutilizan las lecturas de la vigilancia. Si falta la confirmación o pasan más de 15 segundos sin datos, las temperaturas se muestran con guiones.

## Ajustes del horno seleccionado

**Importar hornos del panel** permite seleccionar perfiles del catálogo web. La app conserva los perfiles que ya existen y pide configurar por separado las contraseñas de los nuevos. **Conexiones** muestra el diagnóstico MQTT y ofrece USB o simulador en las instalaciones con conexión intercambiable. En **Notificaciones** puedes probar los dos canales. **Actualizaciones** indica en el menú cuándo hay una versión disponible.

En **⋮ → Ajustes** comprueba el nombre del horno activo. Para cambiar qué horno ves en el panel, utiliza **Mis hornos**.

- **Gestión de hornos** lista todos los perfiles del móvil con su dirección. Toca uno para editar su nombre, alias de Actividad reciente, dirección o contraseña. **Añadir horno** abre el formulario en la misma sección. Si hay varios perfiles, **Quitar este horno** pide confirmación y quita del móvil el perfil y sus avisos. El historial del servidor se conserva.
- **Límites de aviso** permite definir la temperatura máxima y la diferencia entre PV y SV en rampas de subida. Guarda los límites por separado.
- **Notificaciones** permite elegir qué avisos recibir de ese horno. Pulsa **Guardar**. El sonido y la vibración se ajustan en los canales de notificaciones de Android.
- En **Copias de seguridad → Abrir copias del panel** puedes importar, exportar y gestionar las copias del horno activo.
- Despliega **Programador CJD-9000P** y pulsa **Abrir parámetros, perfiles y copias**. La app abre esa sección dentro de los ajustes del panel del horno seleccionado. Abrir **Ajustes** por sí solo no solicita una lectura al CJD.

Gestión de hornos, Copias de seguridad, Límites de aviso y Notificaciones empiezan plegadas. Puedes consultar los ajustes del móvil aunque el servidor esté desconectado. Si el servidor responde y el programador está apagado, el panel puede mostrar la última lectura guardada con su aviso de lectura sin confirmar.

Al cambiar de horno, la vista anterior queda atenuada y sin controles activos hasta que se dibuja el nuevo panel. Si pasan dos segundos, se muestran los datos locales del horno elegido mientras se conecta.

Al abrir sin conexión se muestran los datos guardados, con su fecha, y se reintenta automáticamente. Si se corta la conexión con el panel ya cargado se conserva la vista actual. No se envían órdenes desde la vista local.

En **Ajustes**, cada horno tiene opciones para avisos de alimentación y batería, incidencias de cocción y programaciones recuperadas. El servidor comunica la alimentación del equipo Linux cuando dispone de sensores. El aviso de posible corte combina pérdida de alimentación externa y de Modbus observadas con hasta 15 segundos de diferencia y mantenidas al menos 10 segundos. El estado del cargador no garantiza el del horno. La duración mostrada al volver se cuenta desde la primera detección del móvil.

### Avisos de programación

Con **Android 0.4.30 y panel 0.7.125** o posteriores, activa el aviso de inicio programado en **Ajustes** para cada horno. El panel guarda los ocho resultados más recientes. Tras la primera conexión, Android comprueba los resultados nuevos aunque hayas cambiado de horno o hayas perdido la conexión. Los anteriores a la primera lectura se omiten.

- **Cocción programada iniciada** confirma que el panel ha detectado el arranque en la memoria prevista.
- **Inicio programado cancelado** indica el motivo, por ejemplo una memoria modificada o la falta de Modbus a la hora prevista. Si tú cancelas desde el panel, normalmente no se genera otro aviso.
- **No se ha podido confirmar el inicio** aparece si el móvil conocía la programación y sigue sin recibir datos del servidor 30 segundos después de la hora prevista. Al reconectar consulta el resultado. Si el propio servidor tampoco pudo verificar el arranque, verás **Inicio sin confirmar**. Comprueba el programador antes de actuar. El móvil nunca repite la orden de inicio.

Si la última lectura indicaba una cocción en marcha, Android avisa después de dos minutos sin datos válidos del panel. Una contraseña rechazada, un error del servidor o una respuesta incompleta mantienen el contador en marcha. Un panel que informa de una pérdida de Modbus sigue accesible. Puedes consultar los avisos guardados en **⋮ → Historial local**.

Los avisos pueden retrasarse o perderse si Android detiene el servicio o falla la conexión. Comprueba el estado en el programador.

Las pruebas usan JDK 17 con org.json y android.jar en el classpath. Ejecuta es.cjd.panel.OfflineTest, es.cjd.panel.PanelReleaseTest y es.cjd.panel.ScheduleAlertsTest con aserciones habilitadas (-ea). Las dos últimas usan servidores HTTP locales de prueba.
