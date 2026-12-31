"""Herramienta de ejemplo: el año de construcción de un edificio. Cópiala para hacer otra (ver ../AGENTS.md).

Solo usa la biblioteca estándar. Para la tuya cambia `consultar`; lo demás es el contrato con la plataforma.
"""

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

EDIFICIOS = json.loads((Path(__file__).parent / "datos.json").read_text(encoding="utf-8"))
MAX_BYTES = 10_000


def consultar(datos: dict[str, Any]) -> dict[str, Any] | None:
    """Lo que consta, con los nombres de `devuelve`, o None si no consta. Aquí llamarías a tu sistema."""
    direccion = datos["direccion"].lower()
    for edificio in EDIFICIOS:
        if any(texto in direccion for texto in edificio["contiene"]):
            return {"year": edificio["year"]}
    return None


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
        if self.path != "/consulta":
            return self.responder(404, {"error": "no existe"})
        try:
            datos = json.loads(cuerpo)
            if not isinstance(datos, dict) or not isinstance(datos.get("direccion"), str):
                raise ValueError
        except ValueError:
            return self.responder(422, {"error": "falta «direccion», un texto"})
        encontrado = consultar(datos)
        self.responder(200, {"found": encontrado is not None, **(encontrado or {})})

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
        """Sin registro: lo que se pregunta puede ser un dato personal."""


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8010"))), Servicio).serve_forever()  # noqa: S104
