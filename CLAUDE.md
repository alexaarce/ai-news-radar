# Guide for Claude Code

This file tells Claude Code how to work on ai-news-radar. `AGENTS.md` says the same for other agents.

## Hard rules

- **No secrets in git.** Keys and tokens go only in `.env` (ignored) or the environment.
  `.env.example` holds names with empty values. Never put a key in `config.yaml`, code, tests,
  fixtures, commit messages or logs.
- **Stay on 127.0.0.1.** The server binds only to `127.0.0.1` and must keep refusing other hosts,
  foreign `Host` headers and unsafe methods without the CSRF token. Do not add `0.0.0.0`, tunnels,
  reverse proxies or remote access.
- **No personal sources or data.** Only public, generic AI feeds go in `fuentes.yaml`. Do not add
  private accounts, personal lists, collected data, local paths, emails or company names. Sample data
  must be invented and use `example.com`, `example.org` or `example.net` style URLs.
- **No network or paid AI in tests.** Tests use fixtures in `tests/fixtures/` and the `simulado`
  provider. Sockets to the internet are blocked in the collector and analysis tests; keep it that way.
- **No platform APIs** for X, Instagram or TikTok yet; social posts are read from JSON in `entradas/`.
- **Database conventions.** Plural `snake_case` tables, `STRICT`, UUID ids, UTC dates ending in `Z`
  without milliseconds, the common columns and soft delete. Schema changes go in a new numbered file in
  `migraciones/`, never by editing an applied one. See `docs/DATA-MODEL.md`.
- **AI calls store numbers only** in `ejecuciones_ia`: never the prompt or the answer.

## Run the tests

```sh
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
LLM_PROVEEDOR=simulado python -m unittest     # PowerShell: $env:LLM_PROVEEDOR="simulado"; python -m unittest
```

Run them before and after every change. A bug fix starts with a test that reproduces it.

## Add an AI provider

All providers live in `analisis/proveedor.py` behind the `Proveedor` protocol:

1. Write a class with a `nombre` attribute and
   `preguntar(self, paso, sistema, usuario, modelo) -> Respuesta`. Return `Respuesta(texto, modelo,
   tokens_entrada, tokens_salida, coste_usd)`, using `None` for numbers the provider does not report.
2. Raise `ErrorProveedor` on any failure, with a message that never includes a key.
3. Read endpoints and keys only from the `entorno` mapping (environment), never from `config.yaml`.
4. If the provider can use tools, turn them off and stop the call if it starts with any.
5. Add the name to `PROVEEDORES` and a branch in `crear_proveedor`.
6. In `analisis/test_proveedor.py`, check that it is created behind the same interface and that a call
   is routed correctly using a fake transport (no real network, no real CLI).
7. Document it in the `ia:` comments of `config.yaml`, in `.env.example` if it needs a variable, and in
   `docs/ARCHITECTURE.md`.

Nothing else in `analisis/` should need to change.
