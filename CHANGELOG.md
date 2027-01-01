# Cambios del producto

## 0.7.146

- El icono de silencio muestra una × junto al altavoz. Ajustes conserva el nombre del horno como se escribió y añade iconos a Ayuda y Acerca de.
- Acerca de incorpora el texto de la aplicación Android y mantiene el enlace al proyecto.

## 0.7.145

- El control de sonido web pasa a la cabecera. El menú lateral indica las actualizaciones disponibles y distingue el simulador en azul.
- Mis cocciones permite abrir o comparar gráficas desde la parte superior de la lista. Se compactan las copias de seguridad y se unifican los botones del editor de hornos.
- Ajustes agrupa la configuración del horno seleccionado y las opciones de la aplicación.

## 0.7.144

- La cabecera web integra los indicadores de conexión junto al nombre del horno y permite abrir su diagnóstico.
- El menú de hornos muestra los colores de estado y conserva la última lectura disponible cuando falla Modbus.
- Ajustes distingue los niveles de gestión de hornos, configuración del CJD y copias. Transferencia y perfiles tienen desplegables independientes.

## 0.7.143

- **Ajustes** distingue los niveles de los desplegables y reduce la altura de sus controles. **Copias de seguridad** permite seleccionar todos los archivos y **Notificaciones** incluye los avisos de voz.
- En **Gestión de hornos**, el editor aparece debajo del horno elegido y ofrece guardar, descartar o seguir editando antes de cambiar de formulario.
- La cabecera integra el engranaje en la etiqueta del horno y el menú lateral muestra los iconos de conexión junto al nombre.

## 0.7.142

- Los avisos web de conexión, inicio programado, fin de cocción, pérdida de alimentación e interrupción se pueden oír con voz en español. La alerta de temperatura elevada conserva su sonido específico.

## 0.7.141

- **Alertas** se configura dentro de **Ajustes**. Al desplegar una sección principal se pliega la anterior, y los desplegables internos se pueden abrir de forma independiente.

## 0.7.140

- **Ajustes** mantiene el ancho al desplegar el programador. **Copias de seguridad** se despliega dentro de la misma ventana desde Ajustes o desde el enlace del pie.
- Al pulsar fuera de **Ajustes**, se cierra la ventana.

## 0.7.139

- **Ajustes → Alertas** permite recibir avisos de alimentación, batería e interrupciones registrados por el servidor.
- Android 0.4.39 permite importar hornos del panel, consultar MQTT, elegir una conexión en instalaciones compatibles, probar los canales de notificaciones y consultar desde el menú si hay actualizaciones.

## 0.7.138

- Se refuerzan la validación de programas, la reserva de memorias y la confirmación de órdenes Modbus. El cierre ordena la salida del servidor, sus tareas y SQLite.
- El simulador gestiona escrituras parciales y errores de persistencia. Las copias restauran memorias antiguas y actuales, y la copia previa a una actualización solo se publica después de completarse.
- MQTT conserva en SQLite el cursor de eventos por destino y retoma desde el último evento confirmado por el broker. Se mantienen los eventos pendientes durante ráfagas y reconexiones.
- Se corrigen tiempos observados duplicados tras ajustes del reloj, descargas interrumpidas y escrituras pendientes de la caché del catálogo de hornos.

## 0.7.137

- **Ajustes** despliega la gestión de hornos, sus formularios y los parámetros del CJD en la misma ventana. Plegar los parámetros conserva la edición.
- **Copias de seguridad del panel** identifica las copias de restauración, instalación y migración.
- En Android 0.4.37, **Gestión de hornos** reúne el perfil, la conexión y el acceso a las copias del panel seleccionado.

## 0.7.136

- El aviso web de temperatura elevada aparece en rojo y se mantiene delante de los demás avisos hasta que lo cierres.

## 0.7.135

- **Actualizaciones** unifica el texto de versión y el estado de todos los paneles. Destaca en verde las versiones disponibles y añade **Abrir panel** si falla la consulta directa de un horno enlazado.
- Los avisos de temperatura y los avisos generales suenan durante más tiempo. El botón de alertas y el de perfiles del CJD se llaman **Guardar**.
- Android 0.4.36 ajusta el espacio superior de Actualizaciones, cambia el botón **Buscar actualizaciones** a un tono oscuro y unifica el fondo de Historial local. Los botones de perfil y notificaciones se llaman **Guardar**.

## 0.7.134

- **Actualizar sin programador** permite actualizar una instalación cuyo CJD físico aún no se ha conectado y cuyo puerto USB está ausente. Requiere confirmación individual y vuelve a comprobar el estado antes de instalar. Android 0.4.35 incorpora la misma opción.

## 0.7.133

- La cabecera destaca el nombre del horno, coloca el engranaje a su derecha y agrupa las tres pestañas principales en un bloque con la pestaña activa resaltada.
- **Ajustes → Alertas** permite escoger avisos y umbrales en la web. Incluye dos sonidos de prueba y un aviso específico para temperatura elevada.
- **Mis hornos** muestra PV, SV, el estado y los iconos de conexión de cada panel.
- **Ajustes → Actualizaciones** lista los paneles enlazados y permite actualizarlos por separado o en una tanda confirmada.
- **Gestionar copias de seguridad** permite revisar y eliminar copias seleccionadas desde el panel.

## 0.7.132

- **Mis hornos** pide confirmación si cambias de panel con una curva, observaciones o parámetros del CJD sin guardar. El panel protege también estas ediciones al recargar, actualizar el programa o importar una copia.
- **Copia de seguridad** muestra el espacio libre del servidor y el tamaño de la base de datos, las fotos incluidas y los distintos grupos de copias del panel.
- Cada panel puede guardar una copia SQLite diaria o semanal y ofrecer la última para descargar. Puedes limitar por separado las copias periódicas y las anteriores a una actualización. La programación y el borrado están desactivados de fábrica.

## 0.7.131

- **Ajustes → Gestión de hornos** muestra una ficha con el nombre y la dirección de cada horno. Puedes añadir, editar o eliminar uno sin cambiar los demás, aunque compartan IP. **Mis hornos** conserva su botón **Añadir horno**.
- La lista se sincroniza en segundo plano entre los paneles que ya la comparten. Eliminar un horno requiere confirmación y mantiene intactas las curvas y cocciones. Si lo añades de nuevo en su dirección original, su panel reconoce la ficha.

## 0.7.130

