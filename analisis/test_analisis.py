"""Analysis tests, always with the simulated provider and fixtures. No network, no AI spend."""
from __future__ import annotations

import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from analisis import lint
from analisis.__main__ import analizar, ultimo_resumen
from analisis.lectura import construir_prompt, extraer_json, leer_entrada
from analisis.proveedor import ErrorProveedor, ProveedorSimulado
from base.migraciones import conectar, leer_iso
from recolector import descarga
from recolector.__main__ import cargar_config, correr, obtener_desde_fixtures

RAIZ = Path(__file__).resolve().parent.parent
FIXTURES = RAIZ / "tests" / "fixtures"
AHORA = leer_iso("2026-11-30T12:00:00Z")

_bloqueo = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("las pruebas no salen a internet"))


def setUpModule():
    _bloqueo.start()


def tearDownModule():
    _bloqueo.stop()


class ProveedorQueFalla:
    nombre = "simulado"

    def preguntar(self, paso, sistema, usuario, modelo):
        raise ErrorProveedor("caído")


def entrada_minima():
    return {
        "items": [
            {"ref": "i1", "id": "11111111-1111-4111-8111-111111111111", "titular": "Lab ships 2 new models",
             "url": "https://example.com/a", "resumen": "Both run on 1 GPU.", "fuente": "Example"},
            {"ref": "i2", "id": "22222222-2222-4222-8222-222222222222", "titular": "Benchmark for agents",
             "url": "https://example.com/b", "resumen": "", "fuente": "Example"},
        ]
    }


def tarjeta(**cambios):
    base = {"titulo": "Two new models", "resumen": "A lab shipped 2 new models that run on 1 GPU.",
            "evidencias": ["i1"], "enlaces": ["https://example.com/a"]}
    return {**base, **cambios}


def respuesta(*tarjetas):
    return json.dumps({"tarjetas": list(tarjetas)})


class TestLint(unittest.TestCase):
    def revisar(self, texto, minimo=1):
        return lint.revisar(texto, entrada_minima(), minimo=minimo, maximo=5)

    def test_tarjeta_valida(self):
        rev = self.revisar(respuesta(tarjeta()))
        self.assertTrue(rev.ok, rev.errores)
        self.assertEqual(rev.tarjetas[0]["evidencias"][0]["url"], "https://example.com/a")

    def test_acepta_bloque_json_con_texto_alrededor(self):
        self.assertTrue(self.revisar("Sure:\n```json\n" + respuesta(tarjeta()) + "\n```").ok)

    def test_no_json(self):
        self.assertEqual(self.revisar("not json at all").errores, ["la respuesta no es JSON"])

    def test_numero_de_tarjetas(self):
        rev = lint.revisar(respuesta(tarjeta()), entrada_minima(), minimo=3, maximo=5)
        self.assertIn("se esperan de 3 a 5", rev.errores[0])

    def test_id_que_no_viene_de_la_entrada(self):
        self.assertIn("id desconocido", self.revisar(respuesta(tarjeta(evidencias=["i9"]))).errores[0])

    def test_uuid_inventado_en_el_texto(self):
        rev = self.revisar(respuesta(tarjeta(resumen="See 99999999-9999-4999-8999-999999999999.")))
        self.assertTrue(any("id desconocido" in e for e in rev.errores), rev.errores)

    def test_enlace_que_no_viene_de_la_entrada(self):
        rev = self.revisar(respuesta(tarjeta(enlaces=["https://evil.example/x"])))
        self.assertIn("enlace que no viene de la entrada", rev.errores[0])

    def test_enlace_inventado_dentro_del_texto(self):
        rev = self.revisar(respuesta(tarjeta(resumen="More at https://evil.example/y.")))
        self.assertIn("enlace que no viene de la entrada", rev.errores[0])

    def test_emojis(self):
        self.assertIn("emojis", self.revisar(respuesta(tarjeta(titulo="Two new models 🚀"))).errores[0])

    def test_afirmacion_sin_evidencia(self):
        self.assertIn("sin evidencia", self.revisar(respuesta(tarjeta(evidencias=[], enlaces=[]))).errores[0])

    def test_cifra_sin_evidencia(self):
        rev = self.revisar(respuesta(tarjeta(resumen="Adoption grew 40% this week.")))
        self.assertIn("cifra sin evidencia '40'", rev.errores[0])

    def test_cifra_de_otra_noticia_no_vale(self):
        rev = self.revisar(respuesta(tarjeta(resumen="2 new models.", evidencias=["i2"], enlaces=["https://example.com/b"])))
        self.assertIn("cifra sin evidencia", rev.errores[0])

    def test_una_tarjeta_mala_rechaza_todo(self):
        rev = self.revisar(respuesta(tarjeta(), tarjeta(evidencias=["i7"])))
        self.assertFalse(rev.ok)
        self.assertEqual(rev.tarjetas, [])


