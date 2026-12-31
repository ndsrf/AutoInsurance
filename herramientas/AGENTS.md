# Crear una herramienta: instrucciones para un agente

Una herramienta es un servicio HTTP del cliente más un `herramienta.yaml`. **No cambies nada fuera de `herramientas/<id>/`** salvo que te lo pidan: no hace falta tocar `backend/`.
Si te falta saber qué dato se envía, qué se contesta o cómo se accede al sistema del cliente, pregúntalo. No inventes una API.

## Pasos

1. `cp -r herramientas/catastro herramientas/<id>`. El id lleva minúsculas, números y `_`, de 3 a 40 caracteres, y no se repite.
2. Escribe `herramienta.yaml` (abajo).
3. Cambia `consultar` en `servicio.py`, la comprobación de los datos que recibe en `do_POST`, y borra `datos.json` si no lo usas. Puedes usar otro lenguaje si cumple el contrato.
4. Arranca el servicio con una clave de prueba y compruébalo, desde la raíz del repositorio:

   ```bash
   cd herramientas/<id> && CLAVE=prueba PORT=8011 python servicio.py     # en otra terminal
   printf 'TOOL_KEY_<ID>=prueba\n' >> herramientas.env                    # no se sube a Git; no borres lo que haya
   ./seguros herramientas comprobar herramientas/<id> --url http://localhost:8011/consulta
   ```

5. Corrige lo que diga y repite. Está hecho cuando sale con 0. Con 1, el JSON dice qué falla en cada ejemplo.
6. Si te piden usarla en un ramo, `./seguros herramientas anadir herramientas/<id> --ramo <ramo> --con <campo>` crea un borrador. Para que sirva de algo, el ramo necesita un criterio o un paso de la prima que
   use sus datos, con su caso de prueba: se escriben en **Reglas** o en los ficheros (`./seguros reglas exportar`, editar e `importar`).
7. No apruebes el borrador. Lo hacen Gobierno IA y el sénior del ramo.

## El contrato

La plataforma hace `POST` a `url`, con JSON y sin seguir redirecciones:

```http
POST /consulta
Authorization: Bearer <clave>
Content-Type: application/json

{"nif": "B12345674"}
```

| Situación | Respuesta |
| --- | --- |
| Consta | `200` y `{"found": true, "puntuacion": 72, "impagos": false}` |
| No consta | `200` y `{"found": false}` |
| Clave ausente o incorrecta | `401` |
| Fallo tuyo o del sistema que hay detrás | `503`. No contestes `found: false`: «no consta» y «no lo sé» no son lo mismo |

- Un dato que falta en una respuesta con `found: true` se trata como que no consta. No pongas un valor supuesto.
- Los tipos se comprueban: `"72"` no es un número. Lo que no esté en `devuelve` se ignora.
- Hasta 64 KB y dentro de `segundos`. Un fallo pasajero (tiempo agotado, `5xx`, `408` o `429`) se reintenta, así que la consulta no puede tener efectos: es solo de lectura.
- Escucha en `0.0.0.0`, no en `127.0.0.1`: la plataforma llama desde un contenedor.

## `herramienta.yaml`

```yaml
id: solvencia
nombre: Solvencia                       # como se ve en la pantalla
descripcion: Puntuación de riesgo de una empresa en el sistema interno
url: https://solvencia.miempresa.example/consulta
clave: sí                               # la contraseña va en TOOL_KEY_SOLVENCIA, nunca aquí
segundos: 5                             # de 0,5 a 10
recibe: {nif: texto}
devuelve:
  - {id: puntuacion_solvencia, campo: puntuacion, etiqueta: Puntuación de solvencia, tipo: numero}
  - {id: impagos, etiqueta: Impagos conocidos, tipo: si_no}
si_no_consta: revisar                   # o seguir
ejemplos:
  - envia: {nif: B12345674}
    responde: {puntuacion: 72, impagos: no}
  - envia: {nif: B00000000}
```

- `recibe`: hasta 5 datos. Tipos: `texto`, `numero`, `entero`, `dinero`, `si_no` y `opcion`. Cada uno se rellena con un campo de ese mismo tipo del ramo, y el NIF del tomador es un `texto`. Pide solo lo imprescindible.
- `devuelve`: hasta 20 datos. Tipos: `numero`, `dinero`, `proporcion` (0,15 es un 15 %), `si_no` y `opcion`, que lleva `valores: [bajo, medio, alto]`. No hay textos libres.
  - `id` es el nombre que usan los criterios, y no puede coincidir con otro dato del ramo.
  - `campo` es como lo llama tu servicio, si es distinto. En `responde` se usa ese nombre.
  - `found`, `failed`, `skipped`, `label` y `labels` están reservados.
- `si_no_consta`: `revisar` manda el expediente a una persona cuando contestas `found: false`; `seguir`, no. Ante la duda, `revisar`. Un fallo siempre lo ve una persona.
- `ejemplos`: al menos uno con respuesta y otro sin `responde`, que no le conste. Datos ficticios siempre: el fichero se ve en el portal. El servicio real tiene que contestarlos igual, así que reserva en él esas claves de prueba.
- `url`: `https://`, o `http://` si es un servicio de la misma red de Docker, sin puntos en el nombre. Sin usuario, contraseña ni parámetros.

## Arrancarla con la demo

En `docker-compose.override.yml`, en la raíz, que tampoco se sube a Git:

```yaml
services:
  solvencia:
    build: ./herramientas/solvencia
    environment: {CLAVE: prueba, PORT: "8010"}
    restart: unless-stopped
```

En `herramienta.yaml`, `url: http://solvencia:8010/consulta`. En `herramientas.env`, `TOOL_HOSTS=catastro:8010,solvencia:8010` y `TOOL_KEY_SOLVENCIA=prueba`. Después, `make up`.

## Seguridad

- Compara la clave con una función de tiempo constante y rechaza todo si no hay clave configurada. La plantilla ya lo hace.
- No registres los datos que recibes ni los guardes: suelen ser personales.
- La credencial del sistema que hay detrás va en una variable de entorno del servicio. Nunca en el código, en `herramienta.yaml` ni en un commit.
- Lo que recibes lo ha escrito un tercero. No lo metas sin escapar en una consulta SQL, una ruta, una URL o una orden.
