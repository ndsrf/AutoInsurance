# Crear una integración: instrucciones para un agente

Una integración es un servicio HTTP del cliente más un `integracion.yaml`. Traduce entre el formato de un bróker, de la compañía o de otro sistema y el CDR, el formato canónico de la plataforma.
**No cambies nada fuera de `integraciones/<id>/`** salvo que te lo pidan: no hace falta tocar `backend/`.
Si te falta saber qué campos trae el formato ajeno, qué significan o cómo se accede al sistema, pregúntalo. No inventes una API ni el valor de un dato.

Si solo hay que consultar un dato para decidir un expediente, es una [herramienta](../herramientas/AGENTS.md), no una integración.

## Pasos

1. `cp -r integraciones/ejemplo_broker integraciones/<id>`. El id lleva minúsculas, números y `_`, de 3 a 40 caracteres, y no se repite.
2. Escribe `integracion.yaml` (abajo).
3. En `servicio.py` cambia `a_cdr`, si es de entrada, y `recibir`, si es de salida. Borra la que no uses. Puedes usar otro lenguaje si cumple el contrato.
4. Arranca el servicio con una clave de prueba y compruébalo, desde la raíz del repositorio:

   ```bash
   cd integraciones/<id> && CLAVE=prueba PORT=8021 python servicio.py        # en otra terminal
   printf 'INTEGRATION_KEY_<ID>=prueba\n' >> integraciones.env               # no se sube a Git; no borres lo que haya
   ./seguros integraciones comprobar integraciones/<id> --url http://localhost:8021/traducir
   ```

5. Corrige lo que diga y repite. Está hecho cuando sale con 0. Con 1, el JSON dice qué falla en cada ejemplo.
6. `./seguros integraciones anadir integraciones/<id>` la deja en un borrador de las reglas.
7. No apruebes el borrador. Lo hace Gobierno IA, porque decide a dónde salen los datos.

## El contrato

La plataforma hace `POST` a `url`, con JSON y sin seguir redirecciones. La cabecera `X-Integration-Direction` dice qué pide.

### Entrada: del formato ajeno al CDR

```http
POST /traducir
Authorization: Bearer <clave>
Content-Type: application/json
X-Integration-Direction: entrada
X-Idempotency-Key: BRK-ATLAS:…

{"ref": "AT-0001", "producto": "HOGAR-EMPRESA", …}
```

Contesta `200` con una `Submission` del CDR. La plataforma la comprueba entera y abre el expediente:

```json
{"submission_id": "AT-0001", "received_at": "2027-03-01T09:00:00Z",
 "broker": {"id": "ATLAS", "reference": "AT-0001"}, "line": {"id": "property"},
 "holder": {"name": "Almacenes Ficticios SL", "identification": {"type": "CIF", "number": "B12345674"}},
 "sum_insured": 900000, "effective_from": "2027-03-01", "data": {"actividad": "Oficinas"}}
```

- `line.id` es un ramo de la compañía. En `data` van sus campos propios, con los nombres de `GET /ingest/schemas/<RAMO>`, como `PROPERTY`.
- Un campo que no existe en el esquema se rechaza, igual que un importe entre comillas o una fecha que no sea `AAAA-MM-DD`.
- **Un dato que no viene no se inventa.** Déjalo fuera: la plataforma se lo pide al bróker.
- De qué bróker es lo dice la sesión de quien envía, no tu respuesta. De `broker` solo se usa `reference`.

### Salida: un evento de la plataforma

