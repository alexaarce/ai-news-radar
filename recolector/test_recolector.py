"""Collector tests. No network: feeds come from tests/fixtures and sockets are blocked."""
from __future__ import annotations

import socket
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

from base.migraciones import leer_iso
from recolector import dedup, descarga, puntuar
from recolector.__main__ import RAIZ, cargar_config, correr, obtener_desde_fixtures

FIXTURES = RAIZ / "tests" / "fixtures"
FEEDS = FIXTURES / "feeds"
AHORA = leer_iso("2026-11-30T12:00:00Z")
FUENTE_RSS = {"nombre": "Example AI Lab", "url": "https://example.com/feed.xml", "tipo": "rss", "mirada": "ia", "plataforma": "web"}
FUENTE_ATOM = {"nombre": "Example Blog", "url": "https://blog.example.org/atom.xml", "tipo": "atom", "mirada": "ia", "plataforma": "web"}

_bloqueo = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("las pruebas no salen a internet"))


def setUpModule():
    _bloqueo.start()


def tearDownModule():
    _bloqueo.stop()


def leer_fixture(nombre):
    return lambda url, timeout: (FEEDS / nombre).read_bytes()


def descargar(fuente, obtener):
    return descarga.descargar_fuente(fuente, ahora=AHORA, ventana_dias=7, timeout=5, max_items=40, obtener=obtener)


class TestDescarga(unittest.TestCase):
    def test_fuente_rss_que_responde(self):
        r = descargar(FUENTE_RSS, leer_fixture("rss_ok.xml"))
        self.assertTrue(r.ok)
        self.assertEqual(len(r.items), 3, "la entrada de octubre queda fuera de la ventana")
        primero = r.items[0]
        self.assertEqual(primero["titular"], "Example Lab releases an open-weight reasoning model")
        self.assertEqual(primero["resumen"], "The new model targets inference on a single GPU.")
        self.assertEqual(primero["publicado_en"], leer_iso("2026-11-30T08:00:00Z"))
        self.assertEqual(primero["mirada"], "ia")

    def test_fuente_atom_que_responde(self):
        r = descargar(FUENTE_ATOM, leer_fixture("atom_ok.xml"))
        self.assertTrue(r.ok)
        self.assertEqual(len(r.items), 3)

    def test_fuente_que_falla_por_tiempo(self):
        def lenta(url, timeout):
            raise requests.Timeout("tardó demasiado")

        r = descargar(FUENTE_RSS, lenta)
        self.assertFalse(r.ok)
        self.assertIn("Timeout", r.error)
        self.assertEqual(r.items, [])

    def test_feed_roto_es_un_error(self):
        r = descargar(FUENTE_RSS, leer_fixture("roto.xml"))
        self.assertFalse(r.ok)

    def test_timeout_llega_a_requests(self):
        with mock.patch.object(descarga.requests, "get") as get:
            get.return_value.content = (FEEDS / "rss_ok.xml").read_bytes()
            descarga.obtener_http("https://example.com/feed.xml", 7)
        self.assertEqual(get.call_args.kwargs["timeout"], 7)

    def test_solo_fuentes_aprobadas(self):
        fuentes = descarga.cargar_fuentes(FIXTURES / "fuentes_demo.yaml", FIXTURES / "fuentes_estado_demo.json")
        self.assertEqual([f["nombre"] for f in fuentes], ["Example AI Lab", "Example Blog", "Example Offline"])

    def test_fuentes_de_ejemplo_del_repo(self):
        fuentes = descarga.cargar_fuentes(RAIZ / "fuentes.yaml", RAIZ / "datos" / "fuentes_estado.json")
        self.assertEqual(len(fuentes), 10)
        campos = {"nombre", "url", "tipo", "angulo", "categoria", "idioma", "pais", "mirada", "plataforma"}
        for f in fuentes:
            self.assertTrue(campos <= set(f), f["nombre"])
            self.assertIn(f["tipo"], {"rss", "atom"})
            self.assertEqual(f["mirada"], "ia")


