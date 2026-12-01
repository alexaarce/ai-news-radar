# ai-news-radar

Local radar of AI news: reads a list of RSS/Atom sources, collects headlines, removes duplicates,
scores them with keywords and builds a daily radar plus a weekly trends recap in SQLite.
No language model is called yet.

Status: early work in progress. Full install and usage instructions arrive in step 3.

Quick check (Python 3.12+):

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
    python -m unittest discover -s recolector -t .
    python -m recolector --demo                     # offline run with sample data
