"""Writes the run to SQLite: sources, items, the daily radar and the weekly trends.

Also writes a JSON file with the radar and the trends, the shape the step-2 interface will read.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from base.migraciones import ahora_iso, nuevo_id
from recolector.dedup import normalizar_texto
from recolector.puntuar import compilar

FORMATO_JSON = "ai_news_radar.radar.v1"

PALABRAS_VACIAS = set(
    """
    a about after all also an and any are as at be been but by can could did do does for from
    get gets has have how if in into is it its just more most new not now of on one or our out
    over says should so than that the their them then there these they this to up us use using
    was we what when which who why will with you your yours vs via
    al algo como con de del el en es esta este la las lo los mas mi nos para pero por que se
    sin sobre su sus un una uno unos y ya nuevo nueva nuevos nuevas
    """.split()
)


def _comunes(ahora_s: str, autor: str) -> dict:
    return {
        "creado_en": ahora_s,
        "creado_por": autor,
        "actualizado_en": ahora_s,
        "actualizado_por": autor,
    }


def guardar_fuentes(conn: sqlite3.Connection, fuentes: list[dict], ahora_s: str, autor: str) -> dict[str, str]:
    """Inserts or updates each source by URL. Returns {url: id}."""
    ids = {}
    for f in fuentes:
        fila = conn.execute("SELECT id FROM fuentes WHERE url = ?", (f["url"],)).fetchone()
        valores = {
            "nombre": f["nombre"],
            "tipo": f["tipo"],
            "angulo": f.get("angulo"),
            "categoria": f.get("categoria"),
            "idioma": f.get("idioma"),
            "pais": f.get("pais"),
            "mirada": f.get("mirada", "ia"),
            "plataforma": f.get("plataforma", "web"),
            "estado": f.get("estado", "aprobada"),
        }
        if fila:
            conn.execute(
                "UPDATE fuentes SET nombre=:nombre, tipo=:tipo, angulo=:angulo, categoria=:categoria,"
                " idioma=:idioma, pais=:pais, mirada=:mirada, plataforma=:plataforma, estado=:estado,"
                " actualizado_en=:ahora, actualizado_por=:autor, borrado_en=NULL WHERE id=:id",
                {**valores, "ahora": ahora_s, "autor": autor, "id": fila["id"]},
            )
            ids[f["url"]] = fila["id"]
        else:
            nuevo = nuevo_id()
            conn.execute(
                "INSERT INTO fuentes (id, nombre, url, tipo, angulo, categoria, idioma, pais, mirada,"
                " plataforma, estado, creado_en, creado_por, actualizado_en, actualizado_por)"
                " VALUES (:id, :nombre, :url, :tipo, :angulo, :categoria, :idioma, :pais, :mirada,"
                " :plataforma, :estado, :creado_en, :creado_por, :actualizado_en, :actualizado_por)",
                {**valores, "id": nuevo, "url": f["url"], **_comunes(ahora_s, autor)},
            )
            ids[f["url"]] = nuevo
    return ids


def iniciar_corrida(conn: sqlite3.Connection, ahora_s: str, autor: str) -> str:
    corrida_id = nuevo_id()
    conn.execute(
        "INSERT INTO corridas (id, empezada_en, creado_en, creado_por, actualizado_en, actualizado_por)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (corrida_id, ahora_s, ahora_s, autor, ahora_s, autor),
    )
    conn.commit()
    return corrida_id


def cerrar_corrida(conn: sqlite3.Connection, corrida_id: str, datos: dict, ahora_s: str, autor: str) -> None:
    conn.execute(
        "UPDATE corridas SET terminada_en=:ahora, fuentes_total=:fuentes_total, fuentes_ok=:fuentes_ok,"
        " fuentes_error=:fuentes_error, items_leidos=:items_leidos, items_nuevos=:items_nuevos,"
        " repetidos_url=:repetidos_url, repetidos_titulo=:repetidos_titulo, errores=:errores,"
        " actualizado_en=:ahora, actualizado_por=:autor WHERE id=:id",
        {
            **{k: datos.get(k, 0) for k in (
                "fuentes_total", "fuentes_ok", "fuentes_error", "items_leidos",
                "items_nuevos", "repetidos_url", "repetidos_titulo",
            )},
            "errores": json.dumps(datos.get("errores", []), ensure_ascii=False),
            "ahora": ahora_s,
            "autor": autor,
            "id": corrida_id,
        },
    )
    conn.commit()


def vistos(conn: sqlite3.Connection, desde_s: str) -> tuple[set[str], list[str]]:
    """URLs already stored (all) and titles stored in the window, to dedup across runs."""
    urls = {r[0] for r in conn.execute("SELECT url_normalizada FROM items")}
    titulos = [
        r[0]
        for r in conn.execute(
            "SELECT i.titular FROM items i JOIN fuentes f ON f.id = i.fuente_id"
            " WHERE i.borrado_en IS NULL AND f.tipo <> 'json_redes' AND COALESCE(i.publicado_en, i.creado_en) >= ?",
            (desde_s,),
        )
    ]
    return urls, titulos


def guardar_items(
    conn: sqlite3.Connection,
    items: list[dict],
    fuente_ids: dict[str, str],
    corrida_id: str,
    ahora_s: str,
    autor: str,
) -> int:
    nuevos = 0
    for item in items:
        cursor = conn.execute(
            "INSERT INTO items (id, titular, url, url_normalizada, resumen, fuente_id, corrida_id, mirada,"
            " plataforma, publicado_en, puntos, coincidencias, creado_en, creado_por, actualizado_en,"
            " actualizado_por) VALUES (:id, :titular, :url, :url_normalizada, :resumen, :fuente_id,"
            " :corrida_id, :mirada, :plataforma, :publicado_en, :puntos, :coincidencias, :creado_en,"
            " :creado_por, :actualizado_en, :actualizado_por) ON CONFLICT (url_normalizada) DO NOTHING",
            {
                "id": nuevo_id(),
                "titular": item["titular"],
                "url": item["url"],
                "url_normalizada": item["url_normalizada"],
                "resumen": item.get("resumen") or None,
                "fuente_id": fuente_ids[item["fuente"]["url"]],
                "corrida_id": corrida_id,
                "mirada": item.get("mirada", "ia"),
                "plataforma": item.get("plataforma", "web"),
                "publicado_en": ahora_iso(item["publicado_en"]) if item.get("publicado_en") else None,
                "puntos": int(item.get("puntos", 0)),
                "coincidencias": json.dumps(item.get("coincidencias", []), ensure_ascii=False),
                **_comunes(ahora_s, autor),
            },
        )
        nuevos += cursor.rowcount
    conn.commit()
    return nuevos


def _fila_radar(fila: sqlite3.Row) -> dict:
    return {
        "id": fila["id"],
        "titular": fila["titular"],
        "url": fila["url"],
        "resumen": fila["resumen"],
        "fuente": fila["fuente_nombre"],
        "plataforma": fila["plataforma"],
        "mirada": fila["mirada"],
        "publicado_en": fila["publicado_en"],
        "puntos": fila["puntos"],
        "coincidencias": json.loads(fila["coincidencias"]),
    }


def armar_radar(conn: sqlite3.Connection, ahora: datetime, cfg: dict, autor: str) -> list[dict]:
    """Picks the best headlines of the last hours, with a cap per source, and marks them with today's date."""
    ahora_s = ahora_iso(ahora)
    hoy = ahora_s[:10]
    desde_s = ahora_iso(ahora - timedelta(hours=int(cfg.get("horas_radar", 36))))
    conn.execute(
        "UPDATE items SET radar_fecha=NULL, actualizado_en=?, actualizado_por=? WHERE radar_fecha=?",
        (ahora_s, autor, hoy),
    )
    candidatos = conn.execute(
        "SELECT i.*, f.nombre AS fuente_nombre FROM items i JOIN fuentes f ON f.id = i.fuente_id"
        " WHERE i.borrado_en IS NULL AND COALESCE(i.publicado_en, i.creado_en) >= ? AND i.puntos >= ?"
        " ORDER BY i.puntos DESC, COALESCE(i.publicado_en, i.creado_en) DESC, i.titular",
        (desde_s, int(cfg.get("puntos_minimos", 1))),
    ).fetchall()
    por_fuente: dict[str, int] = defaultdict(int)
    elegidos = []
    for fila in candidatos:
        if por_fuente[fila["fuente_id"]] >= int(cfg.get("max_por_fuente", 4)):
            continue
        por_fuente[fila["fuente_id"]] += 1
        elegidos.append(fila)
        if len(elegidos) >= int(cfg.get("max_items_radar", 25)):
            break
    conn.executemany(
        "UPDATE items SET radar_fecha=?, actualizado_en=?, actualizado_por=? WHERE id=?",
        [(hoy, ahora_s, autor, f["id"]) for f in elegidos],
    )
    conn.commit()
    return [_fila_radar(f) for f in elegidos]