- **Ajustes → Actualizaciones** permite actualizar un panel individual con el horno apagado y sin Modbus si la última lectura confirmó **Parado**. Se muestra la hora de esa lectura y se pide confirmar que el horno sigue apagado. Android 0.4.33 ofrece la misma opción en la tarjeta de cada horno.
- Se mantiene el bloqueo durante una cocción, una pausa, un inicio programado o un fin pendiente de aceptar. La confirmación caduca si vuelve la comunicación. Las actualizaciones en grupo requieren Modbus.

## 0.7.129

- El botón **☰** a la izquierda del logotipo abre **Mis hornos**. El menú lateral sustituye al desplegable y permite cambiar de horno o añadirlo. El horno actual queda marcado y su nombre sigue visible en la cabecera.
- **Ajustes → Gestión de hornos** conserva la edición y la eliminación de enlaces. La app Android 0.4.32 recupera **Añadir horno** al pie de su menú lateral.

## 0.7.128

- El engranaje abre **Ajustes** para el horno seleccionado. Reúne gestión de hornos, programador CJD-9000P, copias de seguridad y actualizaciones. El selector se dedica a cambiar de horno.
- Con Android 0.4.31 el acceso al CJD pasa a **⋮ → Ajustes** junto al perfil y los avisos del horno activo. Las versiones anteriores de la app conservan el engranaje. Solo se solicita la lectura de parámetros al abrir el programador.

## 0.7.127

- **Configuración → Transferir configuración** permite exportar los 27 ajustes editables del CJD-9000P a CSV e importarlos como perfil en otro panel. El archivo conserva el horno de origen, la fecha y el tipo de lectura.
- El destino puede guardar y consultar un perfil antes de conectar su primer CJD. Al disponer de una referencia propia, permite comparar y preparar solo las diferencias seleccionadas. La importación conserva las propuestas pendientes y nunca envía órdenes.

## 0.7.126

- Con el CJD apagado, **Configuración** permite consultar la última referencia del puerto físico y editarla. La **i** roja explica el aviso **Sin lectura confirmada**. En instalaciones anteriores, el panel puede recuperar la referencia de una copia completa y de los cambios verificados del mismo envío.
- **Guardar pendiente** conserva la propuesta en el servidor. Al reconectar, el panel compara los valores y destaca las diferencias. Para escribir hace falta revisar el envío, autorizarlo con la clave y tener el horno comunicado, parado y sin programación.

## 0.7.125

- Al programar una cocción, la memoria elegida queda reservada. En **Mis curvas → Cargar** se identifica con su hora y las demás memorias siguen disponibles con el horno parado. El servidor comprueba la reserva también en las cargas por MQTT.
- El panel conserva los ocho resultados más recientes de inicios programados para los avisos de Android. Distingue el arranque confirmado, la cancelación y la falta de confirmación. Una interrupción al enviar la orden nunca provoca su repetición automática.

## 0.7.124

- Al abrir Configuración durante el arranque, la lectura espera a la conexión. Los fallos temporales permiten un reintento automático y una nueva lectura manual sin salir de la pantalla.

## 0.7.123

- Configuración del programador muestra cada código completo encima de su descripción. Los campos numéricos son más estrechos y los avisos ocupan el ancho de la fila.

## 0.7.122

- Captura única de la configuración al detectar cada nueva cocción. Disponible en el detalle, las comparativas, la copia SQLite y el CSV.
- Acceso al programador desde el engranaje de la cabecera. RUN y AL4 comparten un desplegable con avisos según los valores editados. Otros avisos explican dependencias de CtrL y CF.

## 0.7.121

- En Android, Atrás vuelve del editor a Mis curvas y pide confirmación si se perderían cambios.
- El detalle de una cocción se abre con solo la temperatura desplegada. Nombre, observaciones y foto comparten sección.

## 0.7.120

- Mis cocciones muestra el progreso de preparación y envío de fotos y permite ampliarlas a pantalla completa con los dedos, la rueda o los botones.

## 0.7.119

- El servidor observa la alimentación externa y registra avisos de batería baja en equipos Linux con sensores.
- Se recuperan los horarios futuros desde SQLite tras reiniciar. Hay que volver a confirmarlos antes de la hora elegida.
- El historial indica posibles reinicios al reconectar Modbus y cierra las sesiones interrumpidas en la última lectura disponible.

## 0.7.118

