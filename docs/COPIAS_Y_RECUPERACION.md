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

## Restaurar o trasladar a otro equipo

1. Instala el panel de destino y comprueba que es el correcto en el selector. Conserva una copia de sus datos actuales.
2. Con el panel comunicado, parado y sin una cocción programada, abre **Copia de seguridad → Importar copia**. Selecciona la copia SQLite y confirma. Se sustituye la base y se guarda una copia de la anterior en el servidor.
3. Comprueba **Mis curvas** y **Mis cocciones**. Revisa por separado la conexión USB, el acceso web, MQTT y los enlaces del catálogo. Adapta las IP, los puertos y las rutas USB al equipo de destino.
4. Si necesitas recuperar solo una curva o una cocción, usa su opción **Importar**. Esto añade ese elemento a la biblioteca o al historial.

La importación SQLite restaura registros del panel. Las memorias del programador físico se leen del CJD. Para actualizar una memoria física, elige la curva y usa el flujo de carga con su confirmación. Las cocciones programadas se conservan en memoria mientras el servicio está en marcha. [Uso del panel](USO_PYTHON.md)
