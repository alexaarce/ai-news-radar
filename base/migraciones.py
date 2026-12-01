"""Applies the SQL migrations in order and creates data/ai_news_radar.db.

Usage: python -m base.migraciones [ruta_db]
"""
from __future__ import annotations

import re
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_MIGRACIONES = RAIZ / "migraciones"
RUTA_DB = RAIZ / "data" / "ai_news_radar.db"

_VERSION = re.compile(r"^[0-9]{3}_[a-z0-9_]+$")


def ahora_iso(momento: datetime | None = None) -> str:
    """UTC date as ISO 8601 with Z and no milliseconds."""
    m = momento or datetime.now(timezone.utc)
    if m.tzinfo is None:
        m = m.replace(tzinfo=timezone.utc)
    return m.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def leer_iso(texto: str) -> datetime:
    return datetime.strptime(texto, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def nuevo_id() -> str:
    return str(uuid.uuid4())


def conectar(ruta: str | Path = RUTA_DB) -> sqlite3.Connection:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ruta)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def aplicar(conn: sqlite3.Connection, carpeta: str | Path = CARPETA_MIGRACIONES) -> list[str]:
    """Applies pending migrations in file-name order. Returns the versions applied now."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS migraciones ("
        " version TEXT PRIMARY KEY, aplicada_en TEXT NOT NULL) STRICT"
    )
    conn.commit()
    hechas = {fila[0] for fila in conn.execute("SELECT version FROM migraciones")}
    aplicadas = []
    for archivo in sorted(Path(carpeta).glob("*.sql")):
        version = archivo.stem
        if version in hechas:
            continue
        if not _VERSION.match(version):
            raise ValueError(f"Nombre de migración no válido: {archivo.name}")
        sql = archivo.read_text(encoding="utf-8")
        script = (
            "BEGIN;\n" + sql + "\n"
            f"INSERT INTO migraciones (version, aplicada_en) VALUES ('{version}', '{ahora_iso()}');\n"
            "COMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error:
            if conn.in_transaction:
                conn.rollback()
            raise
        aplicadas.append(version)
    return aplicadas


def crear_base(ruta: str | Path = RUTA_DB) -> sqlite3.Connection:
    conn = conectar(ruta)
    aplicar(conn)
    return conn


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ruta = Path(argv[0]) if argv else RUTA_DB
    conn = conectar(ruta)
    try:
        nuevas = aplicar(conn)
    finally:
        conn.close()
    print(f"Base: {ruta}")
    print("Migraciones aplicadas: " + (", ".join(nuevas) if nuevas else "ninguna pendiente"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