- Configuración de 27 ajustes con validación en pantalla y en el servidor, copia previa y comprobación por lectura. dP, Addr, bAud y dF3 siguen en consulta.
- En equipos físicos hace falta [configurar la clave de órdenes](docs/USO_PYTHON.md#clave-de-órdenes) o tener contraseña web para enviar ajustes, iniciar, repetir, programar, modificar la hora y reanudar. Se bloquean los arranques y reanudaciones por MQTT. La pausa y la parada siguen disponibles.

## 0.7.117

- Las ayudas de configuración explican rangos, opciones y precauciones. AL4 muestra un ejemplo según el margen elegido y run resalta las cuatro cifras del editor.

## 0.7.116

- Configuración del programador con ayuda por parámetro, edición de AL4 y cuatro selectores para run.
- Perfiles y copias por conexión en SQLite, con revisión previa, copia automática y verificación por lectura de los dos ajustes.
- El simulador permite probar los ajustes sin alterar su ciclo térmico.

## 0.7.115

- Nueva pantalla «Configuración del programador» de solo lectura. Una consulta Modbus al abrirla muestra los valores registrados con fecha y hora. No se repite al refrescar el estado.

## 0.7.114

- En las comparativas, los inicios observados se agrupan por tramo y mantienen el orden de las cocciones dentro de cada grupo.
- La columna «Tramo» se ajusta al ancho del encabezado para dejar más espacio a los tiempos y desviaciones.

## 0.7.113

- Cabecera móvil más compacta, con menos espacio vertical entre las pestañas y el selector de horno.
- El detalle de una cocción se abre en una vista independiente. Al volver se conservan filtros, selección y posición del listado. Se pide confirmación si hay cambios sin guardar.

## 0.7.112

- «Control del horno» muestra un aviso estable cuando falla Modbus. La «i» roja explica el último fallo y las posibles causas. El aviso desaparece al recuperar la comunicación.
- Al seleccionar una curva sin lectura de temperatura se mantiene el punto de partida de 25 °C y se retira la etiqueta de referencia.

## 0.7.111

- Las comparativas identifican cada cocción por número, nombre y fecha de inicio. El CSV exportado incluye la fecha y hora en el nombre del archivo.
- Los inicios de tramo se ocultan por defecto. En pantalla completa, «Opciones» permite elegir cocciones y capas. Las etiquetas que se solapan se omiten sin perder la lista de tramos.
- La gráfica conserva la última consigna activa y deja de unirla con las lecturas de reposo tras la parada.
- Con Android 0.4.25, Atrás permite volver desde la comparativa al listado con la selección intacta.

## 0.7.110

- Al editar una curva, el nombre deja de recibir el foco automático para evitar que el teclado tape el editor.
- La comparativa abre una vista propia con la gráfica de temperatura desplegada. Puedes abrir el resto de secciones por separado y volver al listado con la selección y los filtros intactos.

## 0.7.109

- En «Control del horno», la cabecera de la gráfica muestra el nombre de la curva y a la derecha la temperatura máxima y, debajo, la duración. Ambos datos siguen visibles al plegar la gráfica.
- La gráfica, la tabla de tramos y la actividad reciente se pliegan con la misma flecha que «Lecturas en tiempo real». También puedes pulsar el título de cada sección.
- El primer tramo muestra la temperatura inicial sin el prefijo C01.
- «Mis curvas» reúne las cuatro acciones en una fila y omite las descripciones vacías. Intro recorre la tabla del editor manteniendo la cabecera visible.

## 0.7.108

- «Mis curvas» reúne el contador de la biblioteca y los cuatro botones. «Buscar» despliega el filtro por nombre o descripción y lo limpia al cerrarlo.
- Con Android 0.4.24, un corte de red conserva la vista y el borrador abiertos. Los mandos y las escrituras esperan a que el panel vuelva a responder.

## 0.7.107

- En «Control del horno», la temperatura máxima y la duración aparecen debajo del selector de curva. Cuando el selector está visible, el nombre se muestra una sola vez.
- «Gráfica del programa» y «Tramos programados y observados» tienen tarjetas independientes con su propio botón para ocultar o mostrar el contenido.

## 0.7.106

- En «Mis curvas», pulsa una memoria para editar su curva o crear una copia, también desde la última lectura guardada sin Modbus.
- Las ediciones sin conexión se pueden dejar pendientes. Al recuperar la comunicación, se comparan con el programa leído antes de confirmar la carga. Si sigues editando una propuesta, se conserva la referencia inicial.

## 0.7.105

- En «Mis cocciones», cada cocción comparada ocupa una fila numerada en el mismo orden que la leyenda de la gráfica.

## 0.7.104

- Al importar una curva con un nombre repetido, pulsar Intro en el campo del nombre elige «Conservar las dos».
- Escape y «Omitir conflictos pendientes» permiten continuar aunque el nombre escrito para la copia también esté ocupado.

## 0.7.103

- Al reemplazar curvas desde un CSV, ofrece actualizar las memorias coincidentes o cambiar solo la biblioteca.
- Si el horno está ocupado o sin comunicación, guarda las propuestas elegidas para revisarlas al recuperar la disponibilidad.

## 0.7.102

- Propone nombres numerados y editables al conservar una curva con nombre repetido.
- Pide un nombre libre al crear, duplicar o renombrar una curva con un nombre que ya está en la biblioteca.
- Coloca los iconos de información junto al título y al aviso de lectura y simplifica los botones de importación y exportación.

## 0.7.101 — prueba local

- Guarda los CSV individuales con el nombre de la curva y permite exportar la biblioteca completa.
- Importa uno o varios programas, omite los idénticos y ofrece resolver u omitir los conflictos de nombre.
- Muestra la última lectura guardada de las memorias físicas cuando no se confirma la comunicación.
- Añade una papelera al botón Eliminar de la biblioteca.

## 0.7.100

- Permite elegir las horas y los minutos que se muestran en las lecturas en tiempo real de Control del horno.

## 0.7.99

- Permite recorrer con el punto naranja la desviación PV − SV de una cocción a pantalla completa y consultar su valor en cada lectura.

## 0.7.98

- Redibuja la i del botón de ayuda con una forma gruesa e inclinada.
- El selector de curvas muestra una sola opción en verde oscuro y deja las demás sobre un fondo casi negro.

## 0.7.97 — referencia histórica, sustituida

- El icono de ayuda usa un aro verde grueso y una i verde sobre fondo oscuro.
- El selector de curvas de Control del horno usa un fondo verde oscuro y resalta con un verde más luminoso la opción bajo el puntero o el foco.

## 0.7.96 — referencia histórica, sustituida

- Usa un disco verde sólido con una i oscura e inclinada para los botones de ayuda.

## 0.7.95 — referencia histórica, sustituida

- Sustituye el emoji de ayuda por un icono de información acorde con el panel.
- Actualiza la ayuda de las tres pestañas y amplía la documentación de instalación, diagnóstico y mantenimiento.

## 0.7.94 — referencia histórica, sustituida

- Permite que el panel HTTP escuche solo en localhost y conserve el acceso remoto por la entrada PROXY dedicada de Tailscale.

## 0.7.93 — referencia histórica, sustituida

- Con la navegación local habilitada, el selector conserva localhost al cambiar entre los paneles de un mismo equipo en los puertos 8080 y 8090.

## 0.7.92 — referencia histórica, sustituida

- El catálogo compartido agrupa por IP los paneles con los puertos 8080 y 8090 y muestra sus direcciones completas.
- El selector aparece después de Mis cocciones y conserva la pestaña al cambiar de horno.
- El instalador propone 8090 para una nueva instancia del simulador.

## 0.7.91 — referencia histórica, sustituida

- El editor identifica las filas finales sin duración y muestra el último tramo que se incluye en la gráfica.

## 0.7.90 — referencia histórica, sustituida

- Cuando la biblioteca del horno está vacía, Control del horno muestra cómo añadir una curva para habilitar el inicio de cocción.

## 0.7.89 — referencia histórica, sustituida

- Varios paneles pueden usar un catálogo de hornos compartido, editable desde cualquiera de sus miembros.
- Cada panel conserva una copia local de los enlaces si el coordinador queda inaccesible.
- El selector se sitúa a la izquierda e incluye Configurar hornos. MQTT desactivado no genera texto en la cabecera.

## 0.7.88 — referencia histórica, sustituida

- Oculta el indicador MQTT en los paneles que no tienen MQTT habilitado.

## 0.7.87 — referencia histórica, sustituida

- El estado del simulador se distingue de la comunicación Modbus real.
- Un panel físico dedicado puede conservar una asignación explícita como `/dev/ttyUSB1` cuando el adaptador está desconectado.

## 0.7.86 — referencia histórica, sustituida

- El panel web permite añadir, editar y quitar varios hornos en su selector.
- Se puede instalar el simulador como un horno dedicado, con servicio e historial propios.

## 0.7.85 — referencia histórica, sustituida

- Mis cocciones indica cuándo se carga la lista, un detalle o una comparación.

## 0.7.84 — referencia histórica, sustituida

- El formulario de hornos puede abrir el otro panel con los datos del enlace de vuelta ya rellenados.

## 0.7.83 — referencia histórica, sustituida

- Permite configurar desde la cabecera web el nombre del horno local y el nombre y la URL del otro horno.

## 0.7.82 — referencia histórica, sustituida

- Permite nombrar cada horno y elegir el otro panel desde la cabecera web.
- El registro de accesos Android muestra el alias del perfil cuando está configurado.
- Admite dos instalaciones con servicios, puertos y adaptadores USB independientes en un mismo ordenador.

## 0.7.81 — referencia histórica, sustituida

- La gráfica ampliada de Control del horno muestra el tiempo real del tramo y el contador CJD. Un botón de ayuda explica cómo abrir la gráfica y leer sus indicadores.

## 0.7.80 — referencia histórica, sustituida

- El pie muestra Ayuda y Copia de seguridad como enlaces verdes, en la misma línea que el nombre y la versión.

## 0.7.79 — referencia histórica, sustituida

- Control del horno y Mis cocciones muestran las explicaciones al pulsar el botón de ayuda.
- El pie reúne nombre y versión y abre un diálogo para exportar o restaurar copias SQLite.

## 0.7.78 — referencia histórica, sustituida

- Mis curvas empieza por las memorias y muestra ayuda bajo demanda en las memorias, la biblioteca y el editor.

## 0.7.77 — referencia histórica, sustituida

- El actualizador web comprueba el panel en la dirección configurada y libera la unidad temporal tras cada intento. Si revierte una actualización, vuelve a arrancar la versión anterior aunque systemd ya haya descargado el estado de su unidad.

## 0.7.76 — referencia histórica, sustituida

- El CSV de una cocción incluye el programa original si está disponible y los tiempos observados por tramo. Los CSV antiguos siguen siendo compatibles.

## 0.7.75 — referencia histórica, sustituida

- Al volver a Mis curvas desde otra pestaña, el editor recupera la curva que estaba abierta y conserva los cambios sin guardar.

## 0.7.74 — referencia histórica, sustituida

- El editor vuelve a Mis curvas en cuanto se confirma el guardado, incluso si la recarga del listado o la sincronización de memorias se retrasan.

## 0.7.73 — referencia histórica, sustituida

- Al guardar una curva, el editor vuelve a la lista de Mis curvas.

## 0.7.72 — referencia histórica, sustituida

- La leyenda de la comparativa a pantalla completa usa el mismo color que cada curva.

## 0.7.71 — referencia histórica, sustituida

- Actividad reciente registra los accesos desde el navegador por Tailscale una vez por sesión, con el nombre del dispositivo y su IP si están disponibles.

## 0.7.70 — referencia histórica, sustituida

- Actividad reciente registra el nombre y la IP de Tailscale en accesos Android. La entrada local PROXY v2 es opcional para instalaciones que usan el reenvío TCP de Tailscale Serve.

## 0.7.69 — referencia histórica, sustituida

- El panel detecta el final en programadores físicos que vuelven directamente al tramo 1 tras el último tramo de la curva y mantiene FINALIZADO hasta pulsar OK.

## 0.7.68 — referencia histórica, sustituida

- La gráfica ampliada del historial distingue el tiempo del tramo según el reloj del servidor del contador CJD registrado en la lectura seleccionada.

## 0.7.67 — referencia histórica, sustituida

- La gráfica ampliada de una cocción permite recorrer con el dedo o el ratón las lecturas dibujadas y consultar PV, SV y el tramo observado.

## 0.7.66 — referencia histórica, sustituida

- El detalle de Mis cocciones reúne el programa y las lecturas observadas en una sola tabla de tramos.

## 0.7.65 — referencia histórica, sustituida

- Mis cocciones expresa el tiempo observado en minutos y segundos y muestra el programa guardado como tramos con temperaturas inicial y final.
- Si el navegador pierde el acceso al servidor, los indicadores MQTT y Modbus aparecen en gris hasta confirmar su estado.

## 0.7.64 — referencia histórica, sustituida

- La gráfica del programa del horno se abre a pantalla completa durante una cocción con su tramo, estado, tiempo y temperaturas en directo.

## 0.7.63 — referencia histórica, sustituida

- Mis cocciones permite volver a iniciar o programar una cocción cerrada con el programa guardado.
- Actividad reciente registra la detección y descarga de versiones, la apertura y el cierre del panel y los accesos desde la app Android.

## 0.7.62 — referencia histórica, sustituida

- Actividad reciente inicia plegada y consulta los eventos al abrirse.

## 0.7.61 — referencia histórica, sustituida

- La gráfica de lecturas en tiempo real comparte la altura de la gráfica del programa del horno.

## 0.7.60 — referencia histórica, sustituida

- El aviso de inicio programado aparece entre el estado del horno y los recuadros de temperatura.

## 0.7.59 — referencia histórica, sustituida

- Tramo actual muestra un guion cuando la cocción está parada o finalizada.

## 0.7.58 — referencia histórica, sustituida

- El navegador pide un estado más ligero, recibe solo los eventos nuevos y reutiliza recursos estáticos y gráficas que no han cambiado.
- Una consulta de estado que falla por un corte breve se reintenta una vez.

## 0.7.57 — referencia histórica, sustituida

- Tramo actual usa el número de tramos de la gráfica y la tabla del programa.

## 0.7.56 — referencia histórica, sustituida

- El actualizador vuelve a descargar el paquete si la conexión se interrumpe o la respuesta llega incompleta. Si se agotan los intentos, muestra un aviso en español.

## 0.7.55 — referencia histórica, sustituida

- El tiempo del tramo muestra el porcentaje dentro de la barra y la hora de la última lectura queda entre el estado y los mandos.

## 0.7.54 — referencia histórica, sustituida

- El estado y los mandos comparten la fila superior de Control del horno. Las cuatro lecturas vuelven a tener recuadros propios y la última lectura aparece debajo.

## 0.7.53 — referencia histórica, sustituida

- Control del horno reúne el estado, las lecturas y los mandos en una tarjeta compacta con la PV y la SV juntas y el tiempo junto al tramo.

## 0.7.52 — referencia histórica, sustituida

- La tabla de Control del horno termina en el último tramo programado. El editor muestra un guion en la temperatura inicial de los tramos vacíos al final de la curva.

## 0.7.51 — referencia histórica, sustituida

- Las gráficas de temperatura y desviación de Mis cocciones tienen una altura más cercana a las del resto del panel.

## 0.7.50 — referencia histórica, sustituida

- Las gráficas de temperatura y desviación de Mis cocciones se pueden ampliar a pantalla completa con zoom de dos dedos en móvil.

## 0.7.49 — referencia histórica, sustituida

- Al editar una curva que coincide con una memoria, el panel permite guardar solo en la biblioteca, actualizar la memoria o dejarla pendiente hasta recuperar la conexión. Las lecturas confirmadas y las propuestas se guardan por separado.

## 0.7.48 — referencia histórica, sustituida

- Android puede pedir al servidor una consulta inmediata de la versión web publicada.

## 0.7.47 — referencia histórica, sustituida

- Las pestañas aprovechan la cabecera de navegación. Las acciones de curvas y cocciones aparecen junto a sus contadores.
- Control del horno unifica títulos, márgenes y fondos y destaca el selector de curvas mientras esté vacío.
- La lista de cocciones muestra la información esencial. El ID, la memoria y el número de lecturas se consultan en el detalle.

## 0.7.46 — referencia histórica, sustituida

- Favoritas en Mis curvas y en la selección de arranque, y orden por fecha, duración, nombre y máxima PV en Mis cocciones.
- Mandos visibles según el estado del horno y paneles de actividad y lecturas más compactos.
- Una foto JPEG comprimida por cocción, disponible bajo demanda también en comparativas y guardada en SQLite.
- Aviso de actualización cuando el horno está disponible y enlaces de Android al detalle de una cocción.
- MQTT publica FINALIZADO hasta confirmar con OK y distingue el fin natural de una parada manual en el historial.

## 0.7.45 — referencia histórica, sustituida

- La ventana de inicio muestra las curvas de la biblioteca en dos columnas de tarjetas con su temperatura máxima y duración. Solo se desplaza la cuadrícula.

## 0.7.44 — referencia histórica, sustituida

- En escritorio, el selector de curvas de Control del horno se abre sobre el seguimiento de la cocción y deja visible la gráfica.
- Al pulsar Iniciar sin selección, el panel abre una ventana con todas las curvas de la biblioteca.

## 0.7.43 — referencia histórica, sustituida

- En reposo, Control del horno espera a que se seleccione una curva para mostrar la gráfica, los indicadores y la tabla del programa.

## 0.7.42 — referencia histórica, sustituida

- La vista de programa en Control del horno usa la altura de gráfica y los indicadores de temperatura y duración de Mis curvas. En pantallas anchas, el resumen queda a la izquierda.

## 0.7.41 — referencia histórica, sustituida

- Control del horno usa la memoria 4 cuando la curva seleccionada necesita cargarse. El aviso aparece en la confirmación habitual de inicio o programación.

## 0.7.40 — referencia histórica, sustituida

- Control del horno permite elegir cualquier curva de la biblioteca, reutiliza una memoria coincidente y pide confirmación si necesita sustituir el contenido de una memoria.
- Durante las pruebas, el servicio instalado permite actualizar desde el navegador en redes privadas sin exigir una contraseña.

## 0.7.39 — referencia histórica, sustituida

- La cuenta atrás omite las horas cuando quedan menos de 60 minutos.
- Las lecturas en tiempo real se pueden consultar en ventanas de 3 minutos, 30 minutos y 3 horas.
- El historial cierra la escala al final de las lecturas en cocciones terminadas, salvo si el programa original visible es más largo. Las marcas indican inicios de tramo y omiten el reinicio del contador al parar.

## 0.7.38 — referencia histórica, sustituida

- La tabla de tramos de Mis cocciones expresa la duración programada y la observada en minutos, también al comparar cocciones.

## 0.7.37 — referencia histórica, sustituida

- Control del horno muestra **Finalizado** al completarse la cocción y conserva en verde la gráfica y los tramos. El botón **OK** vuelve a la vista en reposo.

## 0.7.36 — referencia histórica, sustituida

- El aviso de avance explica que usa la temperatura objetivo en rampas y el contador de minutos en mesetas.

## 0.7.35 — referencia histórica, sustituida

- Actividad reciente se puede ocultar y volver a mostrar. La tabla de tramos expresa la duración real en minutos, con los segundos restantes cuando los hay.

## 0.7.34 — referencia histórica, sustituida

- Mis curvas conserva la C01 registrada al arrancar en las curvas que coinciden con la cocción activa. Las demás muestran 25 °C de referencia mientras dure la cocción.

## 0.7.33 — referencia histórica, sustituida

- La gráfica de desviación en Mis cocciones ajusta su escala al tiempo registrado, aunque se muestre el programa completo en la gráfica superior. Las dos gráficas aprovechan el ancho disponible y se redimensionan con la ventana.

## 0.7.32 — referencia histórica, sustituida

- El aviso de inicio programado aparece debajo de los mandos con una etiqueta corta para el USB, la fecha y la cuenta atrás. El botón se llama Gestionar programación.
- Conservar o modificar la programación tienen el mismo estilo. El diálogo de conexión reserva el verde para pasar del simulador al USB.

## 0.7.31 — referencia histórica, sustituida

- Cada inicio programado queda ligado al simulador o al puerto USB seleccionado y se conserva al cambiar de origen. Si el origen sigue inactivo cuando llega su hora, la programación vence y se registra en Actividad reciente.

## 0.7.30 — referencia histórica, sustituida

- Cancelar programación pide confirmación y permite conservar la cocción o cambiar su fecha y hora. El formulario muestra la fecha y hora vigentes y conserva la memoria y el programa elegidos.

## 0.7.29 — referencia histórica, sustituida

- Mis cocciones recibe puntos agrupados por tiempo con los extremos originales de PV, SV y PV−SV. Las zonas sin lecturas conservan sus cortes.
- El servidor reutiliza la gráfica y las estadísticas de las últimas cocciones cerradas que se han consultado. El nombre, las observaciones y los eventos se leen de SQLite en cada petición.

## 0.7.28 — referencia histórica, sustituida

- El detalle y la comparación de cocciones largas limitan los puntos enviados y comprimen la respuesta cuando el navegador admite gzip. Las estadísticas y la exportación siguen usando todas las lecturas.
- Las consultas del historial se ejecutan sin bloquear el registro de temperaturas. El navegador comparte las peticiones repetidas al mismo detalle y mantiene la actualización de estado durante la carga.

## 0.7.27 — referencia histórica, sustituida

- Las gráficas de vista previa de Mis curvas y Control del horno empiezan en 25 °C de referencia hasta confirmar la lectura de PV.

## 0.7.26 — referencia histórica, sustituida

- Al alternar entre USB y simulador, Control del horno y Mis curvas actualizan las memorias y las gráficas con las lecturas del origen seleccionado.

## 0.7.25 — referencia histórica, sustituida

- Un corte temporal de Modbus conserva el inicio programado. El panel verifica el programador y la memoria al recuperar la comunicación y cancela el inicio si llega la hora sin una lectura confirmada.

## 0.7.24 — referencia histórica, sustituida

- Al copiar y renombrar una curva del programador, los guardados y reintentos actualizan la misma ficha. Los indicadores de memoria muestran una sola vez cada nombre coincidente.

## 0.7.23 — referencia histórica, sustituida

- Botones de acción más bajos en el panel web, con el tamaño de los botones de Mis curvas.
- Tarjetas de memoria con número en verde y chevrón. Mis curvas separa temperatura máxima y duración programada en dos indicadores y destaca en verde las coincidencias con las memorias.

## 0.7.22 — referencia histórica, sustituida

- Las memorias modificadas del simulador se guardan en SQLite y se recuperan al reiniciar o al volver del modo USB.
- El selector de destino en Mis curvas muestra el programa actual de cada memoria, igual que al iniciar una cocción.

## 0.7.21 — referencia histórica, sustituida

- El aviso de conexión USB mantiene el último diagnóstico mientras el puerto se estabiliza entre intentos.

## 0.7.20 — referencia histórica, sustituida

- Aviso para pasar del simulador al modo físico tras confirmar una respuesta Modbus del programador. La detección es de solo lectura y requiere confirmación para cambiar de modo.
- Aviso tras un minuto sin conexión inicial en USB, con diagnóstico del adaptador, del puerto y de la respuesta del CJD‑9000P. El modo USB se conserva si una lectura nueva confirma la reconexión antes del cambio. Disponible también en la vista `/movil`.

## 0.7.19 — referencia histórica, sustituida

- Mensaje en español cuando el programador no responde a una lectura por RS485.

## 0.7.18 — referencia histórica, sustituida

- Consulta ligera para la vigilancia Android y menor frecuencia de actualización del historial web.
- Exportaciones CSV y copias SQLite servidas en bloques, con el formato y las fechas UTC conservados.
- Documentación de instalación, uso remoto y Android reorganizada.

## 0.7.17 — referencia histórica, sustituida

- El punto final de la gráfica y la fila del último tramo se muestran en verde cuando se confirma el fin de la cocción. Una parada manual conserva el último avance observado.

## 0.7.16 — referencia histórica, sustituida

- Vista compacta `/movil` con las tres pestañas siempre visibles al desplazarse.
- Hora local del dispositivo en los avisos de inicio programado de Actividad reciente.
- Tabla de tramos sin desplazamiento interno, con duración programada y tiempo real observado en marcha.
- Paginación de Actividad reciente desde SQLite y retirada de los mandos de prueba del simulador de la interfaz web.

## 0.7.15 — referencia histórica, sustituida

- Guías de ayuda integradas para Mis curvas, Control del horno y Mis cocciones.
- Actualización de la cabecera y sincronización de los mandos del panel con el estado del programador.

## 0.7.14 — referencia histórica, sustituida

- El eje de tiempo de las gráficas termina en la duración de la serie visible más larga, sin redondear al siguiente intervalo.

## 0.7.13 — referencia histórica, sustituida

- Sondeo Modbus habitual de cuatro consultas cuando está disponible la lectura en bloque.
- Importación de los CSV de cocciones del comunicador original, con y sin columna UTC.

## 0.7.12 — referencia histórica, sustituida

- Barra superior más compacta y etiquetas cortas en el selector USB, con la ruta estable conservada para la conexión.

## 0.7.11 — referencia histórica, sustituida

- Botón Actualizar programa en la barra superior cuando hay una versión nueva y el programador está parado, comunicado y sin una cocción programada.

## 0.7.10 — referencia histórica, sustituida

- El desplegable Conexión detecta los puertos USB del equipo y guarda el puerto elegido para el programador.

## 0.7.9 — referencia histórica, sustituida

- Botones más anchos en Mis curvas, con dos por fila.
- La gráfica del programa en Control del horno se ajusta al ancho disponible de su marco y se retira el aviso de importación de Mis cocciones.

## 0.7.8 — referencia histórica, sustituida

- Los botones de Mis curvas se distribuyen en dos filas y las gráficas se ajustan al ancho disponible de su marco.
- Se retira el rótulo CJD-9000P de la cabecera de Mis cocciones.

## 0.7.7 — referencia histórica, sustituida

- Tiempo de tramo transcurrido y total en minutos y segundos, con porcentaje debajo de la barra de progreso. Los segundos transcurridos se estiman entre lecturas del programador.
- Cabeceras más compactas, versión en el pie derecho y retirada del subtítulo de Mis cocciones.

## 0.7.6 — referencia histórica, sustituida

- El inicio programado usa un calendario y desplegables separados para hora y minutos.

## 0.7.5 — referencia histórica, sustituida

- Control del horno más compacto, con la leyenda debajo de la gráfica de la memoria.
- Inicio programado de una memoria mediante fecha y hora, confirmación desde Iniciar y cuenta atrás con cancelación. El worker conserva la programación mientras el servicio está en ejecución.

## 0.7.4 — referencia histórica, sustituida

- Mis curvas da más espacio a las gráficas, marca los límites de tramo y agrupa las acciones en botones compactos.
- La descripción de la biblioteca aparece junto al contador y se simplifican la cabecera de Mis curvas y el indicador del modo físico.

## 0.7.3 — referencia histórica, sustituida

- Seguimiento de la cocción más compacto, con barra de progreso del tramo y puntos de referencia en la gráfica.
- Las memorias en Mis curvas llevan al perfil coincidente o permiten crear uno a partir de su contenido.
- La selección de memoria en Control muestra los perfiles coincidentes y la interfaz distingue los avisos del simulador.

## 0.7.2 — referencia histórica, sustituida

- Lanzador descargable bin/instalar-cjd.sh: comprueba Linux, distribución, usuario normal, curl/tar/mktemp y Python >=3.11 con SQLite/SSL/venv; ofrece paquetes base y abre el asistente de la misma versión.
- Generación automática durante empaquetado solo cuando cambia la versión fuente; conserva contenido y fecha si no cambia. Descarga por HTTPS desde la rama de versión y comprueba la versión del archivo antes de iniciar el asistente.
- Modo --check sin descarga ni instalación y modo --version. El lanzador se incluye en paquete y copia instalada.

## 0.7.1 — referencia histórica, sustituida

- Lanzador específico Fedora y comprobación del entorno Python tras instalar paquetes DNF; rechazo explícito de instalación como root y Fedora Atomic no verificado.
- Preparación opcional de permisos dialout y puerto HTTP en una zona firewalld elegida, con reglas runtime/permanentes y sin recarga global. No conecta al horno ni cambia SELinux.
- Guía de instalación y comprobación de servicio tras reinicio en Fedora. Pruebas de integración del asistente en Debian y pasos Fedora simulados; aceptación nativa Fedora pendiente.

## 0.7.0 — referencia histórica, sustituida

- Asistente de instalación Linux: carpeta, MQTT opcional, credenciales, red/puerto, contraseña web opcional, soporte USB y servicio. Entorno virtual aislado, dependencias con hash, inicialización y backup SQLite.
- Configuración privada del despliegue y contraseña web PBKDF2 salada; API compatible con clave anterior y contraseña Unicode. Servicio respeta configuración y comprueba salud sin revelar datos.
- Validación en instalación temporal con HTTP real, simulador y todas las dependencias opcionales; sin conexión al horno. Las rutas apt/dnf de instalación de paquetes necesitan verificación en cada distribución.

## 0.6.1 — referencia histórica, sustituida

- Sustituido el checkbox por un desplegable Conexión: Simulador o USB · /dev/ttyUSB1. Conserva selección, bloqueo durante cocción y cambio por el único worker.
- Instalador de servicio systemd de usuario con linger para arrancar con Debian sin iniciar sesión; valida la unidad, guarda copia SQLite y conserva el directorio data y los archivos privados actuales.
- Plantilla de servicio corregida: no cambia la ubicación de los datos, no depende de default.target para iniciarse y conserva acceso LAN y credenciales por archivo. Reinicio ante fallo y registro en journald.
- Servicio instalado, activo y habilitado en el LXC; `Linger=yes` comprobado tras el paso de administrador para arrancar sin sesión. Sin dependencias nuevas del producto ni reinicio del sistema operativo.

## 0.6.0 — referencia histórica, sustituida

- Recuperados estilo y textos de los indicadores antiguos MQTT/Modbus; checkbox Simulador junto a ellos.
- Marcado usa el PTY simulado; desmarcado selecciona Modbus RTU en `/dev/ttyUSB1`, con 9600 8N2 y dirección 1 del comunicador recuperado. Se conserva la selección al reiniciar.
- Cambio gestionado por un solo worker: cierra el transporte anterior, limpia cachés y selección, bloquea cambios durante cocción y rechaza órdenes en cola destinadas al modo anterior. No envía órdenes de cocción al conectar/cambiar modo.
- Adaptador serie con PyModbus 3.11.4/pyserial 3.5 opcionales y hashes fijados; exclusión, reconexión, estabilización, respaldo de lectura dinámica y verificaciones del worker. Sin repetición automática de escrituras.
- Esquema SQLite 4 con backup previo: origen simulado/físico en sesiones y mensajes MQTT, preservando registros anteriores como simulados.
- Configuración opcional `.modbus.json` privada y plantilla pública; herramientas ficticias desactivadas en modo físico. Adaptador validado solo contra PTY propio; no se ha abierto el puerto del horno.

## 0.5.5 — referencia histórica, sustituida

- RTU y MQTT comparten estilo, altura y fondo verdoso cuando están conectados; conservan estados independientes.
- Configuración MQTT real mantenida en `.mqtt.json`, ignorada por Git y con permisos privados; nueva plantilla pública `mqtt.example.json` sin credenciales.
- Exclusión explícita del archivo privado también en el empaquetado, incluso si se encuentra dentro de un subdirectorio de fuentes. Se distribuye únicamente la plantilla.

## 0.5.4 — referencia histórica, sustituida

- Mis curvas, Control del horno y Mis cocciones ocupan el ancho disponible del navegador, conservando márgenes y adaptación móvil.
- Eliminada la insignia superior de estado duplicada; se conserva la tarjeta de seguimiento con PARADO rojo, FUNCIONANDO verde y PAUSADO azul claro.
- Botón MQTT junto al indicador RTU cuando la integración está habilitada: verde con conexión/suscripción confirmadas, rojo sin conexión y pendiente durante suscripción. Al pulsarlo muestra broker, temas y mensajes históricos pendientes, sin credenciales.
- Si falla el servidor local, MQTT se muestra sin confirmar para evitar un verde basado en datos antiguos. Sin cambios de transporte ni persistencia.

## 0.5.3 — referencia histórica, sustituida

- PAUSADO se muestra en azul claro en la tarjeta de estado y en la insignia superior, por indicación del usuario. PARADO rojo y FUNCIONANDO verde.

## 0.5.2 — referencia histórica, sustituida

- Corregido el indicador de Control que tenía fondo/texto verdes fijos: PARADO aparece en rojo, FUNCIONANDO en verde y PAUSADO en ámbar. Sin comunicación se muestra neutro.
- La tarjeta de seguimiento y la insignia superior usan el mismo estado confirmado. Sin cambios de comunicación, datos ni dependencias.

## 0.5.1 — referencia histórica, sustituida

- Corregida la omisión de los temas históricos `coccion/event` y `coccion/state`: se emiten INICIO, PAUSA, REANUDACION, FIN y lecturas correlacionados por `run_id`, con los nombres/campos del comunicador antiguo.
- Snapshot de 20 puntos y nombre en INICIO; cierre confirmado al observar PARADO, o no confirmado si el servicio interrumpe una sesión. No se inventa un archivo CSV ni se descartan ensayos cortos por temperatura.
- Cola de salida en la misma transacción SQLite que guarda la sesión/lectura/cierre. Entrega ordenada QoS 1, borrado solo tras PUBACK, recuperación tras desconexión/reinicio y `event_id` estable para reconocer retransmisiones.
- Esquema SQLite 3 con copia consistente del esquema anterior; ninguna modificación de PostgreSQL ni de archivos HA. El modo sin MQTT no acumula mensajes históricos.
- Se amplía el diagnóstico con el ciclo histórico y la opción de verificar el simulador activo sin crear un segundo puente. Prueba real superada con el mismo run_id y cola vacía; 63 pruebas Python superadas. Confirmar recepción del broker no equivale a comprobar inserción en el historial de HA.

## 0.5.0 — referencia histórica, sustituida

- MQTT bidireccional opcional con los temas históricos `horno/cjd9000p/...`: telemetría y memorias del simulador, eventos, RUN/PAUSE/RESUME/STOP, selección y carga verificada sin inicio implícito.
- Home Assistant discovery con sensores y controles, estado de disponibilidad por acción y republicación tras reconexión/nacimiento de HA.
- Mismo worker para órdenes web y MQTT; origen Home Assistant en el historial, plazos y validación antes de escribir, rechazo de retenidos y deduplicación persistente sin reenvío de órdenes.
- Configuración privada extraída como datos del original, sin ejecutarlo ni distribuir credenciales. paho-mqtt 2.1.0 fijado con hash como dependencia opcional; no se necesita en modo local.
- Indicador MQTT separado de RTU y API sin credenciales. El horno físico y su puerto siguen sin habilitarse.
- Prueba real contra el broker del usuario y simulador temporal: autenticación, lecturas, ciclo de control, duplicados y cambios locales publicados. Detalles y límites en `docs/MQTT.md`.

## 0.4.1 — referencia histórica, sustituida

- La gráfica de desviación PV − SV se muestra por defecto al abrir el detalle o la comparación de cocciones. Se conserva su casilla para ocultarla voluntariamente.
- Corregida la omisión de `checked` en el HTML: la lógica y las pruebas con DOM simulado asumían la opción activa, pero el documento real la iniciaba desmarcada.
- Sin cambios de datos ni dependencias. La aceptación visual/táctil continúa pendiente.

## 0.4.0 — referencia histórica, sustituida

- Historial con etiquetas visibles T1/T2…, incluido primer tramo; marcas calculadas antes del muestreo y listado accesible de sus tiempos.
- Temperatura y desviación comparten escala temporal, incluso al mostrar/ocultar programa; título y leyenda de desviación, escala simétrica y línea de cero.
- Cortes de trazado en huecos de comunicación, conservando extremos tras reducción; franjas de pausa basadas en estado PAUSA registrado, nunca en SV estable.
- Comparación con diferencias Δ y continuidad en escala fija 0–100; análisis por tramo con desviación media firmada.
- Detalle de sesiones abiertas actualizado hasta el cierre sin sobrescribir borradores de nombre/observaciones ni desplazar la pantalla.
- Colores y barras compatibles con la política CSP existente, sin estilos en línea bloqueados.
- Estado de comunicación con arranque/fallo/datos antiguos, antigüedad monotónica y detección de worker detenido; error de eventos separado del enlace RTU. Solicitudes del navegador con timeout, sin reenvío automático de órdenes.
- Relectura dinámica al terminar de sincronizar memorias y rechazo de cambios de memoria/escala durante el sondeo. Error inicial registrado una vez; errores de E/S tratados como comunicación fallida.
- 34 pruebas Python y regresiones de interfaz con V8/DOM simulado. Sin dependencias ni migraciones nuevas; aceptación visual/táctil pendiente.
- El USB físico sigue sin habilitarse: esta versión solo abre el PTY del simulador. Diagnóstico y matriz de casos físicos pendientes en `docs/DIAGNOSTICO_MODBUS.md`.

## 0.3.0 — referencia histórica, sustituida

- Importar curva e Importar cocción con formato admitido explicado; la cocción importada se abre tras añadirla a SQLite.
- Selección de una sesión para Ver gráfica o de dos a siete terminadas para Comparar gráficas; selección pulsando la fila e indicador de observaciones.
- Observaciones individuales junto a la gráfica y por cocción en la comparación; borrado de seleccionadas con confirmación y protección de sesiones abiertas.
- Paleta original, barras de resultados y tabla con número de tramo a la izquierda y una columna por cocción. Detalle individual que reúne programa y datos observados.
- Opciones Programa original, Marcar segmentos y Marcar eventos; se conservan PV/SV, desviación, exportación CSV y cronología.
- Memorias como botones completos, selección verde independiente de SPC y ocultación durante marcha/pausa. Sin desplegable duplicado.
- Mostrar/Ocultar gráfica y tabla en Control; tiempo programado del tramo junto al tiempo observado virtual.
- Sin cambios de esquema SQLite ni dependencias nuevas. Revisión visual/táctil en navegador pendiente; no se ha conectado con el horno físico.

## 0.2.0 — referencia histórica, sustituida

- Interfaz oscura con acentos verdes basada en el manual y las tarjetas de referencia: Mis curvas, Control del horno y Mis cocciones.
- Biblioteca con fichas gráficas, acciones propias y memorias separadas; editor de 19 recorridos con C01/PV no editable; carga con selección y resumen independientes.
- Control con Iniciar, Pausar, Reanudar y Parar visibles; RUN requiere memoria explícita y no carga perfiles implícitamente; programa, avance y tabla de tramos.
- Historial con búsqueda, filtros, agrupación por programa y comparación de hasta siete sesiones terminadas; PV/SV, eventos, desviación y estadísticas sobre todas las lecturas.
- Nombre y observaciones por sesión, borrado confirmado de terminadas y migración aditiva al esquema SQLite 2 con copia previa del esquema inicial.
- Acceso LAN sin contraseña conservado mediante `--no-auth`. Sin paquetes externos nuevos. Pruebas y documentación actualizadas.
- Pendientes: aceptación visual en navegador/pantalla táctil, otras plataformas e integración física RS485. No se ha conectado con el horno real.

## 0.1.1 — referencia histórica, sustituida

Primera entrega pública con simulador, biblioteca, control e historial local; opción de acceso LAN sin contraseña. La versión vigente del producto se obtiene de `cjd_panel.__version__`.
