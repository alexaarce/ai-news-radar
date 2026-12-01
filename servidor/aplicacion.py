"""Minimal local server: one page and a small JSON API. Listens only on 127.0.0.1.

- No login. Every POST, PUT, PATCH and DELETE needs the CSRF token the page carries.
- Requests with a Host other than 127.0.0.1/localhost are refused (DNS rebinding).
- If the base has no headlines yet, it serves the sample files in data/ejemplo/.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import socket
import sqlite3
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Mapping

from analisis.__main__ import ultimo_resumen
from base.migraciones import ahora_iso, crear_base, conectar
from recolector.salida import _fila_radar

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_WEB = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PUERTO_POR_DEFECTO = 8765
RUTA_DB = RAIZ / "data" / "ai_news_radar.db"
CARPETA_EJEMPLO = RAIZ / "data" / "ejemplo"
ESTATICOS = {
    "/estilos.css": ("estilos.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
OCULTAR = re.compile(r"^/api/items/([0-9a-f-]{36})/ocultar$")
CABECERAS_SEGURIDAD = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self';"
    " connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


def leer_version(raiz: Path = RAIZ) -> str:
    return (raiz / "VERSION").read_text(encoding="utf-8").strip()


def puerto_configurado(entorno: Mapping[str, str] | None = None) -> int:
    entorno = os.environ if entorno is None else entorno
    valor = (entorno.get("AI_NEWS_RADAR_PUERTO") or "").strip()
    if valor.isdigit() and 1 <= int(valor) <= 65535:
        return int(valor)
    return PUERTO_POR_DEFECTO


class Datos:
    """Reads what the page shows, from the base or, while it is empty, from the sample files."""

    def __init__(self, ruta_db: Path, carpeta_ejemplo: Path):
        self.ruta_db = Path(ruta_db)
        self.carpeta_ejemplo = Path(carpeta_ejemplo)
        crear_base(self.ruta_db).close()

    def _conn(self) -> sqlite3.Connection:
        return conectar(self.ruta_db)

    def _ejemplo(self, nombre: str) -> dict:
        ruta = self.carpeta_ejemplo / nombre
        return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}

    def vacia(self) -> bool:
        conn = self._conn()
        try:
            return conn.execute("SELECT count(*) FROM items WHERE borrado_en IS NULL").fetchone()[0] == 0
        finally:
            conn.close()

    def radar(self) -> dict:
        if self.vacia():
            ej = self._ejemplo("radar_ejemplo.json")
            return {"origen": "ejemplo", "fecha": ej.get("fecha"), "radar": ej.get("radar", [])}
        conn = self._conn()
        try:
            fecha = conn.execute("SELECT max(radar_fecha) FROM items WHERE borrado_en IS NULL").fetchone()[0]
            filas = conn.execute(
                "SELECT i.*, f.nombre AS fuente_nombre FROM items i JOIN fuentes f ON f.id = i.fuente_id"
                " WHERE i.borrado_en IS NULL AND i.radar_fecha = ? ORDER BY i.puntos DESC, i.publicado_en DESC",
                (fecha,),
            ).fetchall()
            return {"origen": "base", "fecha": fecha, "radar": [_fila_radar(f) for f in filas]}
        finally:
            conn.close()

    def tendencias(self) -> dict:
        if self.vacia():
            ej = self._ejemplo("radar_ejemplo.json").get("tendencias", {})
            return {"origen": "ejemplo", **ej}
        conn = self._conn()
        try:
            fila = conn.execute(
                "SELECT semana_inicio, semana_fin FROM tendencias WHERE borrado_en IS NULL"
                " ORDER BY semana_fin DESC LIMIT 1"
            ).fetchone()
            if not fila:
                return {"origen": "base", "semana_inicio": None, "semana_fin": None, "terminos": []}
            terminos = [
                dict(t)
                for t in conn.execute(
                    "SELECT termino, origen, menciones, fuentes_distintas, ejemplo_item_id FROM tendencias"
                    " WHERE borrado_en IS NULL AND semana_fin = ? ORDER BY fuentes_distintas DESC, menciones DESC",
                    (fila["semana_fin"],),
                )
            ]
            return {"origen": "base", "semana_inicio": fila["semana_inicio"], "semana_fin": fila["semana_fin"],
                    "terminos": terminos}
        finally:
            conn.close()

    def resumen(self) -> dict:
        if self.vacia():
            return {"origen": "ejemplo", **self._ejemplo("resumen_ejemplo.json")}
        conn = self._conn()
        try:
            resumen = ultimo_resumen(conn)
        finally:
            conn.close()
        return {"origen": "base", **(resumen or {"tarjetas": []})}

    def ocultar(self, item_id: str) -> HTTPStatus:
        if self.vacia():
            return HTTPStatus.CONFLICT
        ahora = ahora_iso()
        conn = self._conn()
        try:
            cursor = conn.execute(
                "UPDATE items SET borrado_en=?, actualizado_en=?, actualizado_por='servidor'"
                " WHERE id=? AND borrado_en IS NULL",
                (ahora, ahora, item_id),
            )
            conn.commit()
            return HTTPStatus.OK if cursor.rowcount else HTTPStatus.NOT_FOUND
        finally:
            conn.close()


class Manejador(BaseHTTPRequestHandler):
    server_version = "ai-news-radar"
    sys_version = ""

    # --- helpers ---

    @property
    def app(self) -> "Servidor":
        return self.server  # type: ignore[return-value]

    def log_message(self, formato, *args):  # quiet by default
        if self.app.registrar:
            super().log_message(formato, *args)

    def _enviar(self, estado: HTTPStatus, cuerpo: bytes, tipo: str, cache: bool = False) -> None:
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-cache" if cache else "no-store")
        for clave, valor in CABECERAS_SEGURIDAD.items():
            self.send_header(clave, valor)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _json(self, estado: HTTPStatus, datos) -> None:
        self._enviar(estado, json.dumps(datos, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, estado: HTTPStatus, mensaje: str) -> None:
        self._json(estado, {"error": mensaje})

    def _host_valido(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        puerto = self.app.server_address[1]
        return host in {f"127.0.0.1:{puerto}", f"localhost:{puerto}"}

    def _origen_valido(self) -> bool:
        origen = self.headers.get("Origin")
        if origen is None:
            return True
        puerto = self.app.server_address[1]
        return origen in {f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}"}

    def _csrf_valido(self) -> bool:
        token = self.headers.get("X-CSRF-Token") or ""
        return hmac.compare_digest(token.encode(), self.app.csrf.encode()) and self._origen_valido()

    def _ruta(self) -> str:
        return self.path.split("?", 1)[0].split("#", 1)[0]

    # --- methods ---

    def do_GET(self):
        if not self._host_valido():
            return self._error(HTTPStatus.MISDIRECTED_REQUEST, "host not allowed")
        ruta = self._ruta()
        if ruta in ("/", "/index.html"):
            html = (CARPETA_WEB / "index.html").read_text(encoding="utf-8").replace("{{CSRF}}", self.app.csrf)
            return self._enviar(HTTPStatus.OK, html.encode("utf-8"), "text/html; charset=utf-8")
        if ruta in ESTATICOS:
            nombre, tipo = ESTATICOS[ruta]
            return self._enviar(HTTPStatus.OK, (CARPETA_WEB / nombre).read_bytes(), tipo, cache=True)
        rutas_api = {
            "/api/version": lambda: {"version": self.app.version},
            "/api/radar": self.app.datos.radar,
            "/api/tendencias": self.app.datos.tendencias,
            "/api/resumen": self.app.datos.resumen,
        }
        if ruta in rutas_api:
            return self._json(HTTPStatus.OK, rutas_api[ruta]())
        return self._error(HTTPStatus.NOT_FOUND, "not found")

    do_HEAD = do_GET

    def _inseguro(self):
        if not self._host_valido():
            return self._error(HTTPStatus.MISDIRECTED_REQUEST, "host not allowed")
        if not self._csrf_valido():
            return self._error(HTTPStatus.FORBIDDEN, "missing or invalid CSRF token")
        largo = int(self.headers.get("Content-Length") or 0)
        if largo > 10_000:
            return self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body too large")
        if largo:
            self.rfile.read(largo)
        ruta = self._ruta()
        coincide = OCULTAR.match(ruta)
        if self.command == "POST" and coincide:
            estado = self.app.datos.ocultar(coincide.group(1))
            mensajes = {HTTPStatus.CONFLICT: "sample data is read only", HTTPStatus.NOT_FOUND: "item not found"}
            if estado == HTTPStatus.OK:
                return self._json(estado, {"ok": True})
            return self._error(estado, mensajes[estado])
        return self._error(HTTPStatus.NOT_FOUND, "not found")

    do_POST = do_PUT = do_PATCH = do_DELETE = _inseguro


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets two programs share one port; there, ask for the port exclusively
    # so a busy port fails loudly instead of silently stealing requests from another app.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, puerto: int, datos: Datos, version: str, registrar: bool = False):
        super().__init__((HOST, puerto), Manejador)
        self.datos = datos
        self.version = version
        self.csrf = secrets.token_urlsafe(32)
        self.registrar = registrar


def crear_servidor(
    puerto: int | None = None,
    *,
    host: str = HOST,
    ruta_db: Path = RUTA_DB,
    carpeta_ejemplo: Path = CARPETA_EJEMPLO,
    registrar: bool = False,
) -> Servidor:
    if host != HOST:
        raise ValueError("el servidor solo escucha en 127.0.0.1")
    puerto = puerto_configurado() if puerto is None else puerto
    return Servidor(puerto, Datos(ruta_db, carpeta_ejemplo), leer_version(), registrar)
