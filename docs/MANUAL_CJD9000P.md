# Guía práctica del CJD‑9000P y CJD Control Panel

Esta guía explica cómo leer una curva y seguir una cocción. Los parámetros físicos del programador, el cableado y la configuración del adaptador se consultan en los manuales del equipo y en la [guía Modbus USB](MODBUS_USB.md).

## Qué significa cada dato

| Término | Qué ves en el panel |
|---|---|
| **PV** | Temperatura medida por el sensor del horno. Es una lectura del programador. |
| **SV** | Consigna actual. Es la temperatura que el programador intenta alcanzar en ese momento y puede cambiar durante una rampa. |
| **C01** | Temperatura inicial del programa. Al iniciar desde el panel, se adapta a la PV. Si todavía no hay lectura para la vista previa, se muestran 25 °C de referencia. |
| **CCH** | Contador de minutos del tramo leído del programador. A pantalla completa puedes comparar esa lectura con el tiempo observado por el servidor. |
| **Rampa** | Tramo donde cambian las temperaturas inicial y final. Puede ser de subida o bajada. |
| **Meseta** | Tramo que mantiene la temperatura. La inicial y la final son iguales y su duración es positiva. |
| **Tramo** | Una transición entre dos temperaturas. Hay hasta 19 transiciones entre los 20 puntos C01 a C20. Una fila final de 0 minutos queda fuera del programa. |

Los círculos verdes con una **i** abren ayuda en la sección donde aparecen. Vuelve a pulsarlos para cerrarla.

## 1. Preparar una curva

Abre **Mis curvas → Nueva curva**. Escribe su nombre y el tiempo y temperatura final de cada tramo. La temperatura final de un tramo se convierte en la inicial del siguiente. Pulsa **Intro** para avanzar al siguiente campo de la tabla y **Mayús + Intro** para volver al anterior. La gráfica responde a los cambios. **Guardar curva** añade la curva a la biblioteca del panel.

El CJD tiene cuatro memorias. Puedes revisar su contenido, copiar una curva del programador a la biblioteca o cargar una curva de la biblioteca en una memoria concreta. Si editas una curva vinculada, el panel permite guardar solo en la biblioteca o gestionar la actualización de la memoria por separado.

![Biblioteca y memorias en Mis curvas con un perfil ficticio](capturas/curvas.png)

## 2. Iniciar y seguir una cocción

En **Control del horno**, elige una curva, revisa su gráfica y pulsa **Iniciar**. Si ya está cargada en una memoria se reutiliza esa posición. En caso contrario, el panel avisa en la confirmación de que usará la memoria 4. Puedes iniciar ahora o programar una hora. **Gestionar programación** permite conservar, modificar o cancelar un inicio pendiente.

A la derecha del nombre de la curva verás la temperatura máxima y, debajo, la duración programada. Pulsa la flecha o la cabecera para plegar la gráfica sin perder de vista estos datos. Puedes abrir y cerrar **Tramos programados y observados**, **Lecturas en tiempo real** y **Actividad reciente** de forma independiente.

En escritorio, el selector se abre hacia arriba y destaca una sola opción en verde. Puedes recorrer la lista con el ratón o el teclado. En el móvil se abre el selector del dispositivo.

![Selector de curvas abierto en escritorio con dos opciones y una sola destacada en verde](capturas/selector-curva.png)

Durante la cocción observa PV, SV y el tramo actual. Pulsa la gráfica para ampliarla y comparar el tiempo observado con CCH. La gráfica del programa representa el avance de la consigna y el contador en mesetas. Para examinar el comportamiento del sensor, consulta **Lecturas en tiempo real** o el historial. Al reconocer el fin se muestra **Finalizado** y el avance se mantiene visible hasta pulsar **OK**.

![Control del horno con gráfico y tramos de una simulación finalizada](capturas/control.png)

## 3. Revisar lo que ocurrió

En **Mis cocciones**, pulsa **Ver detalle** o selecciona varias cocciones terminadas para **Comparar gráficas**. Al abrir a pantalla completa la gráfica de temperatura o la de desviación de una sola cocción, arrastra el punto naranja con el dedo o el ratón para consultar cada lectura. En la de desviación se muestra la diferencia PV − SV en grados. Un valor positivo indica que la temperatura real supera la consigna. Las marcas T indican el inicio observado de los tramos. La opción de repetir aparece para una cocción cerrada cuyo programa se conservó. Añade notas o una foto para recordar cómo salió cada lote.

Para ver cómo se guarda la información y cómo recuperarla, consulta [Copias y recuperación](COPIAS_Y_RECUPERACION.md).

![Detalle de una cocción simulada en el historial](capturas/cocciones.png)

Las capturas de **Control del horno** corresponden a la versión **0.7.109**. La de **Mis curvas** también corresponde a esta versión y la de **Mis cocciones** a la **0.7.98**. Todas se hicieron en un simulador dedicado con datos ficticios y tiempos acelerados. La captura del historial muestra las lecturas registradas con **Programa original** desmarcado para apreciar el recorrido de la simulación.

## Buscar un parámetro en el manual

El protocolo llama **AL4** al rango de la función de preparación **rdY**. Si observas una espera al comienzo de un tramo, revisa por separado la consigna, la temperatura real y si avanza CCH. La gráfica por sí sola no identifica qué ajuste causó la espera.

El protocolo lista **run** como un ajuste del programador. **C4H** es un registro de órdenes independiente para iniciar, parar, pausar o reanudar. Las instrucciones de escritura de C4H no describen cómo interpretar los dígitos de **run**. Consulta el manual de la revisión de tu equipo antes de cambiar parámetros del programador.

## Fuentes

- [Manual de comunicación RS485 del CJD‑9000P](../fuentes_referencia/Manual%20comunicacion%20RS485%20CJD_9000_P.pdf)
- [Protocolo RS485 completo](../fuentes_referencia/RS485%20communication%20protocol_completo.pdf)
- [Manual histórico para artesanos basado en Home Assistant](../ui_reference/CJD9000P_Manual_de_usuario_para_artesanos.pdf)

### Las cuatro posiciones de run

En **Configuración del programador** se presentan por separado. Comprueba que coinciden con el manual de tu revisión antes de aplicar cambios.

| Posición | Opciones |
| --- | --- |
| Millares | 0 desactiva ambas funciones, 1 inicia desde la medida, 2 activa la preparación, 3 usa ambas y 4 inicia desde la medida con preparación solo en el primer tramo. |
| Centenas | 0 bloquea el autoajuste desde el teclado, 1 permite repetirlo y 2 lo permite una vez. |
| Decenas | 0 impide el control manual y 1 lo permite. |
| Unidades | 0 queda parado al recibir corriente, 1 arranca el primer tramo y 2 continúa desde el corte. |

El ajuste de unidades puede causar un arranque sin pulsar Iniciar. Comprueba el comportamiento al restablecer la alimentación antes de dejar el horno en servicio. El panel limita AL4 a márgenes enteros no negativos, con dP igual a cero.

Referencias: [manual del CJD-9000P, parámetros 4 y 35](https://www.scribd.com/document/836817557/traduzir) y [protocolo RS485](../fuentes_referencia/Manual%20comunicacion%20RS485%20CJD_9000_P.pdf). Consulta también la [guía de perfiles y restauración](USO_PYTHON.md#perfiles-y-restauración).
