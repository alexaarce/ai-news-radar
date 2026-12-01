"""Starts the local page: python -m servidor [--puerto N] [--db RUTA]

Only on 127.0.0.1. The port is 8765 unless AI_NEWS_RADAR_PUERTO (environment or .env) says otherwise.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from analisis.proveedor import cargar_env
from servidor.aplicacion import RAIZ, RUTA_DB, crear_servidor, puerto_configurado


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    cargar_env(RAIZ / ".env")
    p = argparse.ArgumentParser(prog="python -m servidor", description="Local AI news radar page.")
    p.add_argument("--puerto", type=int, default=None, help="default 8765 or AI_NEWS_RADAR_PUERTO")
    p.add_argument("--db", type=Path, default=RUTA_DB, help="SQLite file (default data/ai_news_radar.db)")
    p.add_argument("-v", "--verbose", action="store_true", help="log every request")
    args = p.parse_args(argv)

    puerto = args.puerto if args.puerto is not None else puerto_configurado()
    try:
        servidor = crear_servidor(puerto, ruta_db=args.db, registrar=args.verbose)
    except OSError:
        print(f"El puerto {puerto} ya está en uso. Elige otro con --puerto o AI_NEWS_RADAR_PUERTO.")
        return 1
    host, puerto = servidor.server_address[:2]
    print(f"ai-news-radar en http://{host}:{puerto}/  (Ctrl+C para parar)", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
