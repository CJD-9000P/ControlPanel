# Acceso por red local y Tailscale

Cada panel tiene su propia dirección. En una instalación de un horno físico y un simulador, los puertos habituales son **8080** y **8090** respectivamente. Consulta el puerto en el instalador o en **Ajustes → Gestión de hornos**.

| Desde dónde entras | Ejemplo para el horno físico | Condición |
|---|---|---|
| Navegador del equipo Linux | `http://localhost:8080/` | El servicio escucha en la dirección local. |
| Otro equipo en la misma red | `http://192.168.1.50:8080/` | El panel escucha en la LAN y el cortafuegos permite el tráfico. |
| Un equipo con Tailscale | `http://100.64.10.50:8080/` | El equipo puede alcanzar el servidor y el puerto dentro de la red privada de Tailscale. |

Las IP de ejemplo se sustituyen por las de tu equipo. `localhost` se refiere siempre al dispositivo desde el que abres el navegador. Si solo tienes el simulador en otra instancia, utiliza su dirección y el puerto **8090**. Para el navegador de un móvil añade `/movil`. En la app Android puedes introducir solo la IP para buscar en 8080 y 8090, o indicar una dirección con puerto explícito. [Guía de Android](ANDROID.md)

## Comprobar la conexión por Tailscale

1. Comprueba `tailscale status` en el servidor y localiza su IP con `tailscale ip -4`.
2. Desde el dispositivo remoto conectado a Tailscale, abre `http://IP_TAILSCALE:PUERTO/healthz` y luego la raíz del panel.
3. Si el puerto no responde, comprueba la dirección en la que escucha el servicio y las reglas de acceso de tu red Tailscale. Si se usa Serve, revisa las rutas con `tailscale serve status`.

### Publicar un panel local con Tailscale Serve

Para un panel HTTP que escucha en `127.0.0.1:8080`, Tailscale Serve puede publicar el mismo puerto en su interfaz privada. Si además quieres conservar la identidad del cliente en **Actividad reciente**, configura `"tailscale_proxy_port": 8082` en `.panel.json` y reinicia el panel cuando esté libre. Usa la entrada PROXY local como destino:

```sh
sudo tailscale serve --bg --tcp=8080 --proxy-protocol=2 tcp://127.0.0.1:8082
tailscale serve status
```

En este ejemplo el **8080** es el puerto visible en Tailscale y el **8082** es el receptor PROXY interno de CJD. El navegador y Android usan el **8080**. Para un simulador de este mismo equipo, el equivalente puede ser **8090** hacia su entrada PROXY local, por ejemplo **8093**. Separa la escucha local de la interfaz de Tailscale cuando ambas usan el mismo puerto. En el ejemplo, la escucha HTTP local es `127.0.0.1:8080`. [Documentación de Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)

Si ambos paneles responden en `localhost:8080` y `localhost:8090`, la variable `CJD_LOCAL_OVEN_SWITCH=1` en ambos servicios permite cambiar entre ellos desde el navegador del equipo sin salir de `localhost`. Sus dos URL en el catálogo deben compartir servidor y usar los puertos 8080 y 8090. Desde fuera del equipo se siguen usando los enlaces del catálogo. [Arranque y gestión de los servicios](SERVICIO.md)

## Ejemplo de cuatro paneles en dos servidores

| Panel | URL privada de ejemplo | Modo |
|---|---|---|
| Horno Taller | `http://100.64.10.50:8080/` | Físico |
| Simulador Taller | `http://100.64.10.50:8090/` | Simulador |
| Horno Escuela | `http://100.64.10.51:8080/` | Físico |
| Simulador Escuela | `http://100.64.10.51:8090/` | Simulador |

1. Instala cada servicio en su propia carpeta. Verifica las cuatro URL desde otro equipo de la misma red privada.
2. Elige un coordinador accesible de forma habitual. En este ejemplo sería **Horno Taller**.
3. En el directorio de datos de cada panel, configura `oven-directory-member.json` con los campos que se muestran abajo. Usa identificadores distintos de 32 dígitos hexadecimales y comparte la misma clave aleatoria de 64 dígitos hexadecimales en los cuatro archivos. Guarda estos archivos con permisos `0600`.
4. Guarda el mismo `oven-directory.json` en los cuatro paneles. Después de reiniciar los servicios, entra en **Ajustes → Gestión de hornos**. Verás los dos servidores, sus nombres y sus cuatro direcciones.

```json
{
  "id": "00000000000000000000000000000001",
  "local_url": "http://100.64.10.50:8080/",
  "token": "SUSTITUIR_POR_LA_MISMA_CLAVE_ALEATORIA_EN_LOS_CUATRO",
  "coordinator": ""
}
```

El ejemplo de miembro corresponde al coordinador. En los otros tres paneles cambia `id` y `local_url` por los de su fila, y usa `http://100.64.10.50:8080/` como `coordinator`.

```json
[
  {"id":"00000000000000000000000000000001","name":"Horno Taller","url":"http://100.64.10.50:8080/"},
  {"id":"00000000000000000000000000000002","name":"Simulador Taller","url":"http://100.64.10.50:8090/"},
  {"id":"00000000000000000000000000000003","name":"Horno Escuela","url":"http://100.64.10.51:8080/"},
  {"id":"00000000000000000000000000000004","name":"Simulador Escuela","url":"http://100.64.10.51:8090/"}
]
```

Si el coordinador queda fuera de línea, los paneles conservan la última lista y las ediciones esperan a que se recupere. El catálogo comparte nombres y enlaces. Cada panel conserva su propio historial y Android guarda sus perfiles y contraseñas en el teléfono. [Uso con varios hornos](USO_PYTHON.md)