def calcular_tendencias(
    conn: sqlite3.Connection,
    ahora: datetime,
    cfg: dict,
    palabras_clave: list[dict],
    autor: str,
) -> dict:
    """Weekly recap without AI: terms that show up in several headlines from several sources."""
    ahora_s = ahora_iso(ahora)
    semana_fin = ahora_s[:10]
    semana_inicio = ahora_iso(ahora - timedelta(days=6))[:10]
    desde_s = semana_inicio + "T00:00:00Z"
    pesos = {palabra: peso for _, peso, palabra in compilar(palabras_clave)}
    peso_minimo = int(cfg.get("peso_minimo", 2))

    menciones: dict[str, set[str]] = defaultdict(set)
    fuentes: dict[str, set[str]] = defaultdict(set)
    origen: dict[str, str] = {}
    ejemplo: dict[str, tuple[int, str]] = {}
    filas = conn.execute(
        "SELECT id, titular, fuente_id, puntos, coincidencias FROM items"
        " WHERE borrado_en IS NULL AND COALESCE(publicado_en, creado_en) >= ?",
        (desde_s,),
    ).fetchall()
    for fila in filas:
        terminos = {}
        for palabra in json.loads(fila["coincidencias"]):
            if pesos.get(palabra, 0) >= peso_minimo:
                terminos[palabra] = "palabra_clave"
        cubiertos = {p for palabra in json.loads(fila["coincidencias"]) for p in palabra.split()}
        for token in normalizar_texto(fila["titular"]).split():
            if token in cubiertos:
                continue
            if len(token) >= 4 and not token.isdigit() and token not in PALABRAS_VACIAS and token not in pesos:
                terminos.setdefault(token, "frecuente")
        for termino, tipo in terminos.items():
            menciones[termino].add(fila["id"])
            fuentes[termino].add(fila["fuente_id"])
            origen.setdefault(termino, tipo)
            if termino not in ejemplo or fila["puntos"] > ejemplo[termino][0]:
                ejemplo[termino] = (fila["puntos"], fila["id"])

    terminos = [
        t for t in menciones
        if len(menciones[t]) >= int(cfg.get("min_menciones", 2)) and len(fuentes[t]) >= int(cfg.get("min_fuentes", 2))
    ]
    terminos.sort(key=lambda t: (-len(fuentes[t]), -len(menciones[t]), origen[t] != "palabra_clave", t))
    terminos = terminos[: int(cfg.get("max_terminos", 15))]

    for t in terminos:
        conn.execute(
            "INSERT INTO tendencias (id, semana_inicio, semana_fin, termino, origen, menciones, fuentes_distintas,"
            " ejemplo_item_id, creado_en, creado_por, actualizado_en, actualizado_por)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (semana_fin, termino) DO UPDATE SET semana_inicio=excluded.semana_inicio,"
            " origen=excluded.origen, menciones=excluded.menciones, fuentes_distintas=excluded.fuentes_distintas,"
            " ejemplo_item_id=excluded.ejemplo_item_id, actualizado_en=excluded.actualizado_en,"
            " actualizado_por=excluded.actualizado_por, borrado_en=NULL",
            (
                nuevo_id(), semana_inicio, semana_fin, t, origen[t], len(menciones[t]), len(fuentes[t]),
                ejemplo[t][1], ahora_s, autor, ahora_s, autor,
            ),
        )
    marcadores = ",".join("?" * len(terminos))
    conn.execute(
        "UPDATE tendencias SET borrado_en=?, actualizado_en=?, actualizado_por=?"
        f" WHERE semana_fin=? AND borrado_en IS NULL AND termino NOT IN ({marcadores or 'NULL'})",
        (ahora_s, ahora_s, autor, semana_fin, *terminos),
    )
    conn.commit()
    return {
        "semana_inicio": semana_inicio,
        "semana_fin": semana_fin,
        "terminos": [
            {
                "termino": t,
                "origen": origen[t],
                "menciones": len(menciones[t]),
                "fuentes_distintas": len(fuentes[t]),
                "ejemplo_item_id": ejemplo[t][1],
            }
            for t in terminos
        ],
    }


def escribir_json(ruta: str | Path, *, ahora: datetime, corrida: dict, radar: list[dict], tendencias: dict) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    datos = {
        "formato": FORMATO_JSON,
        "generado_en": ahora_iso(ahora),
        "fecha": ahora_iso(ahora)[:10],
        "corrida": corrida,
        "radar": radar,
        "tendencias": tendencias,
    }
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return ruta
