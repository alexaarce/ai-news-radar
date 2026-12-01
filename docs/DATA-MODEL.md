# Data model

All data lives in one SQLite file, `data/ai_news_radar.db`, created by `base/migraciones.py`
(`python -m base.migraciones`, or automatically by the collector, the analysis and the server).
The file is ignored by git.

## Conventions

- Table and column names are lowercase `snake_case`; data tables are plural.
- Every table is `STRICT`, so SQLite enforces column types.
- Every data table has the same common columns:

  | Column | Meaning |
  |---|---|
  | `id` | UUID as `TEXT`, checked with a `CHECK` pattern |
  | `creado_en` / `creado_por` | when and by which component the row was created |
  | `actualizado_en` / `actualizado_por` | last change |
  | `borrado_en` | soft delete: `NULL` while the row is active |

- Dates are UTC, ISO 8601, without milliseconds and ending in `Z` (`2026-11-30T12:00:00Z`),
  enforced with `CHECK`. Day-only columns use `YYYY-MM-DD`.
- Rows are never physically deleted by the application; `borrado_en` gets a date instead.
- JSON stored in a column is checked with `json_valid`.
- Technical tables (`migraciones`) do not carry the common columns.

## Migrations

Files in `migraciones/` run in name order, once each, inside a transaction.

| Version | What it does |
|---|---|
| `001_inicial` | Creates all tables below. |
| `002_ejecuciones_ia_paso` | Rebuilds `ejecuciones_ia` so tokens and cost can be `NULL` when unknown, and adds `paso`, `rechazada_lint`, `errores_lint`. |

## Tables

### `migraciones` (technical)

| Column | Type | Notes |
|---|---|---|
| `version` | TEXT PK | file name without `.sql` |
| `aplicada_en` | TEXT | UTC date |

### `fuentes`

One row per source: a feed from `fuentes.yaml` or a social account seen in `entradas/`.

| Column | Type | Notes |
|---|---|---|
| `nombre` | TEXT | |
| `url` | TEXT UNIQUE | feed URL or profile URL |
| `tipo` | TEXT | `rss`, `atom` or `json_redes` |
| `angulo`, `categoria`, `idioma`, `pais` | TEXT | descriptive, optional |
| `mirada` | TEXT | default `ia` |
| `plataforma` | TEXT | `web`, `x`, `instagram`, `tiktok` |
| `estado` | TEXT | `aprobada`, `en_revision`, `descartada` |

### `corridas`

One row per collector run.

| Column | Type | Notes |
|---|---|---|
| `empezada_en`, `terminada_en` | TEXT | UTC dates |
| `fuentes_total`, `fuentes_ok`, `fuentes_error` | INTEGER | how many sources answered |
| `items_leidos`, `items_nuevos` | INTEGER | |
| `repetidos_url`, `repetidos_titulo` | INTEGER | duplicates removed |
| `errores` | TEXT (JSON) | list of `{fuente, error}` |

### `items`

One row per headline or social post.

| Column | Type | Notes |
|---|---|---|
| `titular` | TEXT | title, or first line of a post |
| `url` | TEXT | as published |
| `url_normalizada` | TEXT UNIQUE | URL without tracking parameters; used to dedup across runs |
| `resumen` | TEXT | plain text, HTML removed, up to 500 characters |
| `fuente_id` | TEXT FK → `fuentes.id` | |
| `corrida_id` | TEXT FK → `corridas.id` | |
| `mirada`, `plataforma` | TEXT | |
| `publicado_en` | TEXT | UTC date, `NULL` if the source gave none |
| `puntos` | INTEGER | keyword score |
| `coincidencias` | TEXT (JSON) | keywords that matched |
| `radar_fecha` | TEXT | `YYYY-MM-DD` when the item is in that day's radar |

### `tendencias`

Weekly recap without AI: one row per term and 7-day window. `UNIQUE (semana_fin, termino)`.

| Column | Type | Notes |
|---|---|---|
| `semana_inicio`, `semana_fin` | TEXT | `YYYY-MM-DD` |
| `termino` | TEXT | keyword or frequent title word |
| `origen` | TEXT | `palabra_clave` or `frecuente` |
| `menciones` | INTEGER | headlines that contain it |
| `fuentes_distintas` | INTEGER | different sources |
| `ejemplo_item_id` | TEXT FK → `items.id` | best scored example |

### `resumenes`

AI trend summaries that passed the lint. A failed run never writes here, so the previous summary stays.

| Column | Type | Notes |
|---|---|---|
| `tipo` | TEXT | `dia` or `semana` (only `semana` is used today) |
| `periodo_inicio`, `periodo_fin` | TEXT | `YYYY-MM-DD` |
| `texto` | TEXT | JSON `{"formato": "ai_news_radar.resumen.v1", "tarjetas": [...]}` |
| `ejecucion_ia_id` | TEXT FK → `ejecuciones_ia.id` | |

### `ejecuciones_ia`

One row per AI call. Numbers and labels only, never the prompt or the answer.

| Column | Type | Notes |
|---|---|---|
| `paso` | TEXT | step name, e.g. `tendencias` |
| `proveedor`, `modelo` | TEXT | |
| `tokens_entrada`, `tokens_salida` | INTEGER | `NULL` when the provider does not report them |
| `coste_usd` | REAL | `NULL` when unknown |
| `duracion_ms` | INTEGER | |
| `ok` | INTEGER | 1 if the answer was accepted |
| `rechazada_lint`, `errores_lint` | INTEGER | lint result |

## JSON files that are still read directly

- **`data/ejemplo/radar_ejemplo.json` and `data/ejemplo/resumen_ejemplo.json`.** While the base has no
  active headlines, the server reads these invented sample files instead of SQLite. In that mode the
  page shows a "sample data" notice and hiding items is refused.
- **`entradas/*.json`.** Social posts are read from JSON files and then stored in `items`.
- **`datos/fuentes_estado.json`.** Which sources are approved; read on each collector run.
- **`data/salida/radar_YYYY-MM-DD.json`.** Written (not read) by each real collector run; ignored by git.
