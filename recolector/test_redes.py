"""Tests for reading social posts from JSON files. No network, no APIs."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from base.migraciones import leer_iso
from recolector import redes
from recolector.__main__ import RAIZ

FIXTURES = RAIZ / "tests" / "fixtures" / "redes"
EJEMPLO = RAIZ / "entradas" / "ejemplo" / "redes-ejemplo.json"
AHORA = leer_iso("2026-11-30T12:00:00Z")


class TestRedes(unittest.TestCase):
    def test_ejemplo_del_repo_tiene_x_instagram_y_tiktok(self):
        items, errores = redes.leer_archivo(EJEMPLO)
        self.assertEqual(errores, [])
        self.assertEqual(sorted(i["plataforma"] for i in items), ["instagram", "tiktok", "x"])
        for item in items:
            self.assertEqual(item["origen"], "redes")
            self.assertEqual(item["mirada"], "ia")
            self.assertEqual(item["fuente"]["tipo"], "json_redes")
            self.assertTrue(item["url"].startswith("https://"))
            self.assertIsNotNone(item["publicado_en"])

    def test_formato_de_item(self):
        items, _ = redes.leer_archivo(FIXTURES / "redes_mixto.json")
        x = items[0]
        self.assertEqual(x["titular"], "Sample: our new LLM is out today")
        self.assertIn("Second line", x["resumen"])
        self.assertEqual(x["fuente"]["url"], "https://x.com/exampleailab")
        self.assertEqual(x["publicado_en"], leer_iso("2026-11-30T10:00:00Z"))
        self.assertEqual(items[1]["plataforma"], "tiktok", "la plataforma se pasa a minúsculas")

    def test_filas_malas_se_saltan_y_se_anotan(self):
        items, errores = redes.leer_archivo(FIXTURES / "redes_mixto.json")
        self.assertEqual(len(items), 3)
        self.assertEqual(len(errores), 2)
        self.assertIn("plataforma desconocida", errores[0])
        self.assertIn("url", errores[1])

    def test_json_roto_no_tumba_la_lectura(self):
        items, errores = redes.leer_archivo(FIXTURES / "roto.json")
        self.assertEqual(items, [])
        self.assertEqual(len(errores), 1)

    def test_lista_sin_envoltorio(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "lista.json"
            fila = {"plataforma": "x", "cuenta": "openai", "url": "https://x.com/openai/status/1", "texto": "Hola"}
            ruta.write_text(json.dumps([fila]), encoding="utf-8")
            items, errores = redes.leer_archivo(ruta)
        self.assertEqual((len(items), errores), (1, []))

    def test_carpeta_aplica_ventana_y_salta_el_ejemplo(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            shutil.copy(FIXTURES / "redes_mixto.json", carpeta / "export.json")
            shutil.copy(FIXTURES / "roto.json", carpeta / "roto.json")
            (carpeta / "ejemplo").mkdir()
            shutil.copy(EJEMPLO, carpeta / "ejemplo" / "redes-ejemplo.json")

            items, errores = redes.leer_carpeta(carpeta, ahora=AHORA, ventana_dias=7)
            self.assertEqual(len(items), 2, "la publicación de septiembre queda fuera")
            self.assertEqual(len(errores), 3)

            con_ejemplo, _ = redes.leer_carpeta(carpeta, ahora=AHORA, ventana_dias=7, incluir_ejemplo=True)
            self.assertEqual(len(con_ejemplo), 5)

    def test_carpeta_que_no_existe(self):
        self.assertEqual(redes.leer_carpeta(RAIZ / "no_existe", ahora=AHORA, ventana_dias=7), ([], []))


if __name__ == "__main__":
    unittest.main()
