# ai-news-radar

[![tests](https://github.com/alexaarce/ai-news-radar/actions/workflows/tests.yml/badge.svg)](https://github.com/alexaarce/ai-news-radar/actions/workflows/tests.yml)

A local radar of AI news. It reads a list of public RSS/Atom feeds and sample social files, removes
duplicates, scores the headlines and builds a daily radar and a weekly trends recap. Optionally, an AI
provider writes 3 to 5 trend cards, which are checked without AI before they are saved.
Everything runs on your computer, in one SQLite file, with a small page on `127.0.0.1`.

![The local page showing today's radar with sample data](docs/screenshot.png)

Status: early but working. Out of the box it uses a **simulated** AI provider and invented sample data,
so it runs without any key or network access. Posts from X, Instagram and TikTok come in as JSON files
in `entradas/`; `META_IG_TOKEN` is kept for later and is not used yet.

## Install

Requires Python 3.12 or newer.

1. `git clone https://github.com/alexaarce/ai-news-radar.git`
2. `cd ai-news-radar`
3. Create a virtual environment, activate it and install the dependencies:
   ```sh
   python -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. Optional: copy `.env.example` to `.env` and fill only what you use (AI provider, model, port).
5. Run `python -m servidor` and open <http://127.0.0.1:8765>.

With an empty database the page shows the sample data in `data/ejemplo/`.

## Collect headlines

```sh
python -m recolector            # reads the approved feeds in fuentes.yaml and the JSON files in entradas/
python -m recolector --demo     # offline run with invented feeds (tests/fixtures) into a separate demo database
python -m recolector --sin-feeds   # only the JSON files in entradas/
```

Each run stores headlines in `data/ai_news_radar.db`, marks today's radar, updates the weekly trends
and writes `data/salida/radar_YYYY-MM-DD.json`. A source that fails or times out is reported and skipped.

Which feeds are read is set by `fuentes.yaml` plus `datos/fuentes_estado.json` (only `aprobada`).
Scoring keywords, caps and time windows are in `config.yaml`.

## AI summary

```sh
python -m analisis              # uses LLM_PROVEEDOR, or ia.proveedor in config.yaml (default: simulado)
python -m analisis --demo       # on the demo database, with the simulated provider
```

| `LLM_PROVEEDOR` | Needs |
|---|---|
| `simulado` (default) | nothing; reads `tests/fixtures/ia/` |
| `claude_cli` | the `claude` CLI on your PATH; runs with tools disabled |
| `openai` | `LLM_MODELO`, `LLM_BASE_URL`, `LLM_API_KEY` (no key for a local server). For Ollama: `LLM_BASE_URL=http://127.0.0.1:11434/v1` |
| `manual` | you answer `data/manual/<paso>.prompt.txt` with a `<paso>.respuesta.txt` file |

The answer must cite only headlines and links from the input, with no emojis and no numbers that the
cited headlines do not contain. If it fails that check, or the provider fails, the previous summary stays.
The simulated answer matches the demo data, so on real headlines it is rejected by design.

## Tests

```sh
python -m unittest              # all tests, offline, simulated AI provider
```

CI runs the same suite on Ubuntu and Windows with Python 3.12, and scans the whole history with gitleaks.

## Documentation

- [Architecture](docs/ARCHITECTURE.md): components, flow, scale, security and AI providers.
- [Data model](docs/DATA-MODEL.md): conventions and every table.
- [AGENTS.md](AGENTS.md): rules for coding agents working on this repository.

## License

MIT © 2026 Alexandra Arce. See [LICENSE](LICENSE).
