# Código Android de CJD Control Panel

Para compilar, abre esta carpeta en Android Studio con JDK 17 y la plataforma Android 35. El proyecto declara la versión del complemento de Gradle en `app/build.gradle`. El paquete admite Android 8.0 o posterior.

El script `build-apk.sh` es la alternativa sin Android Studio. Necesita `CJD_JDK`, `CJD_ANDROID_JAR`, `CJD_BUILD_TOOLS` y `CJD_TEST_KEYSTORE`. Pásale como argumento la ruta del APK resultante. La clave usada para firmar los APK publicados queda fuera del repositorio. Una compilación firmada con otra clave no puede actualizar un APK público instalado.

La app enlaza con el servidor Python del CJD‑9000P. En Ajustes, introduce la IP del servidor y, si usas un puerto distinto del estándar, el puerto. La app abre la vista móvil automáticamente. Usa el simulador para probar sin operar el horno. [Guía de instalación y uso](https://github.com/CJD-9000P/ControlPanel/blob/main/docs/ANDROID.md)


## Historial local y avisos de alimentación

En **⋮ → Historial local** se guardan por perfil hasta 150 entradas y 2880 puntos de la última cocción observada. La vigilancia guarda PV y SV aproximadamente cada 30 segundos y al cambiar de tramo o de estado. Los huecos en la gráfica corresponden a periodos sin datos. El registro empieza a partir de la instalación de esta versión. Cambiar de servidor o borrar el perfil elimina su historial local.

### Mis hornos

Pulsa el logotipo CJD, el nombre verde del horno o **⋮ → Mis hornos**. También puedes deslizar hacia la derecha desde el borde izquierdo o desde el centro de **Mis curvas**. Toca una tarjeta para cambiar de horno. Para cerrar el menú sin cambiar, desliza hacia la izquierda, pulsa Atrás o toca fuera del menú.

La marca verde identifica el horno seleccionado. Cada tarjeta indica la conexión al servidor, Modbus (o el símbolo azul del simulador), el estado, la temperatura real (PV) y la consigna (SV). Las tarjetas reutilizan las lecturas de la vigilancia. Si falta la confirmación o pasan más de 15 segundos sin datos, las temperaturas se muestran con guiones. Usa **Añadir horno** o **Gestionar hornos** para configurar los perfiles y sus direcciones.

Al cambiar de horno, la vista anterior queda atenuada y sin controles activos hasta que se dibuja el nuevo panel. Si pasan dos segundos, se muestran los datos locales del horno elegido mientras se conecta.

Al abrir sin conexión se muestran los datos guardados, con su fecha, y se reintenta automáticamente. Si se corta la conexión con el panel ya cargado se conserva la vista actual. No se envían órdenes desde la vista local.

En **Ajustes**, cada horno tiene opciones para avisos de alimentación y batería, incidencias de cocción y programaciones recuperadas. El servidor 0.7.119 o posterior comunica la alimentación del equipo Linux cuando dispone de sensores. El aviso de posible corte combina pérdida de alimentación externa y de Modbus observadas con hasta 15 segundos de diferencia y mantenidas al menos 10 segundos. El estado del cargador no garantiza el del horno. La duración mostrada al volver se cuenta desde la primera detección del móvil.

Con la vigilancia detenida o sin acceso al servidor el móvil no puede observar nuevos cambios en el horno. El aviso de servidor inaccesible requiere dos minutos y una última lectura en marcha. Los avisos pueden retrasarse o perderse.

La prueba tests/OfflineTest.java usa un JDK con org.json y android.jar en el classpath. Ejecuta es.cjd.panel.OfflineTest con aserciones habilitadas (-ea).
