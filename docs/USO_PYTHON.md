# Uso del panel Python

Abre la dirección que indique el instalador. En el equipo Linux suele ser `http://localhost:8080`. Desde otro dispositivo, usa la IP y el puerto del Linux y la contraseña que hayas configurado. La vista `/movil` mantiene las tres pestañas en la cabecera. Usa la dirección raíz para cambiar el origen de comunicación o actualizar el servidor.

## Ajustes del panel

Pulsa el engranaje junto al nombre del horno. Los ajustes del horno seleccionado incluyen **Configuración del programador**, **Copias de seguridad** y **Notificaciones**. En **Aplicación** están **Gestión de hornos**, **Actualizaciones**, **Ayuda** y **Acerca de**. Usa **☰ → Mis hornos** para cambiar de horno y **Aplicación → Gestión de hornos** para añadirlo. En la [aplicación Android](ANDROID.md#ajustes-del-horno-seleccionado) se accede desde **⋮ → Ajustes**.

## Primer recorrido

1. Comprueba qué panel tienes abierto. Si instalaste un simulador dedicado, elígelo en **Mis hornos**. En instalaciones que permiten cambiar de modo, usa **Conexión** para elegir simulador o [RS485–USB](MODBUS_USB.md). Para el CJD‑9000P físico espera a que se confirme la comunicación.
2. En **Mis curvas**, crea o importa una curva y guárdala en la biblioteca. Al cargarla, revisa el programa que contiene cada memoria y elige cuál quieres sustituir. Cargar la memoria y arrancar la cocción son acciones separadas.
3. En **Control del horno**, selecciona una curva de la biblioteca, revisa el programa y elige el inicio inmediato o programado. Si el programa ya está cargado, se utiliza la memoria coincidente. Si hace falta cargarlo, el panel utiliza la memoria 4 y avisa en la confirmación de inicio. En un inicio programado, se carga a la hora prevista si el destino sigue intacto. Comprueba la temperatura real (PV), la consigna (SV), el tramo y los avisos de comunicación. El panel comprueba las órdenes por relectura del programador.
4. En **Mis cocciones**, consulta las gráficas, eventos y observaciones. Puedes comparar cocciones y exportar sus lecturas. Pulsa el icono circular verde de información para abrir la ayuda de cada sección. [Guía práctica con capturas](MANUAL_CJD9000P.md)

En el editor, las filas finales de **0 minutos** aparecen como **Sin programar**. Para incluir un tramo nuevo, dale una duración. En las gráficas de vista previa, C01 empieza en **25 °C de referencia** mientras la temperatura real está sin confirmar. En cuanto el programador confirma la PV, la vista previa usa esa lectura como inicio del primer tramo.

Durante una cocción en marcha o en pausa, **Mis curvas** muestra la C01 guardada al arrancar en las curvas que coinciden con el programa de la sesión. Las demás conservan los **25 °C de referencia** en la vista previa hasta que el programador vuelve a estar en reposo.

Una programación reserva su memoria hasta el inicio o la cancelación. **Mis curvas → Cargar** muestra la hora de la reserva. Puedes seguir editando la biblioteca y, con el programador parado, cargar en las demás memorias. Para sustituir la curva reservada, cancela la programación y vuelve a programar con la nueva curva. Si cambias la memoria directamente en el CJD, el panel cancela el inicio al detectar la diferencia.

Si se pierde Modbus antes de un inicio programado, el panel conserva la hora y la memoria elegidas. Cuando vuelve la comunicación, comprueba que el programador sigue parado y que el programa coincide. Si llega la hora sin comunicación confirmada, cancela el inicio y registra el motivo en **Actividad reciente**.

Mientras haya una cocción programada, pulsa **Gestionar programación** para abrir sus opciones. Puedes conservarla, cancelarla o elegir **Modificar hora**. El formulario abre con la fecha y hora vigentes en la zona horaria del dispositivo. Al guardar se cambia el momento de inicio y se mantiene la memoria programada.

En un panel con modos intercambiables, el panel asocia cada programación al simulador o al puerto USB de origen. En instalaciones dedicadas, cada panel conserva su propia programación. Si cambias de origen, verás un aviso con su fecha y hora. Vuelve al mismo origen para gestionarla o permitir el arranque a la hora prevista. Si llega la hora mientras ese origen sigue inactivo, el panel registra el vencimiento en **Actividad reciente**. Las programaciones se guardan en SQLite, por origen.

### Cortes eléctricos y reinicios

Si se reinicia el servidor, un inicio futuro aparece **Por confirmar**. Abre **Gestionar programación**, verifica la curva y pulsa **Confirmar inicio a esta hora** o **Modificar hora**. La autorización física requiere la clave. Si vence el plazo, cambia el contenido de la memoria o el programador ya está en marcha, la programación se cancela. No se recuperan inicios de versiones anteriores que solo existían en RAM.

El servidor consulta cada cinco segundos los sensores de alimentación de Linux. En **Actividad reciente** registra pérdida y recuperación de la alimentación externa, así como batería al 20 % y al 10 % cuando falta alimentación. Puede perder cortes inferiores al intervalo de consulta. Si el ordenador se apaga, deja de observar. La alimentación del cargador no garantiza tensión en el circuito del horno. En equipos sin sensores el estado queda desconocido.

Si se pierde Modbus durante una cocción, se conservan las lecturas. Si al volver se observa un retroceso del tramo o del contador, otra memoria o un cambio del programa, se indica un posible reinicio y se abre otro registro si el CJD está funcionando o en pausa. Un salto de programa también puede producir ese comportamiento. Si los datos siguen siendo compatibles se conserva la sesión y se registra el hueco. Tras reiniciar el servicio se cierra el registro interrumpido en la última lectura y se registra por separado cualquier cocción que se encuentre en marcha.

**El CJD puede arrancar por sí solo cuando vuelve la corriente.** La confirmación del panel solo afecta a las órdenes del servidor. Consulta la cifra de unidades de run en el programador y comprueba el comportamiento de tu instalación.

**Exportar biblioteca** guarda todas las curvas en un CSV. **Importar** acepta ese archivo o un CSV individual. Omite las curvas que coinciden por nombre, programa y descripción. Si el mismo nombre tiene otro contenido, puedes reemplazar la guardada, conservar ambas con un nombre distinto o saltar los conflictos pendientes. Al conservar ambas, el panel propone un número libre, como **Templado (1)**, que puedes editar antes de guardar. Pulsa **Intro** en el campo del nombre para elegir **Conservar las dos**. Crear, duplicar o renombrar una curva también requiere un nombre libre.

En **Mis curvas**, pulsa **Buscar** junto al número de curvas en la biblioteca. Escribe parte del nombre o la descripción. Vuelve a pulsar **Buscar** para quitar el filtro y ocultar el campo.

La estrella de **Mis curvas** ordena las favoritas primero en la biblioteca y al iniciar. En **Mis cocciones** puedes ordenar por fecha, duración, nombre o temperatura máxima.

Al abrir un detalle o una comparativa solo se despliega la gráfica de temperatura. Pulsa cada cabecera para abrir o cerrar su sección. En **Nombre, observaciones y foto** puedes editar las notas y, si la cocción está cerrada, añadir, sustituir o quitar una foto. La foto se guarda al subirla. Para guardar el texto pulsa **Guardar nombre y observaciones**. El panel guarda una copia JPEG de hasta 500 KB en SQLite, incluida en la copia de seguridad. Las gráficas y comparativas muestran sus datos antes de descargar una foto. Durante la subida verás cuándo se prepara, se envía y se guarda la foto. Pulsa **Ver foto** para abrirla a pantalla completa. Amplía con dos dedos, la rueda del ratón o los botones + y −. Arrastra para recorrerla y pulsa **Ajustar** para verla entera.

## Actualizar memorias al editar o importar una curva

En **Mis curvas**, pulsa una memoria para editarla. Si varias curvas tienen ese programa, elige una. Si ninguna coincide, se abre una copia nueva. Si ya hay un cambio pendiente, se abre la propuesta para que puedas seguir editándola.

Con **Sin lectura confirmada**, el editor muestra la fecha de la última lectura guardada. Las memorias que nunca se han leído quedan desactivadas. Al cambiar los tramos, elige **Solo biblioteca** o **Guardar y dejar pendiente**. Aunque vuelva Modbus mientras editas, la carga requiere una confirmación posterior. Si alguien modificó la memoria desde la última lectura, se avisa antes de cargar. **Conservar la memoria** mantiene el programa del horno y la curva editada en la biblioteca. **Más tarde** deja el aviso en **Control del horno**.

Al importar una curva o una biblioteca, elige **Reemplazar** si quieres sustituir una curva guardada. Después de resolver los nombres, el panel comprueba si el programa anterior coincide con alguna memoria de ese horno según la última lectura. Si solo cambia la descripción, no se propone una carga.

- **Solo biblioteca** guarda el reemplazo y deja intactas las memorias.
- **Guardar y actualizar** carga y verifica las memorias marcadas al terminar la importación. Esta operación no inicia una cocción.
- **Guardar y dejar pendiente** conserva la propuesta hasta que puedas revisarla con el programador comunicado, parado y sin inicio programado. Tendrás que confirmar la carga.
- **Omitir esta curva** conserva la curva anterior y continúa con el resto del archivo.

Sin una lectura guardada de las memorias, solo se puede importar a la biblioteca. Cuando el horno esté disponible, puedes usar **Cargar**.

Si el programa anterior coincide con una memoria del origen seleccionado, **Guardar curva** permite actualizarla, guardar solo en la biblioteca o dejar la carga pendiente si el programador está apagado o no admite escrituras. La última lectura registrada y la propuesta se guardan por separado en SQLite. El simulador y cada conexión USB tienen sus propias memorias.

Cuando el programador vuelve a estar comunicado y disponible, el panel muestra las diferencias. Si alguien modificó esa memoria, puedes conservarla o confirmar la carga de la curva de la biblioteca. El panel verifica el destino y el resultado por relectura. Puedes volver a abrir las propuestas desde **Control del horno**.

## Lecturas, tiempos y CSV

El programador conserva el control del horno. La tabla distingue los **minutos programados** del **tiempo real observado** en marcha. Los intervalos sin observación y las pausas no cuentan como tiempo confirmado. La hora de Actividad reciente se presenta en la zona horaria del dispositivo.

Al completar una cocción, **Control del horno** muestra **Finalizado** y mantiene en verde la gráfica y los tramos del programa. Pulsa **OK** para volver a **Parado** y recuperar los colores habituales.

En **Mis cocciones**, **Repetir cocción** está disponible cuando una cocción cerrada conserva su programa. A pantalla completa puedes arrastrar el punto naranja sobre la gráfica para consultar PV, SV y los tiempos registrados.

La tabla de tramos expresa el tiempo real en minutos y añade los segundos restantes cuando los hay. Puedes ocultar y volver a mostrar **Actividad reciente** desde su cabecera.

En **Lecturas en tiempo real → Mostrar los últimos**, elige de 0 a 12 horas y de 1 a 60 minutos. Los dos valores se suman. Por ejemplo, elige 1 h y 30 min para ver la última hora y media, o 11 h y 60 min para ver las últimas 12 horas. La ventana termina en la hora actual. Las lecturas de esta vista se reúnen desde que arranca el servicio o se cambia el origen de conexión.

En **Mis cocciones**, las marcas T1, T2 y siguientes indican cuándo se observó iniciar cada tramo, contando desde que arrancó la cocción. Las duraciones de cada tramo se consultan en su tabla. En una cocción cerrada, el eje termina en la última lectura, salvo si el programa original visible es más largo.

Pulsa **Ver detalle** para abrir una cocción en su propia vista. **← Mis cocciones** o el botón Atrás de Android te devuelven al listado con tus filtros y selección. Si has editado el nombre o las observaciones, guarda los cambios antes de volver.

Selecciona entre dos y siete cocciones terminadas y pulsa **Comparar gráficas**. La comparativa se abre con la gráfica de temperatura desplegada y las marcas de tramo ocultas. La leyenda muestra número, nombre y fecha de inicio. Toca la gráfica y pulsa **Opciones** para ocultar o recuperar cocciones sin cambiar sus colores. Puedes dejar visible una sola. En temperatura puedes activar también las marcas de tramo, los eventos, el programa original y la consigna. La gráfica omite la consigna de reposo tras una parada confirmada. La exportación CSV conserva las lecturas originales y añade la fecha y hora de inicio al nombre del archivo. Pulsa cada cabecera para consultar la desviación, los tramos, los resultados, las observaciones, las fotos disponibles o los eventos. Con **← Mis cocciones** vuelves a la lista con los filtros y la selección que tenías.

En **Mis cocciones**, la gráfica de desviación PV − SV ajusta su escala al tiempo registrado. Durante una cocción en marcha deja un margen hasta la siguiente marca de tiempo. La gráfica superior puede abarcar el programa original completo si está marcado. Al comparar cocciones, la desviación usa la duración registrada más larga de la selección.

En **Mis cocciones**, abre **Configuración del programador** dentro de un detalle o una comparación. El servidor hace una sola lectura adicional del bloque A0H–C3H al detectar por primera vez una cocción en marcha o en pausa. Si el panel se incorpora tarde, la hora indica cuándo observó los valores. La captura es de solo lectura y muestra los registros originales, con RUN, AL4 y los términos P, I y d en primer lugar. En el simulador son valores simulados. Si la lectura falla o no existe una captura histórica, el panel lo indica sin deducir valores de las temperaturas. Repetir una cocción no aplica los ajustes registrados.

El servidor guarda perfiles, cocciones, lecturas, eventos y los cambios en las cuatro memorias del simulador en `data/cjd.sqlite3`. El simulador recupera sus programas al reiniciar y al volver del modo USB. Las memorias físicas se leen del programador. El CSV de una cocción conserva las lecturas con su marca de tiempo UTC. La primera fila incluye el programa original, si se guardó con la cocción, en `cjd_program`, y el resumen de tiempos observados en segundos por memoria y tramo en `cjd_segment_times`. La configuración y su fecha se incluyen en la primera fila en `cjd_configuration` si hay captura. Al importar, el panel recupera esa captura, el programa y vuelve a calcular los tiempos a partir de las lecturas. Los CSV antiguos siguen siendo compatibles. El CSV de una curva contiene sus puntos y metadatos. **Actividad reciente** consulta la tabla de eventos en SQLite. La copia de la base incluye todos estos datos. En el pie de página, abre **Copia de seguridad** para exportar o importar un archivo SQLite. Para restaurar, el panel debe estar comunicado, parado y sin cocciones programadas. La restauración sustituye los datos y guarda una copia de la base anterior en el servidor. [Qué se guarda y cómo recuperar una instalación](COPIAS_Y_RECUPERACION.md)

En **Copia de seguridad** puedes consultar el espacio libre, ver cuánto ocupan las fotos y [programar copias diarias o semanales](COPIAS_Y_RECUPERACION.md#espacio-disponible-y-copias-automáticas) por separado en cada panel.

## Alertas del navegador

En **Ajustes → nombre del horno → Notificaciones**, elige los avisos y los límites para este horno. Se guardan en el navegador. La temperatura elevada se comprueba con la PV confirmada, incluso tras parar el horno. La desviación se comprueba durante rampas de subida. Puedes activar también los avisos de comunicación, fallo de inicio programado, fin de cocción y pérdida de alimentación.

Pulsa el **altavoz** junto al engranaje para activar o silenciar el sonido de la pestaña. El icono tachado indica que el sonido está desactivado. Hay locuciones para los fallos de comunicación, el inicio programado fallido, la finalización, la pérdida de alimentación y la interrupción. Los demás avisos usan el sonido general. La temperatura elevada tiene un sonido propio y prioridad sobre las locuciones. Mantén el panel abierto para recibir avisos y comprueba el sonido después de recargar. Si vas a cerrar el panel, usa los avisos de Android o de Home Assistant.

## Acceso desde fuera y MQTT

Si el móvil y el equipo Linux no están en la misma red, la dirección del panel tiene que ser accesible a través de una conexión privada o de un acceso protegido. El panel HTTP local no cifra el tráfico por sí mismo. Evita publicar directamente en Internet la interfaz que controla el horno. [Acceso local, LAN y Tailscale](ACCESO_RED.md)

MQTT es opcional. El servidor guarda el historial de cocciones en SQLite. Si habilitas MQTT, Home Assistant puede mostrar las lecturas y usarlas en automatizaciones. [Integración con Home Assistant](HOME_ASSISTANT.md) · [Configuración y diagnóstico de MQTT](MQTT.md)


## Varios hornos

Si cambias de horno con una curva, observaciones o parámetros del CJD sin guardar, elige **Cancelar** para seguir editando o **Descartar y cambiar** para salir. Guarda primero los cambios si quieres actualizar el panel o importar una copia de seguridad.

**Mis hornos** consulta los paneles mientras está abierto. Cada tarjeta muestra el estado, PV, SV y los iconos de red y Modbus o simulador. Si MQTT está habilitado, muestra también su estado. Con Modbus sin lectura se muestran la última PV y SV conocidas junto a la fecha y hora de **Última lectura**. El navegador conserva esos datos para esa conexión. Si todavía no hay una lectura confirmada disponible, la tarjeta indica **Sin lecturas previas**.

En **Ajustes → Actualizaciones**, cada panel enlazado tiene su propia tarjeta. Pulsa **Actualizar** en una tarjeta o **Actualizar paneles disponibles** para aprobar una tanda. La tanda revisa cada panel otra vez antes de instalar. Si la página se cierra, los turnos pendientes se interrumpen. Cuando participa el panel abierto, se actualiza al final. Las actualizaciones sin Modbus se confirman individualmente.

Para consultar un panel enlazado desde este menú, ambos necesitan una versión compatible y sus direcciones deben figurar en las listas de hornos de cada uno. Si el centro no puede consultar un horno, pulsa **Abrir panel** en su tarjeta. Si se pide contraseña, se usa solo para esa dirección durante la sesión. Si cambias el catálogo y falta acceso a una dirección nueva, vuelve a cargar la página una vez guardados los cambios.

Cada horno tiene su propia instalación, base SQLite y URL. En ubicaciones distintas, configura una instalación en cada equipo y usa desde Android una URL que sea accesible en cada red.

Pulsa **☰** para abrir **Mis hornos**. La marca verde indica el horno actual. Al elegir otro se conserva la pestaña abierta. Para añadir un horno, abre el engranaje y entra en **Gestión de hornos**. Si todavía no has dado nombre al horno actual, aparecerá como **Este horno** y podrás renombrarlo desde su ficha.

Con una IP como `192.168.1.50` se usa el puerto 8080. Para el simulador indica `192.168.1.50:8090`. También se admiten direcciones completas como `https://horno.example`. Para ver la lista con los nombres y direcciones, pulsa el engranaje y abre **Gestión de hornos**.

Cada horno tiene su propia ficha. Pulsa su nombre para abrir el formulario dentro de la misma ficha o despliega **Añadir horno** para incorporar otro. La **i** junto a **IP o URL del panel** explica cómo indicar el puerto. El horno físico y el simulador se gestionan por separado aunque usen la misma IP. En un panel independiente, la dirección del horno actual corresponde a la del navegador y solo puedes cambiar su nombre.

Para quitar un horno, abre su ficha, pulsa **Eliminar horno** y confirma su nombre. Si es el que aparece marcado como **Actual**, cambia primero a otro horno. Se conservan las curvas, las cocciones y los ajustes del equipo. Los paneles que comparten la lista reciben el cambio automáticamente. Las listas independientes solo cambian en el panel donde haces la operación.

Si ambos paneles ya son accesibles desde el navegador del servidor en `localhost:8080` y `localhost:8090`, puedes habilitar el cambio local con la variable `CJD_LOCAL_OVEN_SWITCH=1` en los dos servicios. En el catálogo, sus dos direcciones deben tener el mismo nombre de servidor o IP y usar los puertos 8080 y 8090. Los enlaces a otros equipos y los accesos remotos mantienen las direcciones del catálogo.

En un mismo ordenador, instala en **dos carpetas distintas** y elige puertos HTTP diferentes al ejecutar el instalador. Por ejemplo, conserva el panel existente en el puerto 8080 y configura el segundo en el 8081 con un identificador de servicio propio.

```sh
./instalar.sh --instance taller --oven-name "Horno taller" \
  --peer-name "Horno casa" --peer-url "http://192.168.1.10:8080/" \
  --fixed-serial-port "/dev/serial/by-id/ADAPTADOR_DEL_TALLER"
```

Sustituye la URL y la ruta USB del ejemplo. Asigna un adaptador diferente a cada instalación con una ruta de `ls -l /dev/serial/by-id/ /dev/serial/by-path/`. Si los adaptadores tienen el mismo identificador, usa los enlaces por puerto físico USB y mantén cada adaptador conectado a ese puerto. Cada servicio conserva la elección de simulador o programador físico.

La asignación fija del adaptador USB se gestiona durante la instalación o con `fixed_serial_port` en la configuración privada. Si ambos paneles usan el mismo broker MQTT, los campos `topic_prefix`, `client_id` y `device_id` deben ser distintos en los dos archivos MQTT. El instalador asigna valores propios al crear la configuración de una instancia con nombre.

En Android, toca el nombre del horno para elegir un perfil. Para crear otro, pulsa **Añadir horno** al pie de **Mis hornos**. Cada uno tiene dirección, contraseña, alias y ajustes de avisos propios. Android vigila los perfiles configurados con el servicio de avisos activo. Al tocar un aviso, se abre el horno cuyo nombre aparece en la notificación. El alias es el nombre declarado en el perfil y aparece al entrar en **Actividad reciente** en paneles con esta función.


### Simulador con historial propio

Instala el simulador como un panel dedicado en otra carpeta y puerto. El instalador propone la carpeta `cjd-control-panel-simulador`, el servicio `cjd-panel-simulador.service` y el puerto 8090. Elige un puerto libre y permite el acceso desde la red si vas a usar Android u otro equipo.

```sh
./instalar.sh --dedicated-mode simulator
```

Para añadir el simulador, abre **Mis hornos → Añadir horno** e indica su nombre y su IP con el puerto 8090. En Android, añade el simulador como perfil si quieres vigilarlo desde la app. Desde ese momento usa el panel dedicado para las prácticas, con su propia base SQLite, memorias y actividad. Las cocciones anteriores se conservan en su base original.

Para fijar un panel a USB al instalarlo, usa `--dedicated-mode physical --fixed-serial-port "/dev/serial/by-id/ADAPTADOR"`. Un panel dedicado cambia de horno desde **Mis hornos**. Si el panel físico ya está instalado, puedes conservar su carpeta y servicio y aplicar esos ajustes al reinstalarlo. Así conservará sus cocciones.


En una instalación dedicada al horno físico puedes indicar un puerto como `/dev/ttyUSB1` si esa es la asignación del equipo. Para varios adaptadores, conviene usar rutas estables `/dev/serial/by-id/` o `/dev/serial/by-path/`. Si el puerto asignado falta al arrancar, el panel espera al programador en modo físico y muestra el estado de comunicación. El simulador dedicado tiene su propia URL y muestra **Simulador · Activo** al responder.


### Catálogo de hornos compartido

Varios paneles pueden compartir una lista única. Elige un panel accesible de forma habitual como coordinador. En la carpeta de datos de cada panel, configura `oven-directory-member.json` con `id` (32 dígitos hexadecimales únicos), `local_url` (la URL de ese panel), `token` (la misma clave aleatoria de 64 dígitos hexadecimales en todo el grupo) y `coordinator` (la URL del coordinador, vacía en el propio coordinador). Guarda el archivo con permisos `0600` y conecta los miembros por una red privada de confianza o HTTPS.

Inicializa `oven-directory.json` en la carpeta de datos de cada miembro con una lista de objetos con `id`, `name` y `url`, incluyendo a su propio panel. Los identificadores deben coincidir con los de los miembros. Tras reiniciar los paneles, usa **Ajustes → Gestión de hornos** en cualquiera de ellos para cambiar el catálogo. Las actualizaciones llegan a los demás selectores en unos segundos. Si el coordinador queda inaccesible, los enlaces guardados siguen disponibles y las ediciones se pueden reintentar cuando vuelva. Las credenciales y los perfiles de avisos de Android se gestionan en la app. [Ejemplo completo con cuatro paneles](ACCESO_RED.md#ejemplo-de-cuatro-paneles-en-dos-servidores)

## Configuración del programador

Abre **Ajustes → nombre del horno → Configuración del programador** para consultar los parámetros. Con comunicación, al desplegar los ajustes por primera vez se lee el bloque A0H–C3H una vez. Puedes plegar la sección y volver a abrirla sin perder el borrador. Si la conexión se interrumpe, el panel reintenta la lectura una vez al recibir un estado válido. Si vuelve a fallar, pulsa **Reintentar lectura**. Los valores son los códigos numéricos de los registros, sin convertir a unidades físicas. Por ejemplo, bAud muestra el código de velocidad. Se omiten los parámetros de reserva.

Abre **RUN y AL4 · Inicio y preparación**. El aviso bajo AL4 se adapta a la edición. Con RUN 0110 o 1110 la preparación está desactivada. Con 4110 solo interviene en el primer tramo. AL4 requiere control por curva (CtrL 2). También hay avisos junto a CYC, los términos PID, dFct y los límites de potencia según CtrL y CF. Los avisos no sustituyen la revisión de los ajustes y no cambian valores por sí solos.

La hora indica cuándo se tomó la lectura. Para obtener otra, sal de la pantalla y vuelve a entrar. Si pierdes la conexión durante la edición, comprueba la hora de la lectura antes de continuar. El seguimiento ordinario de la cocción continúa.

Pulsa la **i** verde de un ajuste para ver su rango y cómo interpretar el valor. La ayuda de **run** resalta las opciones del editor. La de **AL4** compara el margen elegido con un ejemplo de 10 °C de diferencia entre medida y consigna. Abrir la ayuda y editar el ejemplo no consulta ni modifica el CJD. Cuando la escala del registro o una opción depende de la revisión, compruébala en el equipo antes de cambiar nada.

Referencias de los códigos y rangos en las [tablas de funciones del CJD-9000P](https://www.scribd.com/document/836817557/traduzir) y en esta [segunda transcripción del manual](https://manuals.plus/ae/1005006909585196). Hay diferencias en Sn y oPt y no se ha podido confirmar toda la tabla de velocidades bAud.

### Preparar cambios con el CJD apagado

El servidor del panel debe estar accesible. Si falta comunicación Modbus, verás **Sin lectura confirmada** junto a una **i** roja. Comprueba la fecha. La referencia guardada para ese puerto puede diferir de los ajustes del equipo. Si el panel recuperó una copia de una versión anterior, lo indica y tiene en cuenta los cambios verificados del mismo envío. Si todavía no hay una referencia completa, espera a la primera lectura.

1. Edita los parámetros y pulsa **Guardar pendiente**. Confirma la propuesta. El panel guarda los cambios por separado en SQLite y los conserva aunque reinicies el servidor. Puedes modificar la propuesta o descartarla. También puedes dejar ajustes pendientes mientras el horno está ocupado.
2. Al recuperar la comunicación, consulta **Ajustes pendientes** desde **Control del horno** o abre **Ajustes → nombre del horno → Configuración del programador**. Si sigues editando, guarda primero el borrador y pulsa **Leer y comparar con el CJD**. Compara **Anterior**, **CJD** y **Propuesta**. El naranja señala cambios en el equipo. Los ajustes sin propuesta conservarán el valor del CJD.
3. Pulsa **Descartar propuesta** para conservar la configuración actual del equipo. Si todos los valores propuestos ya coinciden, el panel retira el aviso automáticamente sin escribir.
4. Para aplicar cambios, espera a que el horno esté comunicado, parado, sin programación y sin un fin pendiente de confirmar. Pulsa **Revisar y enviar**, comprueba los valores y autoriza el envío con la clave del panel. Si los ajustes han vuelto a cambiar, tendrás que leerlos de nuevo.

La copia de seguridad SQLite incluye las referencias y las propuestas. Restaurarla o volver a conectar el horno nunca envía ajustes automáticamente.

### Pasar los ajustes de un horno a otro

1. Abre el panel del **horno de origen** y entra en **Ajustes → nombre del horno → Configuración del programador**. En **Transferir configuración**, pulsa **Exportar CSV**. Se guarda un archivo en el dispositivo desde el que abres el panel. Comprueba el nombre del horno y la fecha de la lectura.
2. Cambia al **horno de destino**. Abre **Ajustes → nombre del horno → Configuración del programador** y pulsa **Importar CSV** en la misma sección. Elige el archivo, revisa el origen, el destino, RUN y AL4, y confirma. El panel guarda un perfil independiente. Puedes hacerlo con ambos CJD apagados. Si importas dos veces la misma referencia, el perfil se conserva una sola vez.
3. Si el destino nunca se ha comunicado con su programador, usa **Ver valores importados** para consultar el perfil. La primera lectura propia del destino habilitará **Comparar**. La columna **Destino** muestra la referencia local y **Origen** los ajustes importados. Una referencia reconstruida o sin confirmar puede estar desactualizada.
4. Marca las diferencias que quieras revisar y pulsa **Preparar selección**. Al principio todas están desmarcadas. Si ya hay una propuesta pendiente, resuélvela antes de preparar otra. Prepara Sn, CtrL, oPt, CF y Loc individualmente. Comprueba que coinciden la sonda, las salidas y las características de ambos hornos.
5. Comprueba el borrador. Puedes deshacerlo, guardarlo pendiente si el horno está desconectado u ocupado, o usar **Revisar y enviar** cuando se cumplan las condiciones de envío. La importación por sí sola nunca escribe en el programador.

El CSV incluye los 27 parámetros editables de la última lectura o referencia recuperada. Se excluyen los borradores, las propuestas pendientes, los campos de solo lectura y los datos de conexión. El ajuste SPC selecciona una memoria del destino y no copia su contenido. Las curvas, las cocciones y las claves se mantienen en cada panel. Para transferir ajustes utiliza este CSV específico. Restaurar una copia SQLite sustituiría otros datos del destino.

### Perfiles y restauración

1. **Crear copia de la lectura** guarda en SQLite los registros leídos al abrir la pantalla, con su fecha. Si has editado algún campo, la copia sigue conservando los valores originales. Pulsa **Ver lectura guardada** para consultarla.
2. Ajusta AL4, las cuatro cifras de run y los campos de los grupos desplegables. Los campos aceptan enteros del registro. La ayuda explica la escala del instrumento. Un valor dentro del rango puede ser inadecuado para tu sensor, relé o instalación. Comprueba los parámetros en el manual de tu revisión.
3. **Guardar** conserva AL4, run y los demás campos modificados. **Cargar perfil** y **Preparar restauración** rellenan el editor. **Deshacer edición** recupera la lectura original. dP queda en consulta porque se necesita escala entera. Addr y bAud están vinculados a la conexión y dF3 figura como reservado.
4. Pulsa **Revisar y enviar**. Revisa el horno, los valores y el comportamiento al volver la corriente. Envía Sn, CtrL, oPt, CF y Loc individualmente. Si una copia incluye varios de ellos, consulta sus valores y aplícalos uno por uno. Para iniciar una curva física el panel requiere CtrL 2, calefacción y minutos.
5. Tras la autorización, el servidor valida rangos, códigos, límites y lectura vigente antes de escribir. Exige comunicación, horno parado, sin programación ni fin pendiente de confirmar. Con Loc bloqueado solo se admite cambiar el propio Loc. Se hace una copia previa y se verifica cada escritura.

Si se interrumpe el proceso, un ajuste puede haber cambiado y el otro seguir igual. Vuelve a entrar, comprueba los valores reales y compara con **Antes del cambio**. No se repiten escrituras automáticamente. Las copias y perfiles están asociados a la conexión de cada servidor. Si sustituyes el CJD y reutilizas el mismo adaptador, verifica los ajustes antes de restaurar. La copia SQLite incluye los perfiles. Importar la base de datos no envía ajustes al horno.

El simulador permite ensayar la edición, confirmación y restauración. Sus ajustes de demostración se reinician con el servicio y no controlan la evolución térmica ni el arranque. Las copias y perfiles guardados permanecen.

### Clave de órdenes

Al enviar ajustes al equipo físico o iniciar, repetir, programar, cambiar la hora o reanudar una cocción física, introduce de nuevo la contraseña del panel. Si hay una clave de órdenes específica, se usa esa clave. La consulta conserva su acceso habitual. Sin credenciales configuradas esas operaciones físicas quedan bloqueadas. Si se programa una cocción se autoriza al programarla. A la hora acordada basta con que el servicio esté en funcionamiento y se cumplan las condiciones de Modbus. Pausar y parar siguen disponibles sin otra confirmación de clave. En un simulador con clave solo se pide al aplicar ajustes.

Para crear o sustituir la clave desde la carpeta instalada, indica el directorio de datos de esa instancia y escribe la clave dos veces cuando se solicite.

```sh
python3 -m cjd_panel.auth data
```

Reinicia el servicio correspondiente con el equipo parado y sin programación pendiente. El verificador se guarda en `data/.action-auth.json`, fuera de la copia SQLite. Se admiten de 4 a 128 caracteres. Usa una clave larga y exclusiva. Tras cinco fallos en cinco minutos se rechazan los intentos hasta que caduque el primero. Accede solo desde una conexión protegida. Esta clave no protege el teclado físico ni impide un arranque autónomo del CJD al recuperar corriente.
