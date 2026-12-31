# Copias de seguridad y recuperación

| Archivo | Qué conserva | Para qué sirve |
|---|---|---|
| Copia SQLite del panel | Biblioteca, cocciones, lecturas, configuraciones registradas por cocción, fotos, eventos, memorias del simulador y registros de memorias. | Restaurar los datos completos de un panel. |
| CSV de curva | Una curva y sus puntos. | Pasar una curva a otra biblioteca. |
| CSV de cocción | Las lecturas de una cocción, su programa, la configuración registrada y el resumen de tiempos cuando estén disponibles. | Compartir o recuperar una sola cocción. |
| Configuración privada | Ajustes del servicio, conexión USB y MQTT, contraseña web y catálogo. | Reconstruir el entorno donde se ejecutaba el panel. |

La importación desde el panel omite los inicios programados. La recuperación de horarios se aplica al reiniciar con la propia base de datos y exige confirmación.

## Guardar una copia

1. En el pie del panel, abre **Copia de seguridad → Exportar copia** y guárdala fuera del equipo Linux.
2. Guarda por separado, con acceso restringido, los archivos que uses: `.panel.json`, `.modbus.json`, `.mqtt.json`, `.web-auth.json`, `data/.action-auth.json` y, si usas catálogo compartido, `data/oven-directory.json` y `data/oven-directory-member.json`. Algunos contienen credenciales. Evita subirlos a GitHub.
3. En instalaciones dedicadas exporta una copia SQLite de **cada panel**. Cada base corresponde a un único panel. Los perfiles de Android se configuran en el móvil.

## Espacio disponible y copias automáticas

Abre **Ajustes → Copias de seguridad** o usa el enlace del pie, que abre el mismo desplegable dentro de Ajustes. El espacio libre corresponde al disco que aloja los datos. Si dos paneles comparten disco, cada uno muestra el espacio libre común y sus propios archivos. Las fotos ya están incluidas en la base de datos. El tamaño de la base incluye también el registro de escrituras de SQLite. El aviso naranja aparece si queda menos del 10 % o si otra copia dejaría menos de 128 MiB libres.

1. Despliega **Copias automáticas**. Selecciona **Cada día** o **Cada semana**. La frecuencia se cuenta desde la última copia periódica del servidor.
2. Elige cuántas copias periódicas conservar y, por separado, cuántas guardar de las realizadas antes de actualizar desde el panel. Puedes conservar todas o las últimas 3, 7, 14 o 30 de cada grupo.
3. Pulsa **Guardar ajustes**. Si eliges un límite, revisa y confirma el aviso. Guardar este ajuste nunca borra archivos en ese momento.

Por defecto se conservan todas las copias y la frecuencia está desactivada. El servicio comprueba cada minuto si toca hacer una copia. Si todavía no hay ninguna, hace la primera en cuanto el panel queda libre. Espera si hay una cocción en curso, pausada, programada, un fin pendiente de aceptar o una actualización en curso. Puede copiar la base aunque el CJD esté apagado. El panel registra el resultado en **Actividad reciente**. Si no queda espacio para la copia y el margen de 128 MiB, conserva las anteriores y reintenta en una hora.

Cada límite se aplica al verificar la siguiente copia de su grupo. Para las copias de actualización, además debe arrancar correctamente la nueva versión. El límite empieza a funcionar cuando se actualiza **desde** una versión que ya incluye esta función. Las copias anteriores a una restauración, instalación o migración se muestran como **Copias de seguridad del panel** y quedan fuera de la limpieza.

Puedes descargar la última copia periódica desde este mismo diálogo. En la carpeta de datos del panel, las periódicas se llaman `cjd.auto-…sqlite3` y las de actualización `cjd.pre-update-…bak`, con fecha UTC. Los ajustes se guardan por separado en `backup-policy.json`. Mantén también una copia en otro equipo para poder recuperarte si falla el disco.

## Eliminar copias guardadas

En el mismo diálogo, despliega **Gestionar copias de seguridad**. La lista muestra el tipo, la fecha, el tamaño y el nombre de cada copia que creó este panel. Marca las copias que quieras quitar o usa **Seleccionar todas**. Pulsa **Eliminar selección** y confirma. Si la lista cambió mientras elegías, vuelve a revisarla antes de confirmar. La base en uso y los demás archivos quedan fuera de esta lista.

## Restaurar o trasladar a otro equipo

1. Instala el panel de destino y comprueba que es el correcto en el selector. Conserva una copia de sus datos actuales.
2. Con el panel comunicado, parado y sin una cocción programada, abre **Copia de seguridad → Importar copia**. Selecciona la copia SQLite y confirma. Se sustituye la base y se guarda una copia de la anterior en el servidor.
3. Comprueba **Mis curvas** y **Mis cocciones**. Revisa por separado la conexión USB, el acceso web, MQTT y los enlaces del catálogo. Adapta las IP, los puertos y las rutas USB al equipo de destino.
4. Si necesitas recuperar solo una curva o una cocción, usa su opción **Importar**. Esto añade ese elemento a la biblioteca o al historial.

La importación SQLite restaura registros del panel. Las memorias del programador físico se leen del CJD. Para actualizar una memoria física, elige la curva y usa el flujo de carga con su confirmación. [Uso del panel](USO_PYTHON.md)
