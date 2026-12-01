"""Local server tests. They only talk to 127.0.0.1 on a free port."""
from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from base.migraciones import leer_iso
from recolector import descarga
from recolector.__main__ import cargar_config, correr, obtener_desde_fixtures
from servidor.aplicacion import HOST, PUERTO_POR_DEFECTO, crear_servidor, leer_version, puerto_configurado

RAIZ = Path(__file__).resolve().parent.parent
FIXTURES = RAIZ / "tests" / "fixtures"


class ServidorDePrueba:
    def __init__(self, ruta_db: Path, carpeta_ejemplo: Path = RAIZ / "data" / "ejemplo"):
        self.servidor = crear_servidor(0, ruta_db=ruta_db, carpeta_ejemplo=carpeta_ejemplo)
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)
        self.hilo.start()
        self.base = f"http://{HOST}:{self.servidor.server_address[1]}"

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()
        self.hilo.join(timeout=5)

    def pedir(self, ruta, metodo="GET", cabeceras=None, cuerpo=None):
        peticion = urllib.request.Request(self.base + ruta, method=metodo, headers=cabeceras or {}, data=cuerpo)
        try:
            with urllib.request.urlopen(peticion, timeout=5) as r:
                return r.status, r.headers, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers, e.read().decode("utf-8")

    def json(self, ruta):
        estado, _, cuerpo = self.pedir(ruta)
        return estado, json.loads(cuerpo)

    def csrf(self):
        _, _, html = self.pedir("/")
        return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


