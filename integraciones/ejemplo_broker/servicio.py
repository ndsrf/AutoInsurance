"""Integración de ejemplo: habla CDR con la plataforma y su propio formato con una correduría ficticia.

Solo usa la biblioteca estándar. Para la tuya cambia `a_cdr` y `recibir`; lo demás es el contrato (ver ../AGENTS.md).
"""

import hmac
import json
import os
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MAX_BYTES = 300_000
RAMOS = {"HOGAR-EMPRESA": "property"}


class NoSePuede(ValueError):
    """Lo recibido no se puede traducir. El texto no repite los datos."""


class SinServicio(RuntimeError):
    """El sistema que hay detrás no responde: la plataforma lo volverá a intentar."""


def fecha(texto: str) -> str:
    return datetime.strptime(texto, "%d/%m/%Y").date().isoformat()


def a_cdr(datos: dict[str, Any]) -> dict[str, Any]:
    """Entrada: lo que manda la correduría -> una `Submission` del CDR."""
    if (ramo := RAMOS.get(datos.get("producto", ""))) is None:
        raise NoSePuede("producto desconocido")
    try:
        cliente, local = datos["cliente"], datos["local"]
        return {
            "submission_id": datos["ref"],
            "received_at": datetime.now(UTC).isoformat(),
            # El bróker de verdad lo pone la plataforma: aquí solo cuenta su referencia.
            "broker": {"id": "ATLAS", "reference": datos["ref"]},
            "line": {"id": ramo},
            "holder": {
                "name": cliente["nombre"],
                "identification": {"type": "CIF", "number": cliente["cif"]},
            },
            "sum_insured": datos["capital"],
            "effective_from": fecha(datos["desde"]),
            "data": {
                "direccion": local["calle"],
                "actividad": local["uso"],
                "anio_construccion": local["construido"],
                "cubierta": local["techo"],
                "proteccion": local["incendios"],
            },
        }
    except (KeyError, TypeError, ValueError) as e:
        raise NoSePuede("falta un dato o tiene otro formato") from e


def recibir(evento: dict[str, Any], clave: str, prueba: bool) -> dict[str, Any]:
    """Salida: un CloudEvent con CDR -> el sistema de la correduría, que aquí no existe.

    `clave` es siempre la misma para el mismo hecho: si ya lo tienes, contesta ACCEPTED sin repetirlo. Con `prueba` no
    guardes nada. Si tu sistema no responde, lanza SinServicio.
    """
    if not evento.get("data"):
        return {"status": "REJECTED", "errors": ["el evento no trae datos"]}
    return {"status": "ACCEPTED", "reference": clave[-40:]}


class Servicio(BaseHTTPRequestHandler):
    timeout = 10

    def do_POST(self) -> None:
        largo = self.headers.get("Content-Length", "")
        if not largo.isdigit() or int(largo) > MAX_BYTES:
            return self.responder(413, {"error": "tamaño no admitido"})
        # Se lee antes de contestar nada: cerrar con datos pendientes corta la respuesta.
        cuerpo = self.rfile.read(int(largo))
        clave = os.environ.get("CLAVE", "")
        enviada = self.headers.get("Authorization", "").encode()
        # Sin clave configurada no entra nadie: es mejor que dejar pasar a todos.
        if not clave or not hmac.compare_digest(enviada, f"Bearer {clave}".encode()):
            return self.responder(401, {"error": "clave no válida"})
        if self.path != "/traducir":
            return self.responder(404, {"error": "no existe"})
        try:
            if self.headers.get("X-Dry-Run") == "true" and self.headers.get("X-Simulate-Failure") == "true":
                raise SinServicio  # la plataforma comprueba que un fallo se avisa bien
            datos = json.loads(cuerpo)
            if not isinstance(datos, dict):
                raise NoSePuede("se espera un objeto JSON")
            if self.headers.get("X-Integration-Direction") == "salida":
                prueba = self.headers.get("X-Dry-Run") == "true"
                return self.responder(
                    200,
                    recibir(datos, self.headers.get("X-Idempotency-Key", ""), prueba),
                )
            return self.responder(200, a_cdr(datos))
        except NoSePuede as e:
            return self.responder(422, {"errors": [str(e)]})
        except ValueError:
            return self.responder(422, {"errors": ["no es JSON válido"]})
        except SinServicio:
            return self.responder(503, {"error": "ahora no: vuelve a intentarlo"})

    def do_GET(self) -> None:
        self.responder(200 if self.path == "/health" else 404, {})

    def responder(self, codigo: int, cuerpo: dict[str, Any]) -> None:
        datos = json.dumps(cuerpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self, *_: Any) -> None:
        """Sin registro: lo que pasa por aquí son datos de clientes."""


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8020"))), Servicio).serve_forever()  # noqa: S104
