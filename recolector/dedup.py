"""Removes duplicates: by URL (without tracking parameters) and by similar title."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

PREFIJOS_RASTREO = ("utm_", "mc_", "_hs", "pk_", "mtm_")
PARAMS_RASTREO = {
    "fbclid", "gclid", "dclid", "msclkid", "yclid", "igshid", "igsh", "si",
    "ref", "ref_src", "ref_url", "cmpid", "ocid", "mkt_tok", "spm", "share", "source",
}
MIN_PALABRAS_TITULO = 3


def normalizar_texto(texto: str) -> str:
    """Lowercase, no accents, only letters and digits separated by single spaces."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def normalizar_url(url: str) -> str:
    partes = urlsplit(url.strip())
    host = (partes.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if partes.port and partes.port not in (80, 443):
        host = f"{host}:{partes.port}"
    query = [
        (k, v)
        for k, v in parse_qsl(partes.query, keep_blank_values=True)
        if k.lower() not in PARAMS_RASTREO and not k.lower().startswith(PREFIJOS_RASTREO)
    ]
    ruta = partes.path.rstrip("/") or "/"
    return urlunsplit(("https", host, ruta, urlencode(sorted(query)), ""))


def titulos_parecidos(a: str, b: str, umbral: float) -> bool:
    a, b = normalizar_texto(a), normalizar_texto(b)
    if a == b:
        return True
    if min(len(a.split()), len(b.split())) < MIN_PALABRAS_TITULO:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= umbral


def deduplicar(
    items: list[dict],
    *,
    umbral: float,
    urls_vistas: set[str] | None = None,
    titulos_vistos: list[str] | None = None,
) -> tuple[list[dict], int, int]:
    """Returns (nuevos, repetidos_por_url, repetidos_por_titulo).

    The first item wins; items arrive in the order of fuentes.yaml.
    Social posts (origen "redes") are only compared by URL: short posts look alike too easily.
    """
    urls = set(urls_vistas or ())
    titulos = list(titulos_vistos or ())
    nuevos, por_url, por_titulo = [], 0, 0
    for item in items:
        clave = normalizar_url(item["url"])
        if clave in urls:
            por_url += 1
            continue
        if item.get("origen") != "redes":
            if any(titulos_parecidos(item["titular"], t, umbral) for t in titulos):
                por_titulo += 1
                continue
            titulos.append(item["titular"])
        urls.add(clave)
        nuevos.append({**item, "url_normalizada": clave})
    return nuevos, por_url, por_titulo