class TestServidorVacio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.srv = ServidorDePrueba(Path(self.tmp.name) / "radar.db")

    def tearDown(self):
        self.srv.cerrar()
        self.tmp.cleanup()

    def test_escucha_solo_en_127_0_0_1(self):
        self.assertEqual(self.srv.servidor.server_address[0], "127.0.0.1")
        for host in ("0.0.0.0", "localhost", "::", "192.168.1.10"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                crear_servidor(0, host=host, ruta_db=Path(self.tmp.name) / "otra.db")

    def test_puerto_ocupado_falla_en_vez_de_compartirse(self):
        with self.assertRaises(OSError):
            crear_servidor(self.srv.servidor.server_address[1], ruta_db=Path(self.tmp.name) / "otra.db")

    def test_get_de_la_pagina(self):
        estado, cabeceras, html = self.srv.pedir("/")
        self.assertEqual(estado, 200)
        self.assertIn("text/html", cabeceras["Content-Type"])
        for texto in ("Today's radar", "Weekly trends", "Summary", "/app.js", "/estilos.css"):
            self.assertIn(texto, html)
        self.assertNotIn("{{CSRF}}", html)
        self.assertIn("default-src 'self'", cabeceras["Content-Security-Policy"])
        for ruta in ("/app.js", "/estilos.css"):
            self.assertEqual(self.srv.pedir(ruta)[0], 200)

    def test_api_version_lee_el_archivo_version(self):
        estado, datos = self.srv.json("/api/version")
        self.assertEqual(estado, 200)
        self.assertEqual(datos["version"], (RAIZ / "VERSION").read_text(encoding="utf-8").strip())
        self.assertEqual(datos["version"], "0.1.0")
        self.assertEqual(leer_version(), "0.1.0")

    def test_post_sin_csrf_se_rechaza(self):
        for metodo in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(metodo=metodo):
                estado, _, cuerpo = self.srv.pedir("/api/items/00000000-0000-4000-8000-000000000000/ocultar",
                                                   metodo=metodo, cuerpo=b"")
                self.assertEqual(estado, 403)
                self.assertIn("CSRF", cuerpo)

    def test_post_con_csrf_falso_se_rechaza(self):
        estado, _, _ = self.srv.pedir("/api/items/00000000-0000-4000-8000-000000000000/ocultar", metodo="POST",
                                      cabeceras={"X-CSRF-Token": "falso"}, cuerpo=b"")
        self.assertEqual(estado, 403)

    def test_post_con_csrf_de_otro_origen_se_rechaza(self):
        estado, _, _ = self.srv.pedir("/api/items/00000000-0000-4000-8000-000000000000/ocultar", metodo="POST",
                                      cabeceras={"X-CSRF-Token": self.srv.csrf(), "Origin": "http://evil.example"},
                                      cuerpo=b"")
        self.assertEqual(estado, 403)

    def test_host_ajeno_se_rechaza(self):
        estado, _, _ = self.srv.pedir("/api/version", cabeceras={"Host": "attacker.example"})
        self.assertEqual(estado, 421)

    def test_vacio_carga_los_datos_de_ejemplo(self):
        for ruta in ("/api/radar", "/api/tendencias", "/api/resumen"):
            with self.subTest(ruta=ruta):
                estado, datos = self.srv.json(ruta)
                self.assertEqual(estado, 200)
                self.assertEqual(datos["origen"], "ejemplo")
        self.assertTrue(self.srv.json("/api/radar")[1]["radar"])
        self.assertTrue(self.srv.json("/api/tendencias")[1]["terminos"])
        self.assertTrue(self.srv.json("/api/resumen")[1]["tarjetas"])

    def test_datos_de_ejemplo_son_de_solo_lectura(self):
        estado, _, _ = self.srv.pedir("/api/items/00000000-0000-4000-8000-000000000000/ocultar", metodo="POST",
                                      cabeceras={"X-CSRF-Token": self.srv.csrf()}, cuerpo=b"")
        self.assertEqual(estado, 409)

    def test_ruta_desconocida(self):
        self.assertEqual(self.srv.pedir("/../config.yaml")[0], 404)


class TestServidorConDatos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "radar.db"
        fuentes = descarga.cargar_fuentes(FIXTURES / "fuentes_demo.yaml", FIXTURES / "fuentes_estado_demo.json")
        correr(config=cargar_config(RAIZ / "config.yaml"), fuentes=fuentes, ruta_db=self.db,
               ahora=leer_iso("2026-11-30T12:00:00Z"), obtener=obtener_desde_fixtures(fuentes, FIXTURES / "feeds"))
        vacia = Path(self.tmp.name) / "sin_ejemplo"
        vacia.mkdir()
        self.srv = ServidorDePrueba(self.db, vacia)

    def tearDown(self):
        self.srv.cerrar()
        self.tmp.cleanup()

    def test_lee_de_la_base(self):
        estado, datos = self.srv.json("/api/radar")
        self.assertEqual((estado, datos["origen"], datos["fecha"]), (200, "base", "2026-11-30"))
        self.assertTrue(datos["radar"])
        self.assertEqual(self.srv.json("/api/resumen")[1]["tarjetas"], [])

    def test_ocultar_con_csrf_es_borrado_suave(self):
        item_id = self.srv.json("/api/radar")[1]["radar"][0]["id"]
        estado, _, _ = self.srv.pedir(f"/api/items/{item_id}/ocultar", metodo="POST",
                                      cabeceras={"X-CSRF-Token": self.srv.csrf()}, cuerpo=b"")
        self.assertEqual(estado, 200)
        ids = [i["id"] for i in self.srv.json("/api/radar")[1]["radar"]]
        self.assertNotIn(item_id, ids)
        conn = sqlite3.connect(self.db)
        try:
            borrado = conn.execute("SELECT borrado_en FROM items WHERE id = ?", (item_id,)).fetchone()[0]
        finally:
            conn.close()
        self.assertRegex(borrado, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class TestPuerto(unittest.TestCase):
    def test_puerto_por_defecto_y_del_entorno(self):
        self.assertEqual(PUERTO_POR_DEFECTO, 8765)
        self.assertEqual(puerto_configurado({}), 8765)
        self.assertEqual(puerto_configurado({"AI_NEWS_RADAR_PUERTO": "9001"}), 9001)
        self.assertEqual(puerto_configurado({"AI_NEWS_RADAR_PUERTO": "no"}), 8765)
        self.assertEqual(puerto_configurado({"AI_NEWS_RADAR_PUERTO": "70000"}), 8765)


if __name__ == "__main__":
    unittest.main()
