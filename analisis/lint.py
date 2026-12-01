"""Review of the model answer without AI. A card set with any error is rejected as a whole.

Checks:
- the answer is JSON with between tarjetas_min and tarjetas_max cards;
- every card has a title, a summary and at least one piece of evidence;
- every reference (i3) and every id (UUID) comes from the input;
- every link, in "enlaces" or inside the text, comes from the input;
- no emojis;
- every number in the text appears in the cited headlines (no unsupported figures).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from analisis.lectura import extraer_json

EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF\U0001F1E6-\U0001F1FF️‍←-⇿⌀-⏿]"
)
URL = re.compile(r"https?://[^\s\"'<>)\]]+")
REF = re.compile(r"\bi\d+\b")
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
MAX_TITULO = 120
MAX_RESUMEN = 800


@dataclass
class Revision:
    tarjetas: list[dict] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errores


def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def revisar(texto: str, entrada: dict, minimo: int = 3, maximo: int = 5) -> Revision:
    rev = Revision()
    try:
        datos = extraer_json(texto)
    except ValueError:
        rev.errores.append("la respuesta no es JSON")
        return rev
    tarjetas = datos.get("tarjetas") if isinstance(datos, dict) else None
    if not isinstance(tarjetas, list):
        rev.errores.append("falta la lista 'tarjetas'")
        return rev
    if not minimo <= len(tarjetas) <= maximo:
        rev.errores.append(f"hay {len(tarjetas)} tarjetas; se esperan de {minimo} a {maximo}")

    por_ref = {i["ref"]: i for i in entrada["items"]}
    ids = {i["id"].lower() for i in entrada["items"]}
    urls = {i["url"] for i in entrada["items"]}

    for n, t in enumerate(tarjetas, start=1):
        if not isinstance(t, dict):
            rev.errores.append(f"tarjeta {n}: no es un objeto")
            continue
        titulo, resumen = _texto(t.get("titulo")), _texto(t.get("resumen"))
        evidencias = t.get("evidencias") if isinstance(t.get("evidencias"), list) else []
        enlaces = t.get("enlaces") if isinstance(t.get("enlaces"), list) else []
        errores_antes = len(rev.errores)

        if not titulo or len(titulo) > MAX_TITULO:
            rev.errores.append(f"tarjeta {n}: título vacío o demasiado largo")
        if not resumen or len(resumen) > MAX_RESUMEN:
            rev.errores.append(f"tarjeta {n}: resumen vacío o demasiado largo")
        if not evidencias:
            rev.errores.append(f"tarjeta {n}: afirmación sin evidencia")

        for ref in evidencias:
            if ref not in por_ref:
                rev.errores.append(f"tarjeta {n}: id desconocido {str(ref)[:40]!r}")
        texto_libre = f"{titulo}\n{resumen}"
        for ref in REF.findall(texto_libre):
            if ref not in por_ref:
                rev.errores.append(f"tarjeta {n}: id desconocido {ref!r}")
        for uuid in UUID.findall(texto_libre):
            if uuid.lower() not in ids:
                rev.errores.append(f"tarjeta {n}: id desconocido {uuid!r}")

        for url in [*enlaces, *(u.rstrip(".,;:") for u in URL.findall(texto_libre))]:
            if url not in urls:
                rev.errores.append(f"tarjeta {n}: enlace que no viene de la entrada {str(url)[:80]!r}")

        if EMOJI.search(texto_libre):
            rev.errores.append(f"tarjeta {n}: contiene emojis")

        citados = [por_ref[r] for r in evidencias if r in por_ref]
        apoyo = " ".join(f"{i['titular']} {i['resumen']} {i['fuente']}" for i in citados)
        sin_refs = URL.sub(" ", REF.sub(" ", UUID.sub(" ", texto_libre)))
        for numero in NUMERO.findall(sin_refs):
            if numero not in apoyo:
                rev.errores.append(f"tarjeta {n}: cifra sin evidencia {numero!r}")

        if len(rev.errores) == errores_antes:
            rev.tarjetas.append(
                {
                    "titulo": titulo,
                    "resumen": resumen,
                    "evidencias": [
                        {"id": i["id"], "titular": i["titular"], "url": i["url"], "fuente": i["fuente"]} for i in citados
                    ],
                }
            )
    if rev.errores:
        rev.errores = list(dict.fromkeys(rev.errores))
        rev.tarjetas = []
    return rev
