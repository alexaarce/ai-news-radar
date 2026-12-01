"""Reads social posts exported as JSON in entradas/ and turns them into items.

No Meta or X APIs: only files someone dropped in the folder.

Minimal format (a bare list of posts is also accepted):
{
  "formato": "ai_news_radar.redes.v1",
  "publicaciones": [
    {"plataforma": "x", "cuenta": "openai", "url": "https://...", "texto": "...",
     "publicado_en": "2026-11-30T09:00:00Z"}
  ]
}
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from recolector.descarga import limpiar_texto

PERFILES = {
    "x": "https://x.com/{cuenta}",
    "instagram": "https://www.instagram.com/{cuenta}/",
    "tiktok": "https://www.tiktok.com/@{cuenta}",
}
MAX_TITULAR = 140
CARPETA_EJEMPLO = "ejemplo"


def _fecha(texto) -> datetime | None:
    if not texto:
        return None
    m = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    if m.tzinfo is None:
        m = m.replace(tzinfo=timezone.utc)
    return m.astimezone(timezone.utc)


def fuente_de_cuenta(plataforma: str, cuenta: str) -> dict:
    return {
        "nombre": f"@{cuenta} ({plataforma})",
        "url": PERFILES[plataforma].format(cuenta=cuenta),
        "tipo": "json_redes",
        "mirada": "ia",
        "plataforma": plataforma,
        "estado": "aprobada",
    }


def a_item(fila: dict) -> dict:
    plataforma = str(fila.get("plataforma", "")).lower().strip()
    if plataforma not in PERFILES:
        raise ValueError(f"plataforma desconocida: {plataforma!r}")
    cuenta = str(fila.get("cuenta", "")).lstrip("@").strip()
    if not cuenta:
        raise ValueError("falta la cuenta")
    url = str(fila.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("falta una url válida")
    texto_original = str(fila.get("texto") or "")
    texto = limpiar_texto(texto_original)
    if not texto:
        raise ValueError("falta el texto")
    primera_linea = limpiar_texto(texto_original.strip().splitlines()[0])
    return {
        "titular": limpiar_texto(primera_linea, MAX_TITULAR),
        "url": url,
        "resumen": limpiar_texto(texto, 500),
        "publicado_en": _fecha(fila.get("publicado_en")),
        "mirada": fila.get("mirada", "ia"),
        "plataforma": plataforma,
        "origen": "redes",
        "fuente": fuente_de_cuenta(plataforma, cuenta),
    }


def leer_archivo(ruta: str | Path) -> tuple[list[dict], list[str]]:
    """Returns (items, errores). A bad row is skipped and noted; the rest is read."""
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [], [f"{ruta.name}: no se pudo leer ({type(e).__name__})"]
    filas = datos.get("publicaciones", []) if isinstance(datos, dict) else datos
    if not isinstance(filas, list):
        return [], [f"{ruta.name}: formato no reconocido"]
    items, errores = [], []
    for n, fila in enumerate(filas, start=1):
        try:
            if not isinstance(fila, dict):
                raise ValueError("la fila no es un objeto")
            items.append(a_item(fila))
        except ValueError as e:
            errores.append(f"{ruta.name} fila {n}: {e}")
    return items, errores


def leer_carpeta(
    carpeta: str | Path,
    *,
    ahora: datetime,
    ventana_dias: int,
    incluir_ejemplo: bool = False,
) -> tuple[list[dict], list[str]]:
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return [], []
    limite = ahora - timedelta(days=ventana_dias)
    items, errores = [], []
    for ruta in sorted(carpeta.rglob("*.json")):
        relativa = ruta.relative_to(carpeta).parts
        if not incluir_ejemplo and len(relativa) > 1 and relativa[0] == CARPETA_EJEMPLO:
            continue
        nuevos, malos = leer_archivo(ruta)
        errores.extend(malos)
        items.extend(i for i in nuevos if i["publicado_en"] is None or i["publicado_en"] >= limite)
    return items, errores
