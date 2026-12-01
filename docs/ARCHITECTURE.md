# Architecture

ai-news-radar is a small local tool. It runs on one computer, for one person, and keeps everything
in one SQLite file. This page describes what exists today, not a roadmap.

## Stack

| Part | Choice |
|---|---|
| Language | Python 3.12+ |
| Storage | SQLite through the standard `sqlite3` module (`data/ai_news_radar.db`, not in git) |
| Dependencies | `feedparser`, `requests`, `ruamel.yaml` (pinned in `requirements.txt`) |
| Server | Standard library `http.server`, bound to `127.0.0.1` only |
| Front end | One static page (`servidor/index.html`, `estilos.css`, `app.js`), no build step, no framework |
| Tests | `unittest`, offline, simulated AI provider |

## Components

```
                 fuentes.yaml + datos/fuentes_estado.json        entradas/*.json
                 (public RSS/Atom feeds, only "aprobada")        (X / Instagram / TikTok exports)
                                 |                                         |
                                 v                                         v
  recolector/   descarga.py  ----------------------------->  redes.py
                (timeout per source,                         (reads JSON files,
                 a failing source is logged and skipped)      no platform APIs)
                                 \                           /
                                  v                         v
                                  dedup.py  (URL without tracking params, similar titles)
                                      |
                                  puntuar.py (keywords from config.yaml)
                                      |
                                  salida.py  --> fuentes, items, corridas
                                      |          daily radar (items.radar_fecha)
                                      |          weekly trends (tendencias, counted, no AI)
                                      v
  base/          migraciones.py  -->  data/ai_news_radar.db  <-- migraciones/*.sql
                                      |
                                      v
  analisis/      lectura.py  (candidates, short refs i1, i2...)
                     |
                 proveedor.py  -- simulado | claude_cli | openai | manual
                     |
                 lint.py  (no AI: rejects unknown ids/links, emojis, unsupported numbers)
                     |
                 __main__.py --> resumenes (only if the lint passes), ejecuciones_ia (numbers only)
                                      |
                                      v
  servidor/      aplicacion.py  (127.0.0.1, JSON API, CSRF)  -->  index.html / app.js
                 falls back to data/ejemplo/*.json while the base has no headlines
```

## Flow

1. **Sources.** `fuentes.yaml` lists public RSS/Atom feeds. Only those marked `aprobada` in
   `datos/fuentes_estado.json` are read. Social posts are read from JSON files dropped in `entradas/`.
2. **Collect.** `python -m recolector` downloads each approved feed with a time limit
   (`radar.timeout_segundos`) and a cap of entries per feed (`radar.max_items_por_fuente`).
   A source that fails is written to `corridas.errores` and the run continues.
3. **Dedup and score.** Duplicates are removed by normalised URL (tracking parameters removed) and by
   similar title. Each headline gets points from the generic AI keywords in `config.yaml`.
4. **Radar and trends.** The best headlines of the last hours, with a cap per source, become today's
   radar. Terms that repeat across several sources during the last 7 days become the weekly trends.
   Both are plain counting, without AI.
5. **AI summary (optional).** `python -m analisis` sends the best candidates to the configured AI
   provider, asks for 3 to 5 trend cards, and checks the answer with `lint.py`. The summary is saved
   only if it passes; otherwise the previous one stays.
6. **Local page.** `python -m servidor` shows three views: today's radar, weekly trends and the summary.

## Social networks

X, Instagram and TikTok are **not** read through their APIs. `recolector/redes.py` only reads JSON
files placed in `entradas/`. The repository ships an invented example in
`entradas/ejemplo/redes-ejemplo.json`, which is skipped in normal runs and used by the demo.
`META_IG_TOKEN` exists in `.env.example` for a later step and is not used by any code yet.

## AI providers

All providers sit behind one protocol in `analisis/proveedor.py`:

```python
def preguntar(self, paso: str, sistema: str, usuario: str, modelo: str | None) -> Respuesta
# Respuesta: texto, modelo, tokens_entrada, tokens_salida (None when unknown), coste_usd
```

| Provider | What it does | Status |
|---|---|---|
| `simulado` | Returns the canned answer in `tests/fixtures/ia/<paso>.txt`. No network, no key. | Default. Used by tests and the demo. |
| `claude_cli` | Runs `claude -p` with tools disabled and stream-json output. If the first event lists any tool or MCP server, the process is stopped. | Routing is tested with a fake process; not run against the real CLI in tests. |
| `openai` | Any OpenAI-compatible `/chat/completions` endpoint. `LLM_BASE_URL` and `LLM_API_KEY` come only from the environment. With `LLM_BASE_URL=http://127.0.0.1:11434/v1` it talks to a local Ollama without a key. | Routing is tested with a fake HTTP session; no real calls in tests. |
| `manual` | Writes `data/manual/<paso>.prompt.txt` and waits for `<paso>.respuesta.txt`. | Tested with temporary files. |

The provider is chosen by `LLM_PROVEEDOR`, then `ia.proveedor` in `config.yaml`, then `simulado`.
Switching provider does not change any other part of the analysis.

## Scale

- Designed for a few dozen feeds and a few hundred headlines a day.
- Each feed is capped (`max_items_por_fuente`), the radar is capped in total and per source, and the
  model receives at most `ia.max_candidatas` headlines.
- Title dedup compares each new title with the titles of the window, which is fine at this size and
  would need an index for much larger volumes.
- One SQLite file per installation. It is **not** multi-tenant: there are no users, accounts or
  permissions, and the server is not meant to be exposed to a network.

## Security

- **Localhost only.** The server refuses any host other than `127.0.0.1`, rejects requests whose
  `Host` header is not `127.0.0.1` or `localhost` (DNS rebinding), and asks the operating system for
  the port exclusively so a busy port fails instead of being shared.
- **CSRF.** Every `POST`, `PUT`, `PATCH` and `DELETE` needs the per-process token embedded in the page
  (`X-CSRF-Token`) and, if an `Origin` header is sent, a local origin.
- **Browser hardening.** Strict Content-Security-Policy (`'self'` only), `X-Frame-Options: DENY`,
  `nosniff`, `no-referrer`. The page inserts data with `textContent`, never as HTML.
- **Secrets only in the environment.** Keys live in `.env` (ignored by git) or the environment.
  `config.yaml` never holds keys. Provider errors never include the key.
- **Untrusted text.** Feed titles, summaries and social posts are treated as untrusted data: HTML is
  stripped, the model only gets them as JSON data, and the lint rejects any id or link in the answer
  that was not in the input.
- **Model without tools.** `claude_cli` starts with tools disabled and stops if any tool is present.
  The OpenAI-compatible provider only sends chat messages; no tool or function calling is offered.
- **Numbers only for AI calls.** `ejecuciones_ia` stores provider, model, tokens, cost, duration and
  lint result. Never the prompt or the answer.
- **CI.** GitHub Actions runs the tests on Ubuntu and Windows and scans the whole history with gitleaks.

## Not done yet

- No scheduler: runs are started by hand (or by the user's own scheduler).
- No platform APIs for social networks.
- The real `claude_cli` and OpenAI-compatible providers are not exercised by the test suite.