class TestAnalisis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "radar.db"
        self.config = cargar_config(RAIZ / "config.yaml")
        fuentes = descarga.cargar_fuentes(FIXTURES / "fuentes_demo.yaml", FIXTURES / "fuentes_estado_demo.json")
        correr(config=self.config, fuentes=fuentes, ruta_db=self.db, ahora=AHORA,
               obtener=obtener_desde_fixtures(fuentes, FIXTURES / "feeds"),
               carpeta_redes=RAIZ / "entradas", incluir_ejemplo=True)
        self.conn = conectar(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ejecuciones(self):
        return [dict(f) for f in self.conn.execute("SELECT * FROM ejecuciones_ia ORDER BY rowid")]

    def test_entrada_y_prompt(self):
        entrada = leer_entrada(self.conn, AHORA, self.config["ia"])
        self.assertEqual([i["ref"] for i in entrada["items"]][:3], ["i1", "i2", "i3"])
        sistema, usuario = construir_prompt(entrada, self.config["ia"])
        self.assertIn("between 3 and 5", sistema)
        datos = json.loads(usuario)
        self.assertNotIn("id", datos["titulares"][0], "el modelo solo ve referencias cortas")

    def test_resumen_valido(self):
        r = analizar(self.conn, self.config, ProveedorSimulado(FIXTURES / "ia"), AHORA)
        self.assertTrue(r.ok, r.errores)
        self.assertEqual(len(r.tarjetas), 3)
        guardado = ultimo_resumen(self.conn)
        self.assertEqual(guardado["id"], r.resumen_id)
        self.assertEqual(guardado["proveedor"], "simulado")
        urls = {i["url"] for i in r.entrada["items"]}
        for t in guardado["tarjetas"]:
            self.assertTrue(all(ev["url"] in urls for ev in t["evidencias"]))
        e = self.ejecuciones()[-1]
        self.assertEqual((e["ok"], e["rechazada_lint"], e["paso"], e["proveedor"]), (1, 0, "tendencias", "simulado"))

    def test_resumen_rechazado_por_el_lint_no_pisa_el_anterior(self):
        bueno = analizar(self.conn, self.config, ProveedorSimulado(FIXTURES / "ia"), AHORA)
        malo = analizar(self.conn, self.config, ProveedorSimulado(FIXTURES / "ia_rechazada"), AHORA)
        self.assertFalse(malo.ok)
        texto = "\n".join(malo.errores)
        for esperado in ("emojis", "cifra sin evidencia", "id desconocido", "enlace que no viene", "sin evidencia"):
            self.assertIn(esperado, texto)
        self.assertEqual(ultimo_resumen(self.conn)["id"], bueno.resumen_id)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM resumenes").fetchone()[0], 1)
        e = self.ejecuciones()[-1]
        self.assertEqual((e["ok"], e["rechazada_lint"]), (0, 1))
        self.assertEqual(e["errores_lint"], len(malo.errores))

    def test_si_el_modelo_falla_no_se_pisa_el_resumen(self):
        bueno = analizar(self.conn, self.config, ProveedorSimulado(FIXTURES / "ia"), AHORA)
        caido = analizar(self.conn, self.config, ProveedorQueFalla(), AHORA)
        self.assertFalse(caido.ok)
        self.assertIn("el proveedor falló", caido.errores[0])
        self.assertEqual(ultimo_resumen(self.conn)["id"], bueno.resumen_id)
        e = self.ejecuciones()[-1]
        self.assertEqual((e["ok"], e["tokens_entrada"], e["tokens_salida"]), (0, None, None))

    def test_ejecuciones_ia_solo_numeros(self):
        analizar(self.conn, self.config, ProveedorSimulado(FIXTURES / "ia"), AHORA)
        columnas = set(self.ejecuciones()[0])
        self.assertFalse(columnas & {"texto", "prompt", "respuesta", "sistema", "usuario"})
        respuesta_simulada = (FIXTURES / "ia" / "tendencias.txt").read_text(encoding="utf-8")
        for valor in self.ejecuciones()[0].values():
            self.assertFalse(isinstance(valor, str) and len(valor) > 120, "no se guarda texto largo")
        self.assertNotIn(respuesta_simulada[:40], json.dumps(self.ejecuciones()))

    def test_sin_titulares_no_llama_al_modelo(self):
        llamado = mock.Mock()
        self.conn.execute("UPDATE items SET borrado_en = '2026-11-30T12:00:00Z'")
        self.conn.commit()
        r = analizar(self.conn, self.config, llamado, AHORA)
        self.assertFalse(r.ok)
        llamado.preguntar.assert_not_called()
        self.assertEqual(self.ejecuciones(), [])

    def test_extraer_json(self):
        self.assertEqual(extraer_json('noise {"a": 1} noise'), {"a": 1})


if __name__ == "__main__":
    unittest.main()
