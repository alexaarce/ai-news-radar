"""Reads what the collector stored and turns it into the model input.

Each candidate gets a short reference (i1, i2...). The model only sees those references and the URLs;
the lint later checks that every reference and link in the answer came from this input.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta

from base.migraciones import ahora_iso

SISTEMA = """You write a short weekly recap of AI news for a general audience.
You receive a JSON list of headlines, each with a reference like "i3", a URL and a source,
plus the terms that repeated most during the week.

Write between {minimo} and {maximo} trend cards. Rules:
- Use only the headlines given. Do not add facts, numbers, names or links that are not in them.
- Every card cites at least one reference in "evidencias" and their URLs in "enlaces".
- Use only references and URLs that appear in the input.
- No emojis. Plain, neutral English. No opinions or predictions.
- Answer only with JSON, no text before or after, in this shape:
{{"tarjetas": [{{"titulo": "...", "resumen": "...", "evidencias": ["i1"], "enlaces": ["https://..."]}}]}}"""

MAX_RESUMEN_ITEM = 300


def leer_entrada(conn: sqlite3.Connection, ahora: datetime, ia: dict) -> dict:
    semana_fin = ahora_iso(ahora)[:10]
    semana_inicio = ahora_iso(ahora - timedelta(days=6))[:10]
    filas = conn.execute(
        "SELECT i.id, i.titular, i.url, i.resumen, i.plataforma, i.publicado_en, i.puntos, f.nombre AS fuente"
        " FROM items i JOIN fuentes f ON f.id = i.fuente_id"
        " WHERE i.borrado_en IS NULL AND i.puntos >= ? AND COALESCE(i.publicado_en, i.creado_en) >= ?"
        " ORDER BY i.puntos DESC, COALESCE(i.publicado_en, i.creado_en) DESC, i.titular LIMIT ?",
        (int(ia.get("puntos_minimos", 1)), semana_inicio + "T00:00:00Z", int(ia.get("max_candidatas", 30))),
    ).fetchall()
    items = []
    for n, f in enumerate(filas, start=1):
        resumen = (f["resumen"] or "")[:MAX_RESUMEN_ITEM]
        items.append(
            {
                "ref": f"i{n}",
                "id": f["id"],
                "titular": f["titular"],
                "url": f["url"],
                "resumen": resumen,
                "fuente": f["fuente"],
                "plataforma": f["plataforma"],
                "publicado_en": f["publicado_en"],
                "puntos": f["puntos"],
            }
        )
    tendencias = [
        {"termino": t["termino"], "menciones": t["menciones"], "fuentes_distintas": t["fuentes_distintas"]}
        for t in conn.execute(
            "SELECT termino, menciones, fuentes_distintas FROM tendencias"
            " WHERE borrado_en IS NULL AND semana_fin = ? ORDER BY fuentes_distintas DESC, menciones DESC, termino",
            (semana_fin,),
        )
    ]
    return {"semana_inicio": semana_inicio, "semana_fin": semana_fin, "items": items, "tendencias": tendencias}


def construir_prompt(entrada: dict, ia: dict) -> tuple[str, str]:
    sistema = SISTEMA.format(minimo=int(ia.get("tarjetas_min", 3)), maximo=int(ia.get("tarjetas_max", 5)))
    datos = {
        "semana": {"inicio": entrada["semana_inicio"], "fin": entrada["semana_fin"]},
        "tendencias": entrada["tendencias"],
        "titulares": [
            {k: item[k] for k in ("ref", "titular", "url", "fuente", "plataforma", "publicado_en", "resumen")}
            for item in entrada["items"]
        ],
    }
    return sistema, json.dumps(datos, ensure_ascii=False, indent=1)


def extraer_json(texto: str):
    """Parses the model answer; accepts a ```json fenced block or stray text around one object."""
    texto = (texto or "").strip()
    cerco = re.search(r"```(?:json)?\s*(.*?)```", texto, re.DOTALL)
    if cerco:
        texto = cerco.group(1).strip()
    try:
        return json.loads(texto)
    except ValueError:
        inicio, fin = texto.find("{"), texto.rfind("}")
        if inicio != -1 and fin > inicio:
            return json.loads(texto[inicio : fin + 1])
        raise
