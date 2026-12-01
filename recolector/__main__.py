"""Runs the collector: python -m recolector [--demo] [--sin-feeds] [--db RUTA] [--json RUTA]

Steps: read approved sources -> download headlines -> read social JSON files -> dedup -> score
-> save to SQLite -> build the daily radar and the weekly trends -> write a JSON file.
No language model is called.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from ruamel.yaml import YAML

from base.migraciones import ahora_iso, crear_base, leer_iso
from recolector import dedup, descarga, puntuar, redes, salida

RAIZ = Path(__file__).resolve().parent.parent
AUTOR = "recolector"

# Demo mode: offline, with the invented feeds in tests/fixtures and a fixed clock.
DEMO_AHORA = "2026-11-30T12:00:00Z"
DEMO_FUENTES = RAIZ / "tests" / "fixtures" / "fuentes_demo.yaml"
DEMO_ESTADO = RAIZ / "tests" / "fixtures" / "fuentes_estado_demo.json"
DEMO_FEEDS = RAIZ / "tests" / "fixtures" / "feeds"
DEMO_DB = RAIZ / "data" / "ai_news_radar_demo.db"
DEMO_JSON = RAIZ / "data" / "ejemplo" / "radar_ejemplo.json"


def cargar_config(ruta: str | Path) -> dict:
    return YAML(typ="safe").load(Path(ruta).read_text(encoding="utf-8")) or {}


def obtener_desde_fixtures(fuentes: list[dict], carpeta: Path):
    """Fake downloader: each source reads the file named in its "fixture" field; no field means no answer."""
    mapa = {f["url"]: f.get("fixture") for f in fuentes}

    def obtener(url: str, timeout: float) -> bytes:
        nombre = mapa.get(url)
        if not nombre:
            raise requests.ConnectionError("sin respuesta (simulada)")
        return (carpeta / nombre).read_bytes()

    return obtener


def correr(
    *,
    config: dict,
    fuentes: list[dict],
    ruta_db: str | Path,
    ahora: datetime,
    obtener=descarga.obtener_http,
    carpeta_redes: str | Path | None = None,
    incluir_ejemplo: bool = False,
    ruta_json: str | Path | None = None,
) -> dict:
    cfg_radar = config.get("radar", {})
    ventana = int(cfg_radar.get("ventana_dias", 7))
    ahora_s = ahora_iso(ahora)

    conn = crear_base(ruta_db)
    try:
        corrida_id = salida.iniciar_corrida(conn, ahora_s, AUTOR)

        resultados = descarga.descargar_todas(
            fuentes,
            ahora=ahora,
            ventana_dias=ventana,
            timeout=float(cfg_radar.get("timeout_segundos", 15)),
            max_items=int(cfg_radar.get("max_items_por_fuente", 40)),
            obtener=obtener,
        )
        items = [i for r in resultados for i in r.items]
        errores = [{"fuente": r.fuente["nombre"], "error": r.error} for r in resultados if not r.ok]

        if carpeta_redes is not None:
            items_redes, errores_redes = redes.leer_carpeta(
                carpeta_redes, ahora=ahora, ventana_dias=ventana, incluir_ejemplo=incluir_ejemplo
            )
            items.extend(items_redes)
            errores.extend({"fuente": "redes", "error": e} for e in errores_redes)

        urls_vistas, titulos_vistos = salida.vistos(conn, ahora_iso(ahora - timedelta(days=ventana)))
        nuevos, rep_url, rep_titulo = dedup.deduplicar(
            items,
            umbral=float(cfg_radar.get("umbral_titulo", 0.85)),
            urls_vistas=urls_vistas,
            titulos_vistos=titulos_vistos,
        )
        nuevos = puntuar.puntuar(nuevos, config.get("palabras_clave", []))

        todas_fuentes = {f["url"]: f for f in fuentes}
        for item in nuevos:
            todas_fuentes.setdefault(item["fuente"]["url"], item["fuente"])
        fuente_ids = salida.guardar_fuentes(conn, list(todas_fuentes.values()), ahora_s, AUTOR)
        guardados = salida.guardar_items(conn, nuevos, fuente_ids, corrida_id, ahora_s, AUTOR)

        datos_corrida = {
            "id": corrida_id,
            "fuentes_total": len(resultados),
            "fuentes_ok": sum(1 for r in resultados if r.ok),
            "fuentes_error": sum(1 for r in resultados if not r.ok),
            "items_leidos": len(items),
            "items_nuevos": guardados,
            "repetidos_url": rep_url,
            "repetidos_titulo": rep_titulo,
            "errores": errores,
        }
        salida.cerrar_corrida(conn, corrida_id, datos_corrida, ahora_s, AUTOR)

        radar = salida.armar_radar(conn, ahora, cfg_radar, AUTOR)
        tendencias = salida.calcular_tendencias(
            conn, ahora, config.get("tendencias", {}), config.get("palabras_clave", []), AUTOR
        )
    finally:
        conn.close()

    if ruta_json is not None:
        salida.escribir_json(ruta_json, ahora=ahora, corrida=datos_corrida, radar=radar, tendencias=tendencias)
    return {"corrida": datos_corrida, "radar": radar, "tendencias": tendencias}


def _imprimir(resultado: dict, ruta_db: Path, ruta_json: Path | None) -> None:
    c = resultado["corrida"]
    print(f"Fuentes: {c['fuentes_ok']} de {c['fuentes_total']} respondieron, {c['fuentes_error']} con error")
    for e in c["errores"]:
        print(f"  - {e['fuente']}: {e['error']}")
    print(
        f"Titulares: {c['items_leidos']} leidos, {c['items_nuevos']} nuevos,"
        f" {c['repetidos_url']} repetidos por URL, {c['repetidos_titulo']} por titulo"
    )
    print(f"Radar del dia: {len(resultado['radar'])} titulares")
    for i in resultado["radar"][:5]:
        print(f"  [{i['puntos']:>2}] {i['titular']} ({i['fuente']})")
    terminos = resultado["tendencias"]["terminos"]
    print("Tendencias de la semana: " + (", ".join(t["termino"] for t in terminos[:8]) or "ninguna todavia"))
    print(f"Base: {ruta_db}")
    if ruta_json:
        print(f"JSON: {ruta_json}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="python -m recolector", description="AI news radar collector (no AI calls).")
    p.add_argument("--demo", action="store_true", help="offline run with invented sample data")
    p.add_argument("--sin-feeds", action="store_true", help="skip RSS/Atom sources, read only entradas/")
    p.add_argument("--db", type=Path, help="SQLite file (default data/ai_news_radar.db)")
    p.add_argument("--json", type=Path, help="where to write the radar JSON")
    p.add_argument("--ahora", help="fixed UTC time, e.g. 2026-11-30T12:00:00Z")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR, format="%(levelname)s %(message)s")

    config = cargar_config(RAIZ / "config.yaml")
    carpeta_redes = RAIZ / config.get("redes", {}).get("carpeta", "entradas")

    if args.demo:
        ahora = leer_iso(args.ahora or DEMO_AHORA)
        fuentes = descarga.cargar_fuentes(DEMO_FUENTES, DEMO_ESTADO)
        obtener = obtener_desde_fixtures(fuentes, DEMO_FEEDS)
        ruta_db = args.db or DEMO_DB
        if ruta_db.exists() and args.db is None:
            ruta_db.unlink()
        ruta_json = args.json or DEMO_JSON
        incluir_ejemplo = True
    else:
        ahora = leer_iso(args.ahora) if args.ahora else datetime.now(timezone.utc)
        fuentes = descarga.cargar_fuentes(RAIZ / "fuentes.yaml", RAIZ / "datos" / "fuentes_estado.json")
        obtener = descarga.obtener_http
        ruta_db = args.db or (RAIZ / "data" / "ai_news_radar.db")
        ruta_json = args.json or (RAIZ / "data" / "salida" / f"radar_{ahora_iso(ahora)[:10]}.json")
        incluir_ejemplo = bool(config.get("redes", {}).get("incluir_ejemplo", False))

    if args.sin_feeds:
        fuentes = []

    resultado = correr(
        config=config,
        fuentes=fuentes,
        ruta_db=ruta_db,
        ahora=ahora,
        obtener=obtener,
        carpeta_redes=carpeta_redes,
        incluir_ejemplo=incluir_ejemplo,
        ruta_json=ruta_json,
    )
    _imprimir(resultado, Path(ruta_db), Path(ruta_json) if ruta_json else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
