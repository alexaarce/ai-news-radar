"""One interface for every model provider.

    proveedor = crear_proveedor(config)
    respuesta = proveedor.preguntar(paso, sistema, usuario, modelo)

Providers, picked by LLM_PROVEEDOR or by ia.proveedor in config.yaml:
- simulado (default): reads canned answers from fixture files. Never touches the network.
- claude_cli: runs "claude -p" with no tools. If the CLI starts with any tool, it is stopped.
- openai: any OpenAI-compatible chat API. LLM_BASE_URL and LLM_API_KEY come only from the environment.
  With LLM_BASE_URL=http://127.0.0.1:11434/v1 it talks to a local Ollama.
- manual: writes <paso>.prompt.txt and waits for someone to drop <paso>.respuesta.txt.

The rest of the analysis only sees Proveedor and Respuesta, so switching provider changes nothing else.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping, Protocol, runtime_checkable
from urllib.parse import urlsplit

import requests

RAIZ = Path(__file__).resolve().parent.parent
PROVEEDOR_POR_DEFECTO = "simulado"
_PASO = re.compile(r"^[a-z0-9_]{1,40}$")


class ErrorProveedor(Exception):
    """The provider could not give an answer. The message never includes keys."""


@dataclass
class Respuesta:
    texto: str
    modelo: str
    tokens_entrada: int | None = None
    tokens_salida: int | None = None
    coste_usd: float | None = None


@runtime_checkable
class Proveedor(Protocol):
    nombre: str

    def preguntar(self, paso: str, sistema: str, usuario: str, modelo: str | None) -> Respuesta: ...


def _validar_paso(paso: str) -> str:
    if not _PASO.match(paso):
        raise ValueError(f"paso no válido: {paso!r}")
    return paso


# --- simulado ---------------------------------------------------------------------------------


class ProveedorSimulado:
    """Answers with the text of <carpeta>/<paso>.txt. No network, no keys."""

    nombre = "simulado"

    def __init__(self, carpeta: str | Path):
        self.carpeta = Path(carpeta)

    def preguntar(self, paso, sistema, usuario, modelo):
        ruta = self.carpeta / f"{_validar_paso(paso)}.txt"
        if not ruta.exists():
            raise ErrorProveedor(f"no hay respuesta simulada para el paso {paso!r}")
        texto = ruta.read_text(encoding="utf-8")
        return Respuesta(texto=texto, modelo=modelo or "simulado", tokens_entrada=None, tokens_salida=None, coste_usd=0.0)


# --- manual -----------------------------------------------------------------------------------


class ProveedorManual:
    """Writes the prompt to a file and reads the answer someone else writes next to it."""

    nombre = "manual"

    def __init__(self, carpeta: str | Path, espera_segundos: float = 0, intervalo: float = 2.0):
        self.carpeta = Path(carpeta)
        self.espera_segundos = float(espera_segundos)
        self.intervalo = intervalo

    def preguntar(self, paso, sistema, usuario, modelo):
        paso = _validar_paso(paso)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        prompt = self.carpeta / f"{paso}.prompt.txt"
        respuesta = self.carpeta / f"{paso}.respuesta.txt"
        prompt.write_text(f"=== SYSTEM ===\n{sistema}\n\n=== USER ===\n{usuario}\n", encoding="utf-8")
        limite = time.monotonic() + self.espera_segundos
        while not respuesta.exists():
            if time.monotonic() >= limite:
                raise ErrorProveedor(f"sin respuesta manual: escribe {respuesta.name} junto a {prompt.name}")
            time.sleep(self.intervalo)
        texto = respuesta.read_text(encoding="utf-8")
        respuesta.unlink()
        return Respuesta(texto=texto, modelo=modelo or "manual")


# --- openai-compatible ------------------------------------------------------------------------


def _es_local(url: str) -> bool:
    return (urlsplit(url).hostname or "") in {"127.0.0.1", "localhost", "::1"}


class ProveedorOpenAI:
    """Any OpenAI-compatible /chat/completions endpoint (OpenAI, Ollama, LM Studio, vLLM...)."""

    nombre = "openai"
    BASE_POR_DEFECTO = "https://api.openai.com/v1"

    def __init__(self, entorno: Mapping[str, str], timeout: float = 120, sesion=None):
        self.base_url = (entorno.get("LLM_BASE_URL") or self.BASE_POR_DEFECTO).rstrip("/")
        self._clave = entorno.get("LLM_API_KEY") or ""
        if not self._clave and not _es_local(self.base_url):
            raise ErrorProveedor("falta LLM_API_KEY en el entorno para un servidor que no es local")
        self.timeout = timeout
        self.sesion = sesion or requests.Session()

    def __repr__(self):  # never show the key
        return f"ProveedorOpenAI(base_url={self.base_url!r})"

    def preguntar(self, paso, sistema, usuario, modelo):
        _validar_paso(paso)
        if not modelo:
            raise ErrorProveedor("falta el modelo: usa LLM_MODELO o ia.modelo")
        cabeceras = {"Content-Type": "application/json"}
        if self._clave:
            cabeceras["Authorization"] = f"Bearer {self._clave}"
        cuerpo = {
            "model": modelo,
            "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
            "temperature": 0.2,
        }
        try:
            r = self.sesion.post(f"{self.base_url}/chat/completions", json=cuerpo, headers=cabeceras, timeout=self.timeout)
        except requests.RequestException as e:
            raise ErrorProveedor(f"no se pudo llamar al proveedor ({type(e).__name__})") from None
        if r.status_code != 200:
            raise ErrorProveedor(f"el proveedor respondió {r.status_code}")
        try:
            datos = r.json()
            texto = datos["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ErrorProveedor("respuesta del proveedor sin el formato esperado") from None
        uso = datos.get("usage") or {}
        return Respuesta(
            texto=texto or "",
            modelo=datos.get("model") or modelo,
            tokens_entrada=uso.get("prompt_tokens"),
            tokens_salida=uso.get("completion_tokens"),
        )


# --- claude -p ---------------------------------------------------------------------------------

Lanzar = Callable[[list[str], str, float], Iterable[str]]


def lanzar_proceso(args: list[str], entrada: str, timeout: float) -> Iterable[str]:
    """Runs the CLI and yields its stdout lines. Closing the generator kills the process."""
    ejecutable = shutil.which(args[0])
    if not ejecutable:
        raise ErrorProveedor(f"no se encontró {args[0]!r} en el PATH")
    proc = subprocess.Popen(
        [ejecutable, *args[1:]],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )
    limite = time.monotonic() + timeout
    try:
        proc.stdin.write(entrada)
        proc.stdin.close()
        for linea in proc.stdout:
            if time.monotonic() > limite:
                raise ErrorProveedor("claude -p tardó demasiado")
            yield linea
        proc.wait(timeout=max(1.0, limite - time.monotonic()))
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


class ProveedorClaudeCli:
    """Runs "claude -p" with every tool turned off and reads its stream-json output.

    The first event lists the tools the session started with. If that list is not empty,
    the process is stopped before the model does anything.
    """

    nombre = "claude_cli"

    def __init__(self, timeout: float = 120, lanzar: Lanzar = lanzar_proceso, ejecutable: str = "claude"):
        self.timeout = timeout
        self.lanzar = lanzar
        self.ejecutable = ejecutable

    def argumentos(self, sistema: str, modelo: str | None) -> list[str]:
        args = [
            self.ejecutable, "-p",
            "--output-format", "stream-json", "--verbose",
            "--tools", "",
            "--strict-mcp-config",
            "--system-prompt", sistema,
        ]
        if modelo:
            args += ["--model", modelo]
        return args

    def preguntar(self, paso, sistema, usuario, modelo):
        _validar_paso(paso)
        lineas = self.lanzar(self.argumentos(sistema, modelo), usuario, self.timeout)
        resultado = None
        try:
            for linea in lineas:
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    evento = json.loads(linea)
                except ValueError:
                    continue
                if evento.get("type") == "system" and evento.get("subtype") == "init":
                    herramientas = list(evento.get("tools") or []) + list(evento.get("mcp_servers") or [])
                    if herramientas:
                        raise ErrorProveedor("claude -p arrancó con herramientas; se paró")
                elif evento.get("type") == "result":
                    resultado = evento
                    break
        finally:
            cerrar = getattr(lineas, "close", None)
            if cerrar:
                cerrar()
        if not resultado or resultado.get("is_error") or resultado.get("subtype") not in (None, "success"):
            raise ErrorProveedor("claude -p no devolvió un resultado válido")
        uso = resultado.get("usage") or {}
        return Respuesta(
            texto=resultado.get("result") or "",
            modelo=modelo or resultado.get("model") or "claude_cli",
            tokens_entrada=uso.get("input_tokens"),
            tokens_salida=uso.get("output_tokens"),
            coste_usd=resultado.get("total_cost_usd"),
        )


# --- selección ---------------------------------------------------------------------------------

PROVEEDORES = ("simulado", "claude_cli", "openai", "manual")


def nombre_proveedor(config: dict, entorno: Mapping[str, str]) -> str:
    nombre = (entorno.get("LLM_PROVEEDOR") or (config.get("ia") or {}).get("proveedor") or PROVEEDOR_POR_DEFECTO)
    nombre = str(nombre).strip().lower()
    if nombre not in PROVEEDORES:
        raise ErrorProveedor(f"proveedor desconocido: {nombre!r}; usa uno de {', '.join(PROVEEDORES)}")
    return nombre


def modelo_configurado(config: dict, entorno: Mapping[str, str]) -> str | None:
    return entorno.get("LLM_MODELO") or (config.get("ia") or {}).get("modelo") or None


def crear_proveedor(config: dict, entorno: Mapping[str, str] | None = None, raiz: Path = RAIZ, **extra) -> Proveedor:
    entorno = os.environ if entorno is None else entorno
    ia = config.get("ia") or {}
    timeout = float(ia.get("timeout_segundos", 120))
    nombre = nombre_proveedor(config, entorno)
    if nombre == "simulado":
        carpeta = extra.get("carpeta_simulado") or raiz / (ia.get("simulado") or {}).get("carpeta", "tests/fixtures/ia")
        return ProveedorSimulado(carpeta)
    if nombre == "manual":
        manual = ia.get("manual") or {}
        return ProveedorManual(raiz / manual.get("carpeta", "data/manual"), manual.get("espera_segundos", 0))
    if nombre == "openai":
        return ProveedorOpenAI(entorno, timeout=timeout, sesion=extra.get("sesion"))
    return ProveedorClaudeCli(timeout=timeout, lanzar=extra.get("lanzar") or lanzar_proceso)


def cargar_env(ruta: str | Path = RAIZ / ".env", entorno: dict | None = None) -> None:
    """Loads KEY=value lines from .env into the environment without overriding what is already set."""
    entorno = os.environ if entorno is None else entorno
    ruta = Path(ruta)
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        clave, valor = clave.strip(), valor.strip().strip('"').strip("'")
        if clave and valor and clave not in entorno:
            entorno[clave] = valor
