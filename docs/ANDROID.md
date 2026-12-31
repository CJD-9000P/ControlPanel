# Instalar y usar CJD Control Panel en Android

La app funciona con el **CJD‑9000P**, un adaptador **RS485–USB** y el [servidor Python](../INSTALLACION.md) en un **equipo Linux junto al programador**. Puedes practicar con el simulador antes de conectar el equipo físico. La app necesita llegar al servidor por red.

## Instalar y conectar

1. Instala el [APK firmado más reciente](https://raw.githubusercontent.com/CJD-9000P/ControlPanel/refs/heads/codex/android-updates/android/latest.apk). El APK admite Android 8.0 o superior. Si Android lo pide, autoriza la instalación desde la aplicación que abrió el archivo.
2. Al configurar el primer horno, escribe solo la IP del servidor, por ejemplo `192.168.1.50`. Android busca los paneles en **8080** (horno físico) y **8090** (simulador). Elige el panel que quieras y escribe la contraseña, si está activada. Si usas otro puerto, indica la dirección completa, por ejemplo `192.168.1.50:8081`. También se admiten URLs HTTPS. La app añade `/movil` automáticamente.
3. Comprueba que cargan **Mis curvas**, **Control del horno** y **Mis cocciones**. Los iconos verdes de información abren la ayuda de cada sección. [Guía práctica del panel](MANUAL_CJD9000P.md) Si el móvil está en otra red, conecta primero el acceso privado entre el móvil y el Linux. Si accedes desde el navegador del móvil, recomendamos añadir `/movil` a la dirección, por ejemplo `http://192.168.1.50:8080/movil`.

## Avisos y archivos

Activa los avisos que quieras en **Ajustes** y permite las notificaciones en Android. La vigilancia consulta el panel en segundo plano. El recordatorio silencioso es el estado del servicio. Los permisos y la vigilancia en segundo plano deben estar activos para recibir avisos.

Las alertas del horno tienen un sonido propio de CJD. Puedes cambiarlo desde **Ajustes de Android → Notificaciones**. Si ya habías silenciado el canal o elegido un sonido personalizado en un Android que permite consultarlo, se conserva esa elección.

### Avisos de programación

Con **Android 0.4.30 y panel 0.7.125** o posteriores, activa el aviso de inicio programado en **Ajustes** para cada horno. El panel guarda los ocho resultados más recientes. Tras la primera conexión, Android comprueba los resultados nuevos aunque hayas cambiado de horno o hayas perdido la conexión. Los anteriores a la primera lectura se omiten.

- **Cocción programada iniciada** confirma que el panel ha detectado el arranque en la memoria prevista.
- **Inicio programado cancelado** indica el motivo, por ejemplo una memoria modificada o la falta de Modbus a la hora prevista. Si tú cancelas desde el panel, normalmente no se genera otro aviso.
- **No se ha podido confirmar el inicio** aparece si el móvil conocía la programación y sigue sin recibir datos del servidor 30 segundos después de la hora prevista. Al reconectar consulta el resultado. Si el propio servidor tampoco pudo verificar el arranque, verás **Inicio sin confirmar**. Comprueba el programador antes de actuar. El móvil nunca repite la orden de inicio.

Si la última lectura indicaba una cocción en marcha, Android avisa después de dos minutos sin datos válidos del panel. Una contraseña rechazada, un error del servidor o una respuesta incompleta mantienen el contador en marcha. Un panel que informa de una pérdida de Modbus sigue accesible. Puedes consultar los avisos guardados en **⋮ → Historial local**.

El teléfono tiene que seguir teniendo acceso al panel para recibir sus cambios. Las notificaciones pueden retrasarse o perderse. Comprueba el estado del horno directamente en su programador. Los botones de importación y exportación de CSV abren el selector de archivos de Android.

## Ayuda y actualizaciones

**⋮ → Ayuda** resume los requisitos y la conexión. En **⋮ → Acerca de** puedes consultar la versión. En **⋮ → Actualizaciones** se revisan Android y los paneles de todos los perfiles.

- **Android** descarga el APK de GitHub, comprueba su integridad y firma y abre la confirmación de instalación. Puede pedir permiso la primera vez. Si Play Protect bloquea la instalación, detente y comprueba el origen del APK.
- Para un solo panel pulsa **Actualizar** en su tarjeta. Con **Actualizar paneles disponibles** puedes revisar la lista y actualizar por turnos. Deja abierto el centro hasta que acabe. Cada panel debe estar comunicado, parado y sin programación pendiente. Si cambia su estado o versión, la app lo omite. Si el servidor comunica un fallo, verás su mensaje. Cuando el reinicio quede sin confirmar, pulsa **Buscar actualizaciones** antes de reintentarlo.
- Con Android 0.4.33 y el panel 0.7.130 o posteriores, **Actualizar sin Modbus** permite actualizar un horno apagado desde su tarjeta individual. El servidor debe seguir accesible y haber registrado **Parado** antes de la desconexión. Comprueba el nombre del horno y la hora de la última lectura. Confirma solo si sabes que está apagado. Nunca actualices durante una cocción, aunque esté en pausa. Los paneles sin Modbus quedan fuera de la actualización en grupo.

Si pierdes la conexión con el panel abierto, el icono de red se pone rojo. Verás los últimos datos recibidos y podrás seguir escribiendo en el formulario. Espera a recuperar la conexión para guardar o enviar órdenes. La app recupera las lecturas sin recargar la página. El borrador solo se conserva mientras permanezca abierta esa vista. Las alertas de temperatura abren **Control del horno** y las de final abren la cocción si el servidor dispone de su detalle.


## Perfiles y solución de problemas

Pulsa el logotipo CJD o el nombre verde del horno para abrir **Mis hornos**. También puedes deslizar desde el borde izquierdo. Toca una tarjeta para cambiar de horno. Al pie del menú, **＋ Añadir horno** crea un perfil y lo selecciona al guardar. El catálogo compartido en la web y los perfiles de avisos del móvil se gestionan por separado.

## Ajustes del horno seleccionado

En **⋮ → Ajustes** puedes gestionar los perfiles del móvil. El nombre superior indica el horno al que se aplican los avisos y los ajustes del programador.

- En **Gestión de hornos** puedes editar el nombre, el alias de Actividad reciente, la dirección y la contraseña. Pulsa **Guardar** para aplicar los cambios. Si hay varios, **Quitar este horno** elimina el perfil del móvil y sus avisos tras pedir confirmación. El historial del servidor se conserva.
- **Límites de aviso** permite definir la temperatura máxima y la diferencia entre PV y SV en rampas de subida. Guarda los límites por separado.
- **Notificaciones** permite elegir qué avisos recibir de ese horno. Pulsa **Guardar**. El sonido y la vibración se ajustan en los canales de notificaciones de Android.
- En **Copias de seguridad → Abrir copias del panel** abre las copias del panel seleccionado para importar, exportar o gestionar las existentes.
- **Programador CJD-9000P** abre los parámetros, perfiles y copias del programador del horno seleccionado. Abrir **Ajustes** por sí solo no solicita una lectura al CJD.

**Importar hornos del panel** añade solo los perfiles seleccionados y conserva los perfiles y contraseñas existentes. **Conexiones** muestra MQTT y permite cambiar entre USB y simulador cuando la instalación admite ambos modos. **Notificaciones** incluye una prueba para cada canal. Puedes consultar los ajustes del móvil aunque el servidor esté desconectado. Si el servidor responde y el programador está apagado, el panel puede mostrar la última lectura guardada con su aviso de lectura sin confirmar.

| Mensaje o síntoma | Comprobación |
|---|---|
| No se encontró un panel en esa IP | Verifica que el móvil llega al Linux y que el panel usa 8080 o 8090. Si usa otro puerto, escríbelo junto a la IP. |
| La app carga el panel pero Modbus aparece desconectado | Comprueba el programador y el adaptador USB en el servidor. |
| El móvil abre la web pero no llegan avisos | Revisa el permiso de notificaciones, el perfil elegido y si el evento correspondía a una cocción activa. |
| Android dice que no hay actualización del panel web | Comprueba en el navegador la versión del servidor y su estado. El servidor necesita poder consultar GitHub. |

[Direcciones y Tailscale](ACCESO_RED.md) · [Diagnóstico del panel](DIAGNOSTICO.md)

## Volver desde una comparativa

En Android, **Atrás** cierra primero las opciones abiertas o la gráfica ampliada. Desde la comparativa vuelve a **Mis cocciones** con los filtros y la selección que tenías.
