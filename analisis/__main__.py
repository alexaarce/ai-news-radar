"""Writes the weekly trend cards with the configured AI provider.

    python -m analisis            # uses LLM_PROVEEDOR or ia.proveedor (default: simulado)
    python -m analisis --demo     # offline, on the demo base made by "python -m recolector --demo"

Steps: pick candidates from the base -> ask the provider -> lint without AI -> save.
If the provider fails or the lint rejects the answer, the previous summary stays as it was.
Every call is logged in ejecuciones_ia with numbers only.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from analisis import lint
from analisis.lectura import construir_prompt, leer_entrada
from analisis.proveedor import ErrorProveedor, Proveedor, cargar_env, crear_proveedor, modelo_configurado
from base.migraciones import ahora_iso, crear_base, leer_iso, nuevo_id

RAIZ = Path(__file__).resolve().parent.parent
AUTOR = "analisis"
PASO = "tendencias"
FORMATO = "ai_news_radar.resumen.v1"
DEMO_AHORA = "2026-11-30T12:00:00Z"
DEMO_DB = RAIZ / "data" / "ai_news_radar_demo.db"
DEMO_JSON = RAIZ / "data" / "ejemplo" / "resumen_ejemplo.json"


@dataclass
class Resultado:
    ok: bool
    errores: list[str] = field(default_factory=list)
    resumen_id: str | None = None
    ejecucion_id: str | None = None
    tarjetas: list[dict] = field(default_factory=list)
    entrada: dict | None = None


def registrar_ejecucion(conn, *, proveedor: str, modelo: str, respuesta, duracion_ms: int, ok: bool,
                        errores_lint: int, ahora_s: str) -> str:
    ejecucion_id = nuevo_id()
    conn.execute(
        "INSERT INTO ejecuciones_ia (id, paso, proveedor, modelo, tokens_entrada, tokens_salida, coste_usd,"
        " duracion_ms, ok, rechazada_lint, errores_lint, creado_en, creado_por, actualizado_en, actualizado_por)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ejecucion_id, PASO, proveedor, (modelo or "desconocido")[:120],
            getattr(respuesta, "tokens_entrada", None), getattr(respuesta, "tokens_salida", None),
            getattr(respuesta, "coste_usd", None), max(0, duracion_ms), int(ok),
            int(errores_lint > 0), errores_lint, ahora_s, AUTOR, ahora_s, AUTOR,
        ),
    )
    conn.commit()
    return ejecucion_id


def analizar(conn: sqlite3.Connection, config: dict, proveedor: Proveedor, ahora: datetime,
             modelo: str | None = None) -> Resultado:
    ia = config.get("ia") or {}
    ahora_s = ahora_iso(ahora)
    entrada = leer_entrada(conn, ahora, ia)
    if not entrada["items"]:
        return Resultado(ok=False, errores=["no hay titulares recogidos esta semana"], entrada=entrada)

    sistema, usuario = construir_prompt(entrada, ia)
    inicio = time.monotonic()
    respuesta, error = None, None
    try:
        respuesta = proveedor.preguntar(PASO, sistema, usuario, modelo)
    except ErrorProveedor as e:
        error = str(e)
    duracion = int((time.monotonic() - inicio) * 1000)

    if respuesta is None:
        ejecucion_id = registrar_ejecucion(conn, proveedor=proveedor.nombre, modelo=modelo or proveedor.nombre,
                                           respuesta=None, duracion_ms=duracion, ok=False, errores_lint=0,
                                           ahora_s=ahora_s)
        return Resultado(ok=False, errores=[f"el proveedor falló: {error}"], ejecucion_id=ejecucion_id, entrada=entrada)

    revision = lint.revisar(respuesta.texto, entrada, int(ia.get("tarjetas_min", 3)), int(ia.get("tarjetas_max", 5)))
    ejecucion_id = registrar_ejecucion(conn, proveedor=proveedor.nombre, modelo=respuesta.modelo, respuesta=respuesta,
                                       duracion_ms=duracion, ok=revision.ok, errores_lint=len(revision.errores),
                                       ahora_s=ahora_s)
    if not revision.ok:
        return Resultado(ok=False, errores=revision.errores, ejecucion_id=ejecucion_id, entrada=entrada)

    contenido = {"formato": FORMATO, "tarjetas": revision.tarjetas}
    resumen_id = nuevo_id()
    conn.execute(
        "INSERT INTO resumenes (id, tipo, periodo_inicio, periodo_fin, texto, ejecucion_ia_id, creado_en, creado_por,"
        " actualizado_en, actualizado_por) VALUES (?, 'semana', ?, ?, ?, ?, ?, ?, ?, ?)",
        (resumen_id, entrada["semana_inicio"], entrada["semana_fin"], json.dumps(contenido, ensure_ascii=False),
         ejecucion_id, ahora_s, AUTOR, ahora_s, AUTOR),
    )
    conn.commit()
    return Resultado(ok=True, resumen_id=resumen_id, ejecucion_id=ejecucion_id, tarjetas=revision.tarjetas,
                     entrada=entrada)


def ultimo_resumen(conn: sqlite3.Connection) -> dict | None:
    fila = conn.execute(
        "SELECT r.id, r.periodo_inicio, r.periodo_fin, r.texto, r.creado_en, e.proveedor, e.modelo"
        " FROM resumenes r LEFT JOIN ejecuciones_ia e ON e.id = r.ejecucion_ia_id"
        " WHERE r.borrado_en IS NULL AND r.tipo = 'semana' ORDER BY r.creado_en DESC, r.rowid DESC LIMIT 1"
    ).fetchone()
    if not fila:
        return None
    contenido = json.loads(fila["texto"])
    return {
        "formato": FORMATO,
        "id": fila["id"],
        "semana_inicio": fila["periodo_inicio"],
        "semana_fin": fila["periodo_fin"],
        "generado_en": fila["creado_en"],
        "proveedor": fila["proveedor"],
        "modelo": fila["modelo"],
        "tarjetas": contenido.get("tarjetas", []),
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="python -m analisis", description="Weekly AI trend cards.")
    p.add_argument("--demo", action="store_true", help="offline run on the demo base with the simulated provider")
    p.add_argument("--db", type=Path, help="SQLite file (default data/ai_news_radar.db)")
    p.add_argument("--ahora", help="fixed UTC time, e.g. 2026-11-30T12:00:00Z")
    p.add_argument("--json", type=Path, help="also write the summary to this JSON file")
    args = p.parse_args(argv)

    from recolector.__main__ import cargar_config

    config = cargar_config(RAIZ / "config.yaml")
    if args.demo:
        entorno = {"LLM_PROVEEDOR": "simulado"}
        ahora = leer_iso(args.ahora or DEMO_AHORA)
        ruta_db = args.db or DEMO_DB
        ruta_json = args.json or DEMO_JSON
        if not ruta_db.exists():
            print("No hay base de demo: corre antes 'python -m recolector --demo'.")
            return 1
    else:
        cargar_env(RAIZ / ".env")
        import os

        entorno = os.environ
        ahora = leer_iso(args.ahora) if args.ahora else datetime.now(timezone.utc)
        ruta_db = args.db or RAIZ / "data" / "ai_news_radar.db"
        ruta_json = args.json

    try:
        proveedor = crear_proveedor(config, entorno)
    except ErrorProveedor as e:
        print(f"No se pudo preparar el proveedor: {e}")
        return 2
    modelo = modelo_configurado(config, entorno)

    conn = crear_base(ruta_db)
    try:
        resultado = analizar(conn, config, proveedor, ahora, modelo)
        resumen = ultimo_resumen(conn)
    finally:
        conn.close()

    print(f"Proveedor: {proveedor.nombre}")
    if resultado.ok:
        print(f"Resumen guardado con {len(resultado.tarjetas)} tarjetas:")
        for t in resultado.tarjetas:
            print(f"  - {t['titulo']}")
        if ruta_json and resumen:
            ruta_json.parent.mkdir(parents=True, exist_ok=True)
            ruta_json.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"JSON: {ruta_json}")
        return 0
    print("No se guardó un resumen nuevo; el anterior se mantiene.")
    for e in resultado.errores:
        print(f"  - {e}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