class TestCorrida(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "radar.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_una_fuente_falla_y_la_corrida_sigue(self):
        fuentes = descarga.cargar_fuentes(FIXTURES / "fuentes_demo.yaml", FIXTURES / "fuentes_estado_demo.json")
        res = correr(
            config=cargar_config(RAIZ / "config.yaml"),
            fuentes=fuentes,
            ruta_db=self.db,
            ahora=AHORA,
            obtener=obtener_desde_fixtures(fuentes, FEEDS),
            ruta_json=Path(self.tmp.name) / "radar.json",
        )
        c = res["corrida"]
        self.assertEqual((c["fuentes_total"], c["fuentes_ok"], c["fuentes_error"]), (3, 2, 1))
        self.assertEqual(c["errores"][0]["fuente"], "Example Offline")
        self.assertEqual(c["repetidos_url"], 1)
        self.assertEqual(c["repetidos_titulo"], 1)
        self.assertEqual(c["items_nuevos"], 4)
        self.assertTrue(res["radar"])
        self.assertTrue((Path(self.tmp.name) / "radar.json").exists())

        conn = sqlite3.connect(self.db)
        try:
            fila = conn.execute("SELECT fuentes_ok, fuentes_error, terminada_en FROM corridas").fetchone()
            self.assertEqual(fila[:2], (2, 1))
            self.assertIsNotNone(fila[2])
            self.assertEqual(conn.execute("SELECT count(*) FROM items").fetchone()[0], 4)
        finally:
            conn.close()

    def test_segunda_corrida_no_duplica(self):
        fuentes = descarga.cargar_fuentes(FIXTURES / "fuentes_demo.yaml", FIXTURES / "fuentes_estado_demo.json")
        opciones = dict(
            config=cargar_config(RAIZ / "config.yaml"),
            fuentes=fuentes,
            ruta_db=self.db,
            ahora=AHORA,
            obtener=obtener_desde_fixtures(fuentes, FEEDS),
        )
        correr(**opciones)
        segunda = correr(**opciones)
        self.assertEqual(segunda["corrida"]["items_nuevos"], 0)


class TestDedup(unittest.TestCase):
    def test_normalizar_url_quita_rastreo(self):
        self.assertEqual(
            dedup.normalizar_url("http://www.Example.com/news/a/?utm_source=x&id=3&fbclid=abc#top"),
            "https://example.com/news/a?id=3",
        )

    def test_dedup_por_url(self):
        items = [
            {"titular": "Uno sobre modelos abiertos", "url": "https://example.com/a?utm_medium=rss"},
            {"titular": "Otro titular muy distinto", "url": "https://www.example.com/a/"},
        ]
        nuevos, por_url, por_titulo = dedup.deduplicar(items, umbral=0.85)
        self.assertEqual((len(nuevos), por_url, por_titulo), (1, 1, 0))
        self.assertEqual(nuevos[0]["url_normalizada"], "https://example.com/a")

    def test_dedup_por_titulo_parecido(self):
        items = [
            {"titular": "Example Lab releases an open-weight reasoning model", "url": "https://a.example/1"},
            {"titular": "Example Lab Releases an Open Weight Reasoning Model!", "url": "https://b.example/2"},
            {"titular": "A completely different story about chips", "url": "https://c.example/3"},
        ]
        nuevos, por_url, por_titulo = dedup.deduplicar(items, umbral=0.85)
        self.assertEqual((len(nuevos), por_url, por_titulo), (2, 0, 1))

    def test_titulos_cortos_no_se_confunden(self):
        self.assertFalse(dedup.titulos_parecidos("AI news", "AI views", 0.6))

    def test_dedup_contra_lo_ya_guardado(self):
        items = [{"titular": "Algo nuevo sobre agentes de IA", "url": "https://example.com/x"}]
        nuevos, por_url, _ = dedup.deduplicar(items, umbral=0.85, urls_vistas={"https://example.com/x"})
        self.assertEqual((nuevos, por_url), ([], 1))

    def test_redes_solo_por_url(self):
        items = [
            {"titular": "Sample: our new LLM is out today", "url": "https://x.com/a/status/1", "origen": "redes"},
            {"titular": "Sample: our new LLM is out today", "url": "https://x.com/b/status/2", "origen": "redes"},
        ]
        nuevos, _, por_titulo = dedup.deduplicar(items, umbral=0.85)
        self.assertEqual((len(nuevos), por_titulo), (2, 0))


class TestPuntuar(unittest.TestCase):
    PALABRAS = [
        {"peso": 3, "palabras": ["inteligencia artificial", "llm"]},
        {"peso": 1, "palabras": ["ia", "model"]},
    ]

    def test_titulo_cuenta_doble_y_resumen_simple(self):
        reglas = puntuar.compilar(self.PALABRAS)
        puntos, coincidencias = puntuar.puntuar_item({"titular": "A new LLM", "resumen": "model card inside"}, reglas)
        self.assertEqual(puntos, 2 * 3 + 1)
        self.assertEqual(coincidencias, ["llm", "model"])

    def test_sin_acentos_ni_mayusculas(self):
        reglas = puntuar.compilar(self.PALABRAS)
        puntos, _ = puntuar.puntuar_item({"titular": "La INTELIGENCIA ARTIFICIAL llega", "resumen": ""}, reglas)
        self.assertEqual(puntos, 6)

    def test_palabra_entera(self):
        reglas = puntuar.compilar(self.PALABRAS)
        puntos, _ = puntuar.puntuar_item({"titular": "Social media and models", "resumen": ""}, reglas)
        self.assertEqual(puntos, 0, "'ia' no cuenta dentro de 'media' ni 'model' dentro de 'models'")

    def test_ordena_por_puntos(self):
        items = [{"titular": "Office update"}, {"titular": "New LLM model"}]
        ordenados = puntuar.puntuar(items, self.PALABRAS)
        self.assertEqual(ordenados[0]["titular"], "New LLM model")
        self.assertEqual(ordenados[1]["puntos"], 0)

    def test_config_del_repo(self):
        config = cargar_config(RAIZ / "config.yaml")
        self.assertTrue(puntuar.compilar(config["palabras_clave"]))
        self.assertIn("ia", config)
        self.assertEqual(config["redes"]["carpeta"], "entradas")


if __name__ == "__main__":
    unittest.main()
