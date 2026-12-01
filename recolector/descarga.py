"""Downloads the approved RSS/Atom sources with a time limit.

A source that fails is recorded with its error and the run goes on.
"""
from __future__ import annotations

import calendar
import html
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import feedparser
import requests
from ruamel.yaml import YAML

AGENTE = "ai-news-radar/0.1"
TIPOS_FEED = {"rss", "atom"}
MAX_RESUMEN = 500

log = logging.getLogger(__name__)

Obtener = Callable[[str, float], bytes]


@dataclass
class ResultadoFuente:
    fuente: dict
    items: list[dict] = field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def cargar_fuentes(ruta_fuentes: str | Path, ruta_estado: str | Path) -> list[dict]:
    """Sources from the YAML file that are RSS/Atom and marked "aprobada" in the status file."""
    datos = YAML(typ="safe").load(Path(ruta_fuentes).read_text(encoding="utf-8")) or {}
    ruta_estado = Path(ruta_estado)
    estado = json.loads(ruta_estado.read_text(encoding="utf-8")) if ruta_estado.exists() else {}
    aprobadas = {f.get("url") for f in estado.get("fuentes", []) if f.get("estado") == "aprobada"}
    fuentes = []
    for f in datos.get("fuentes") or []:
        if f.get("url") in aprobadas and f.get("tipo") in TIPOS_FEED:
            fuentes.append({**f, "estado": "aprobada"})
    return fuentes


def obtener_http(url: str, timeout: float) -> bytes:
    respuesta = requests.get(url, timeout=timeout, headers={"User-Agent": AGENTE})
    respuesta.raise_for_status()
    return respuesta.content


def limpiar_texto(texto: str | None, maximo: int | None = None) -> str:
    texto = re.sub(r"<[^>]+>", " ", texto or "")
    texto = re.sub(r"\s+", " ", html.unescape(texto)).strip()
    if maximo and len(texto) > maximo:
        texto = texto[: maximo - 1].rstrip() + "…"
    return texto


def _fecha(entrada) -> datetime | None:
    for clave in ("published_parsed", "updated_parsed"):
        t = entrada.get(clave)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
    return None


def descargar_fuente(
    fuente: dict,
    *,
    ahora: datetime,
    ventana_dias: int,
    timeout: float,
    max_items: int,
    obtener: Obtener = obtener_http,
) -> ResultadoFuente:
    try:
        contenido = obtener(fuente["url"], timeout)
        feed = feedparser.parse(contenido)
        if not feed.entries and feed.bozo:
            raise ValueError(f"feed no válido ({type(feed.bozo_exception).__name__})")
    except Exception as e:  # noqa: BLE001 - one failing source must not stop the run
        error = f"{type(e).__name__}: {e}"[:300]
        log.warning("Fuente %s falló: %s", fuente.get("nombre"), error)
        return ResultadoFuente(fuente, error=error)

    limite = ahora - timedelta(days=ventana_dias)
    items = []
    for entrada in feed.entries[:max_items]:
        titular = limpiar_texto(entrada.get("title"), 500)
        url = (entrada.get("link") or "").strip()
        if not titular or not url.startswith(("http://", "https://")):
            continue
        publicado = _fecha(entrada)
        if publicado and publicado < limite:
            continue
        resumen = limpiar_texto(entrada.get("summary") or entrada.get("description"), MAX_RESUMEN)
        items.append(
            {
                "titular": titular,
                "url": url,
                "resumen": resumen,
                "publicado_en": publicado,
                "mirada": fuente.get("mirada", "ia"),
                "plataforma": fuente.get("plataforma", "web"),
                "origen": "feed",
                "fuente": fuente,
            }
        )
    return ResultadoFuente(fuente, items)


def descargar_todas(fuentes: list[dict], **opciones) -> list[ResultadoFuente]:
    return [descargar_fuente(f, **opciones) for f in fuentes]