El cuerpo es un [CloudEvent 1.0](https://cloudevents.io) con una entidad del CDR en `data`:

```http
Content-Type: application/cloudevents+json
X-Integration-Direction: salida
X-Idempotency-Key: policy.bound:POL-2027-8801

{"specversion": "1.0", "id": "policy.bound:POL-2027-8801", "type": "policy.bound", "data": {…}, …}
```

Contesta `200` con `{"status": "ACCEPTED", "reference": "tu número"}` o con `{"status": "REJECTED", "errors": ["por qué"]}`. En `errors` no repitas datos personales: se ven en el portal.

Un envío se puede repetir: si se cortó la respuesta, llega otra vez con la misma `X-Idempotency-Key`. **Guárdala y no lo apliques dos veces.**

### Respuestas

| Situación | Respuesta | Qué hace la plataforma |
| --- | --- | --- |
| Traducido o recibido | `200` | Lo comprueba y sigue |
| Lo recibido no se puede traducir | `422` y `{"errors": [...]}` | Lo rechaza y no insiste |
| Clave ausente o incorrecta | `401` | En salida, lo vuelve a intentar: puede arreglarlo quien administra |
| Fallo tuyo o del sistema que hay detrás | `503` | En salida, lo repite hasta 12 veces, cada vez más espaciadas |

- Hasta 256 KB y dentro de `segundos`.
- Con `X-Dry-Run: true` es una prueba con datos ficticios: contesta igual y no guardes nada.
- Con `X-Dry-Run: true` y `X-Simulate-Failure: true`, contesta `503`. Así se comprueba que tus fallos se avisan bien.
- Escucha en `0.0.0.0`, no en `127.0.0.1`: la plataforma llama desde un contenedor.

El esquema de cada entidad está en `GET /interop/cdr/schemas/<Entidad>` y en `/docs`. Entidades: `Submission`, `Quote`, `Policy`, `Endorsement`, `Renewal`, `Receipt`, `Claim` y `ClaimPayment`.

## `integracion.yaml`

```yaml
id: atlas
nombre: Atlas Correduría                # como se ve en la pantalla
descripcion: Solicitudes y pólizas de la aplicación de Atlas
direccion: ambas                        # entrada, salida o ambas
url: https://api.atlas.example/traducir
clave: sí                               # la contraseña va en INTEGRATION_KEY_ATLAS, nunca aquí
segundos: 10                            # de 0,5 a 30
eventos: [policy.bound, receipt.issued] # solo si es de salida
brokers: [BRK-ATLAS]                    # de quién son los datos; sin esta línea, de todos
ejemplos:
  - envia: {ref: X1, producto: LOCAL}   # entrada: lo que manda el bróker
    responde: {line: {id: property}}    # lo que tiene que coincidir de tu respuesta
  - envia: {ref: X2}                    # sin responde: tienes que contestar 422
  - evento: policy.bound                # salida: la plataforma envía uno inventado
    responde: {status: ACCEPTED}
```

- `eventos`: `submission.received`, `quote.offered`, `policy.bound`, `endorsement.issued`, `policy.renewed`, `receipt.issued`, `receipt.paid`, `receipt.mismatched`, `claim.opened` y `claim.paid`. Pide solo los que uses.
- `brokers`: si el servicio es de un bróker, ponlo siempre. Sin él recibiría los clientes de los demás.
- `ejemplos`: de entrada, al menos uno con `responde` y otro sin él; de salida, al menos uno con `evento`. Datos ficticios siempre: el fichero se ve en el portal.
- `url`: `https://`, o `http://` si es un servicio de la misma red de Docker, sin puntos en el nombre. Sin usuario, contraseña ni parámetros.

## Arrancarla con la demo

En `docker-compose.override.yml`, en la raíz, que tampoco se sube a Git:

```yaml
services:
  atlas:
    build: ./integraciones/atlas
    environment: {CLAVE: prueba, PORT: "8020"}
    restart: unless-stopped
```

En `integracion.yaml`, `url: http://atlas:8020/traducir`. En `integraciones.env`, `INTEGRATION_HOSTS=ejemplo-broker:8020,atlas:8020` e `INTEGRATION_KEY_ATLAS=prueba`. Después, `make up`.
Con las reglas aprobadas, `./seguros integraciones enviar atlas solicitud.json --broker BRK-ATLAS` manda una solicitud y `./seguros integraciones ver` enseña los últimos envíos.

## Seguridad

- Compara la clave con una función de tiempo constante y rechaza todo si no hay clave configurada. La plantilla ya lo hace.
- No registres lo que pasa por el servicio: son datos de clientes. Si los guardas, el borrado de un cliente en la plataforma no llega hasta ti.
- La credencial del sistema que hay detrás va en una variable de entorno del servicio. Nunca en el código, en `integracion.yaml` ni en un commit.
- Lo que recibes lo ha escrito un tercero. No lo metas sin escapar en una consulta SQL, una ruta, una URL o una orden.
