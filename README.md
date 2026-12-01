# ai-news-radar

Local radar of AI news: reads a list of RSS/Atom sources, collects headlines, removes duplicates,
scores them with keywords and builds a daily radar plus a weekly trends recap in SQLite.
An AI provider then writes 3 to 5 trend cards, checked without AI before they are saved.

Status: early work in progress. Full install and usage instructions arrive in step 3.

Posts from X, Instagram and TikTok come in as JSON files in `entradas/`; `META_IG_TOKEN` is kept for later and is not used yet.

Quick check (Python 3.12+), no key needed (the default AI provider is `simulado`):

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
    python -m unittest                              # all tests, offline
    python -m recolector --demo                     # offline collector run with sample data
    python -m analisis --demo                       # trend cards with the simulated provider
    python -m servidor                              # http://127.0.0.1:8765/
