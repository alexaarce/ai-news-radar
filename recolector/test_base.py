"""SQLite tests: schema, migrations and that stored rows carry UUIDs and UTC dates with Z."""
from __future__ import annotations

import re
import socket
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from base.migraciones import ahora_iso, aplicar, conectar, crear_base, leer_iso, nuevo_id
from recolector import descarga
from recolector.__main__ import RAIZ, cargar_config, correr, obtener_desde_fixtures

FIXTURES = RAIZ / "tests" / "fixtures"
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
TABLAS_DATOS = ["fuentes", "items", "corridas", "tendencias", "resumenes", "ejecuciones_ia"]
COMUNES = {"id", "creado_en", "creado_por", "actualizado_en", "actualizado_por", "borrado_en"}
AHORA = leer_iso("2026-11-30T12:00:00Z")


class TestEsquema(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = crear_base(Path(self.tmp.name) / "radar.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def columnas(self, tabla):
        return {fila[1] for fila in self.conn.execute(f"PRAGMA table_info({tabla})")}

    def test_tablas_strict_con_campos_comunes(self):
        for tabla in TABLAS_DATOS:
            sql = self.conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (tabla,)).fetchone()[0]
            self.assertTrue(sql.rstrip().endswith("STRICT"), tabla)
            self.assertTrue(COMUNES <= self.columnas(tabla), tabla)

    def test_migraciones_es_tecnica(self):
        self.assertEqual(self.columnas("migraciones"), {"version", "aplicada_en"})

    def test_nombres_en_snake_case(self):
        nombres = [r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")]
        for nombre in nombres:
            self.assertRegex(nombre, r"^[a-z][a-z0-9_]*$")
            if nombre in TABLAS_DATOS:
                for columna in self.columnas(nombre):
                    self.assertRegex(columna, r"^[a-z][a-z0-9_]*$")

    def test_ejecuciones_ia_sin_texto(self):
        columnas = self.columnas("ejecuciones_ia")
        self.assertTrue({"proveedor", "modelo", "tokens_entrada", "tokens_salida", "coste_usd", "ok"} <= columnas)
        self.assertFalse(columnas & {"texto", "prompt", "respuesta", "entrada", "salida"})

    def test_migraciones_no_se_repiten(self):
        self.assertEqual(aplicar(self.conn), [])
        versiones = [r[0] for r in self.conn.execute("SELECT version FROM migraciones")]
        esperadas = sorted(a.stem for a in (RAIZ / "migraciones").glob("*.sql"))
        self.assertEqual(versiones, esperadas)
        self.assertEqual(versiones[0], "001_inicial")

    def _insertar_fuente(self, id_, fecha):
        self.conn.execute(
            "INSERT INTO fuentes (id, nombre, url, tipo, creado_en, creado_por, actualizado_en, actualizado_por)"
            " VALUES (?, 'x', 'https://example.com/f', 'rss', ?, 'prueba', ?, 'prueba')",
            (id_, fecha, fecha),
        )

    def test_check_rechaza_uuid_malo(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self._insertar_fuente("no-es-un-uuid", "2026-11-30T12:00:00Z")

    def test_check_rechaza_fechas_sin_z_o_con_milisegundos(self):
        for fecha in ("2026-11-30T12:00:00.123Z", "2026-11-30T12:00:00+00:00", "2026-11-30 12:00:00"):
            with self.subTest(fecha=fecha), self.assertRaises(sqlite3.IntegrityError):
                self._insertar_fuente(nuevo_id(), fecha)

    def test_strict_rechaza_tipos(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO ejecuciones_ia (id, proveedor, modelo, tokens_entrada, ok, creado_en, creado_por,"
                " actualizado_en, actualizado_por) VALUES (?, 'p', 'm', 'muchos', 1, ?, 'x', ?, 'x')",
                (nuevo_id(), "2026-11-30T12:00:00Z", "2026-11-30T12:00:00Z"),
            )

    def test_ahora_iso(self):
        self.assertRegex(ahora_iso(), FECHA)
        self.assertEqual(ahora_iso(leer_iso("2026-11-30T12:00:00Z")), "2026-11-30T12:00:00Z")


class TestFilasGuardadas(unittest.TestCase):
    def test_uuid_y_fechas_utc_con_z(self):
        with mock.patch.object(socket.socket, "connect", side_effect=AssertionError("sin red")):
            with tempfile.TemporaryDirectory() as tmp:
                db = Path(tmp) / "radar.db"
                fuentes = descarga.cargar_fuentes(FIXTURES / "fuentes_demo.yaml", FIXTURES / "fuentes_estado_demo.json")
                correr(
                    config=cargar_config(RAIZ / "config.yaml"),
                    fuentes=fuentes,
                    ruta_db=db,
                    ahora=AHORA,
                    obtener=obtener_desde_fixtures(fuentes, FIXTURES / "feeds"),
                    carpeta_redes=RAIZ / "entradas",
                    incluir_ejemplo=True,
                )
                conn = conectar(db)
                try:
                    totales = {}
                    for tabla in ["fuentes", "items", "corridas", "tendencias"]:
                        filas = conn.execute(f"SELECT * FROM {tabla}").fetchall()
                        totales[tabla] = len(filas)
                        for fila in filas:
                            self.assertRegex(fila["id"], UUID)
                            for campo in fila.keys():
                                if campo.endswith("_en") and fila[campo] is not None:
                                    self.assertRegex(fila[campo], FECHA, f"{tabla}.{campo}")
                    radar = conn.execute("SELECT count(*) FROM items WHERE radar_fecha = '2026-11-30'").fetchone()[0]
                finally:
                    conn.close()
        self.assertTrue(all(totales.values()), totales)
        self.assertEqual(totales["items"], 7, "4 de los feeds y 3 del ejemplo de redes")
        self.assertGreater(radar, 0)


if __name__ == "__main__":
    unittest.main()
