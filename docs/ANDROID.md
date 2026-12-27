# Instalar y usar CJD Control Panel en Android

La app funciona con el **CJD‑9000P**, un adaptador **RS485–USB** y el [servidor Python](../INSTALLACION.md) en un **equipo Linux junto al programador**. Puedes practicar con el simulador antes de conectar el equipo físico. La app necesita llegar al servidor por red.

## Instalar y conectar

1. Instala el [APK firmado más reciente](https://raw.githubusercontent.com/CJD-9000P/ControlPanel/refs/heads/codex/android-updates/android/latest.apk). El APK admite Android 8.0 o superior. Si Android lo pide, autoriza la instalación desde la aplicación que abrió el archivo.
2. En **⋮ → Ajustes**, escribe solo la IP del servidor, por ejemplo `192.168.1.50`. Android busca los paneles en **8080** (horno físico) y **8090** (simulador). Elige el panel que quieras y escribe la contraseña, si está activada. Si usas otro puerto, indica la dirección completa, por ejemplo `192.168.1.50:8081`. También se admiten URLs HTTPS. La app añade `/movil` automáticamente.
3. Comprueba que cargan **Mis curvas**, **Control del horno** y **Mis cocciones**. Los iconos verdes de información abren la ayuda de cada sección. [Guía práctica del panel](MANUAL_CJD9000P.md) Si el móvil está en otra red, conecta primero el acceso privado entre el móvil y el Linux. Si accedes desde el navegador del móvil, recomendamos añadir `/movil` a la dirección, por ejemplo `http://192.168.1.50:8080/movil`.

## Avisos y archivos

Activa los avisos que quieras en **Ajustes** y permite las notificaciones en Android. La vigilancia consulta el panel en segundo plano. El recordatorio silencioso es el estado del servicio. Los avisos de cambios se limitan a una cocción activa. Si el último estado confirmado era en marcha y se pierde el acceso al panel, el aviso de corte tarda al menos dos minutos y se retira al reconectar. La confirmación de fin de cocción requiere el servidor Python **0.7.17 o posterior**.

El teléfono tiene que seguir teniendo acceso al panel para recibir sus cambios. Las notificaciones pueden retrasarse o perderse. Comprueba el estado del horno directamente en su programador. Los botones de importación y exportación de CSV abren el selector de archivos de Android.

## Ayuda y actualizaciones

**⋮ → Ayuda** resume los requisitos y la conexión. En **⋮ → Acerca de** puedes consultar la versión. En **⋮ → Buscar actualización de Android** puedes buscar una nueva versión de la app. Si hay una nueva, la app descarga el APK de GitHub, verifica su integridad y firma y abre la confirmación de instalación de Android. Para autorizar la primera actualización desde la app puede ser necesario concederle permiso de instalación. La actualización con la misma firma conserva la configuración. Si Play Protect bloquea la instalación, detente y comprueba que descargaste el APK desde el enlace del proyecto.

**Buscar actualización de Android** instala una versión de la app. **Actualizar panel web** consulta la versión que ofrece el servidor y usa las mismas condiciones que el navegador. Si todavía no ha cargado el panel, la app reintenta la conexión automáticamente y puedes pulsar **Reintentar**.

Si pierdes la conexión con el panel abierto, el icono de red se pone rojo. Verás los últimos datos recibidos y podrás seguir escribiendo en el formulario. Espera a recuperar la conexión para guardar o enviar órdenes. La app recupera las lecturas sin recargar la página. El borrador solo se conserva mientras permanezca abierta esa vista. Las alertas de temperatura abren **Control del horno** y las de final abren la cocción si el servidor dispone de su detalle.


## Perfiles y solución de problemas

Pulsa el nombre del horno para elegir o añadir un perfil. Cada perfil guarda su dirección, contraseña, alias y avisos. Si usas un catálogo compartido en la web, configura los perfiles de avisos desde la app.

| Mensaje o síntoma | Comprobación |
|---|---|
| No se encontró un panel en esa IP | Verifica que el móvil llega al Linux y que el panel usa 8080 o 8090. Si usa otro puerto, escríbelo junto a la IP. |
| La app carga el panel pero Modbus aparece desconectado | Comprueba el programador y el adaptador USB en el servidor. |
| El móvil abre la web pero no llegan avisos | Revisa el permiso de notificaciones, el perfil elegido y si el evento correspondía a una cocción activa. |
| Android dice que no hay actualización del panel web | Comprueba en el navegador la versión del servidor y su estado. El servidor necesita poder consultar GitHub. |

[Direcciones y Tailscale](ACCESO_RED.md) · [Diagnóstico del panel](DIAGNOSTICO.md)

## Volver desde una comparativa

En Android 0.4.25 con el panel 0.7.111, **Atrás** cierra primero las opciones abiertas o la gráfica ampliada. Desde la comparativa vuelve a **Mis cocciones** con los filtros y la selección que tenías.
