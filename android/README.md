# Código Android de CJD Control Panel

Para compilar, abre esta carpeta en Android Studio con JDK 17 y la plataforma Android 35. El proyecto declara la versión del complemento de Gradle en `app/build.gradle`. El paquete admite Android 8.0 o posterior.

El script `build-apk.sh` es la alternativa sin Android Studio. Necesita `CJD_JDK`, `CJD_ANDROID_JAR`, `CJD_BUILD_TOOLS` y `CJD_TEST_KEYSTORE`. Pásale como argumento la ruta del APK resultante. La clave usada para firmar los APK publicados queda fuera del repositorio. Una compilación firmada con otra clave no puede actualizar un APK público instalado.

La app enlaza con el servidor Python del CJD‑9000P. En **⋮ → Aplicación Android → Gestión de hornos**, elige un perfil o pulsa **Añadir horno** e introduce la IP del servidor y, si usas un puerto distinto del estándar, el puerto. La app abre la vista móvil automáticamente. Usa el simulador para probar sin operar el horno. [Guía de instalación y uso](https://github.com/CJD-9000P/ControlPanel/blob/main/docs/ANDROID.md)


## Actualizaciones

Desde Android 0.4.35 y el panel 0.7.134, **Actualizar sin programador** permite actualizar un panel recién instalado sin lectura del equipo físico y sin el puerto USB configurado. Se confirma desde su tarjeta individual.

Abre **⋮ → Aplicación Android → Actualizaciones** para consultar Android y todos los paneles configurados en el móvil. Cada tarjeta muestra la versión instalada y el resultado de su consulta. La instalación de Android requiere la confirmación del sistema.

Desde Android 0.4.33 y el panel 0.7.130, **Actualizar sin Modbus** se ofrece en la tarjeta individual cuando el servidor sigue accesible, registró **Parado** antes de perder la comunicación y no hay cocciones abiertas, programadas ni pendientes de aceptar. Revisa la hora de la lectura y confirma solo si el horno está apagado. Nunca actualices durante una cocción, aunque esté en pausa. Si vuelve la comunicación, repite la consulta. La actualización en grupo omite estos paneles.

En un panel pulsa **Actualizar** para confirmar el reinicio. Si hay varios disponibles, **Actualizar paneles disponibles** muestra la lista antes de continuar. La aplicación vuelve a comprobar cada panel por turno y omite los que cambien de versión o dejen de admitir la actualización. Mantén abierto el centro hasta que termine. Cerrar el centro cancela los turnos pendientes. El panel que ya está actualizándose continúa. Si el reinicio queda sin confirmar, pulsa **Buscar actualizaciones** para comprobar la versión instalada.

## Historial local y avisos de alimentación

Desde Android 0.4.42, siete canales de CJD usan avisos de voz para la pérdida de acceso al panel, Modbus y MQTT, el fallo de inicio programado, el final de una cocción, la pérdida de alimentación y la interrupción de una cocción. Los canales respetan el silencio y conservan el sonido personalizado anterior cuando Android permite consultarlo. El sistema sigue controlando el volumen y la vibración.

En **⋮ → Aplicación Android → Historial local** se guardan por perfil hasta 150 entradas y 2880 puntos de la última cocción observada. La vigilancia guarda PV y SV aproximadamente cada 30 segundos y al cambiar de tramo o de estado. Los huecos en la gráfica corresponden a periodos sin datos. El registro empieza a partir de la instalación de esta versión. Cambiar de servidor o borrar el perfil elimina su historial local.

### Mis hornos

Pulsa el logotipo CJD o el nombre verde del horno. También puedes deslizar hacia la derecha desde el borde izquierdo o desde el centro de **Mis curvas**. Toca una tarjeta para cambiar de horno. Para añadir un perfil abre **⋮ → Aplicación Android → Gestión de hornos**. Para cerrar el menú sin cambiar, desliza hacia la izquierda, pulsa Atrás o toca fuera del menú.

La marca verde identifica el horno seleccionado. Cada tarjeta indica el estado, PV y SV, las conexiones y si hay una actualización disponible. El simulador se distingue por el icono azul. Si falla Modbus o se pierde el contacto con el panel, la tarjeta presenta la última lectura con su fecha y hora o muestra **Sin lecturas previas**.

## Ajustes del horno seleccionado

**Importar hornos del panel** permite seleccionar perfiles del catálogo web. La app conserva los perfiles que ya existen y pide configurar por separado las contraseñas de los nuevos. Los iconos de **Mis hornos** identifican paneles con una actualización disponible.

En **⋮**, el bloque con el nombre del horno reúne la configuración del programador, las copias y las notificaciones. El bloque **Aplicación Android** reúne Gestión de hornos, Historial local, Actualizaciones, Ayuda y Acerca de. Para cambiar qué horno ves en el panel, utiliza **Mis hornos**.

- **Gestión de hornos** lista todos los perfiles del móvil con su dirección. Toca un perfil para abrir su formulario debajo, o pulsa **Añadir horno** al final de la sección. Si cambias de formulario con una edición pendiente, puedes guardarla, descartarla o seguir editando. **Quitar este horno** pide confirmación y quita del móvil el perfil y sus avisos. El historial del servidor se conserva.
- **Notificaciones** permite elegir qué avisos recibir y fijar los límites de temperatura máxima y de desviación PV–SV en subida. **Guardar** aplica los límites y los avisos juntos. El sonido y la vibración se ajustan en los canales de notificaciones de Android.
- **Copias de seguridad** abre directamente la sección para importar, exportar y gestionar las copias del horno activo.
- **Configuración del programador** abre directamente los parámetros, perfiles y copias del programador del horno activo.

Gestión de hornos y Notificaciones empiezan plegadas. Puedes consultar los ajustes del móvil aunque el servidor esté desconectado. Si el servidor responde y el programador está apagado, el panel puede mostrar la última lectura guardada con su aviso de lectura sin confirmar.

Al cambiar de horno, la vista anterior queda atenuada y sin controles activos hasta que se dibuja el nuevo panel. Si pasan dos segundos, se muestran los datos locales del horno elegido mientras se conecta.

Al abrir sin conexión se muestran los datos guardados, con su fecha, y se reintenta automáticamente. Si se corta la conexión con el panel ya cargado se conserva la vista actual. No se envían órdenes desde la vista local.

En **Ajustes**, cada horno tiene opciones para avisos de alimentación y batería, incidencias de cocción y programaciones recuperadas. El servidor comunica la alimentación del equipo Linux cuando dispone de sensores. El aviso de posible corte combina pérdida de alimentación externa y de Modbus observadas con hasta 15 segundos de diferencia y mantenidas al menos 10 segundos. El estado del cargador no garantiza el del horno. La duración mostrada al volver se cuenta desde la primera detección del móvil.

### Avisos de programación

Con **Android 0.4.30 y panel 0.7.125** o posteriores, activa el aviso de inicio programado en **Ajustes** para cada horno. El panel guarda los ocho resultados más recientes. Tras la primera conexión, Android comprueba los resultados nuevos aunque hayas cambiado de horno o hayas perdido la conexión. Los anteriores a la primera lectura se omiten.

- **Cocción programada iniciada** confirma que el panel ha detectado el arranque en la memoria prevista.
- **Inicio programado cancelado** indica el motivo, por ejemplo una memoria modificada o la falta de Modbus a la hora prevista. Si tú cancelas desde el panel, normalmente no se genera otro aviso.
- **No se ha podido confirmar el inicio** aparece si el móvil conocía la programación y sigue sin recibir datos del servidor 30 segundos después de la hora prevista. Al reconectar consulta el resultado. Si el propio servidor tampoco pudo verificar el arranque, verás **Inicio sin confirmar**. Comprueba el programador antes de actuar. El móvil nunca repite la orden de inicio.

Si la última lectura indicaba una cocción en marcha, Android avisa después de dos minutos sin datos válidos del panel. Una contraseña rechazada, un error del servidor o una respuesta incompleta mantienen el contador en marcha. Un panel que informa de una pérdida de Modbus sigue accesible. Puedes consultar los avisos guardados en **⋮ → Aplicación Android → Historial local**.

Los avisos pueden retrasarse o perderse si Android detiene el servicio o falla la conexión. Comprueba el estado en el programador.

Las pruebas usan JDK 17 con org.json y android.jar en el classpath. Ejecuta es.cjd.panel.OfflineTest, es.cjd.panel.PanelReleaseTest y es.cjd.panel.ScheduleAlertsTest con aserciones habilitadas (-ea). Las dos últimas usan servidores HTTP locales de prueba.
