"""Scores headlines with the keywords in config.yaml.

A keyword found in the title adds twice its weight; found only in the summary, its weight once.
Matching ignores case and accents and works on whole words.
"""
from __future__ import annotations

import re

from recolector.dedup import normalizar_texto


def compilar(palabras_clave: list[dict]) -> list[tuple[re.Pattern, int, str]]:
    reglas = []
    for grupo in palabras_clave or []:
        peso = int(grupo.get("peso", 1))
        for palabra in grupo.get("palabras") or []:
            limpia = normalizar_texto(str(palabra))
            if limpia:
                patron = re.compile(r"(?<![a-z0-9])" + re.escape(limpia) + r"(?![a-z0-9])")
                reglas.append((patron, peso, limpia))
    return reglas


def puntuar_item(item: dict, reglas) -> tuple[int, list[str]]:
    titulo = normalizar_texto(item.get("titular", ""))
    resumen = normalizar_texto(item.get("resumen", ""))
    puntos, coincidencias = 0, []
    for patron, peso, palabra in reglas:
        if patron.search(titulo):
            puntos += 2 * peso
            coincidencias.append(palabra)
        elif patron.search(resumen):
            puntos += peso
            coincidencias.append(palabra)
    return puntos, coincidencias


def puntuar(items: list[dict], palabras_clave: list[dict]) -> list[dict]:
    """Adds "puntos" and "coincidencias" to each item. Returns them sorted by score, highest first."""
    reglas = compilar(palabras_clave)
    for item in items:
        item["puntos"], item["coincidencias"] = puntuar_item(item, reglas)
    return sorted(items, key=lambda i: i["puntos"], reverse=True)
