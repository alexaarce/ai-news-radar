-- 001_inicial: initial schema for ai-news-radar.
-- Every data table has: id (UUID text), creado_en, creado_por, actualizado_en, actualizado_por, borrado_en.
-- Dates are UTC, ISO 8601, no milliseconds, ending in Z (e.g. 2026-11-30T12:00:00Z).
-- Soft delete: rows are never removed, borrado_en gets a date.
-- Technical tables (migraciones) do not carry the common columns.

CREATE TABLE IF NOT EXISTS migraciones (
    version     TEXT PRIMARY KEY,
    aplicada_en TEXT NOT NULL CHECK (aplicada_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;

CREATE TABLE fuentes (
    id          TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    nombre      TEXT NOT NULL CHECK (length(nombre) BETWEEN 1 AND 200),
    url         TEXT NOT NULL UNIQUE CHECK (url LIKE 'http%://%'),
    tipo        TEXT NOT NULL CHECK (tipo IN ('rss', 'atom', 'json_redes')),
    angulo      TEXT,
    categoria   TEXT,
    idioma      TEXT,
    pais        TEXT,
    mirada      TEXT NOT NULL DEFAULT 'ia',
    plataforma  TEXT NOT NULL DEFAULT 'web',
    estado      TEXT NOT NULL DEFAULT 'aprobada' CHECK (estado IN ('aprobada', 'en_revision', 'descartada')),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;

CREATE TABLE corridas (
    id              TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    empezada_en     TEXT NOT NULL CHECK (empezada_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    terminada_en    TEXT CHECK (terminada_en IS NULL OR terminada_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    fuentes_total   INTEGER NOT NULL DEFAULT 0 CHECK (fuentes_total >= 0),
    fuentes_ok      INTEGER NOT NULL DEFAULT 0 CHECK (fuentes_ok >= 0),
    fuentes_error   INTEGER NOT NULL DEFAULT 0 CHECK (fuentes_error >= 0),
    items_leidos    INTEGER NOT NULL DEFAULT 0 CHECK (items_leidos >= 0),
    items_nuevos    INTEGER NOT NULL DEFAULT 0 CHECK (items_nuevos >= 0),
    repetidos_url   INTEGER NOT NULL DEFAULT 0 CHECK (repetidos_url >= 0),
    repetidos_titulo INTEGER NOT NULL DEFAULT 0 CHECK (repetidos_titulo >= 0),
    errores         TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(errores)),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;

CREATE TABLE items (
    id              TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    titular         TEXT NOT NULL CHECK (length(titular) BETWEEN 1 AND 500),
    url             TEXT NOT NULL CHECK (url LIKE 'http%://%'),
    url_normalizada TEXT NOT NULL UNIQUE,
    resumen         TEXT,
    fuente_id       TEXT NOT NULL REFERENCES fuentes(id),
    corrida_id      TEXT REFERENCES corridas(id),
    mirada          TEXT NOT NULL DEFAULT 'ia',
    plataforma      TEXT NOT NULL DEFAULT 'web',
    publicado_en    TEXT CHECK (publicado_en IS NULL OR publicado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    puntos          INTEGER NOT NULL DEFAULT 0 CHECK (puntos >= 0),
    coincidencias   TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(coincidencias)),
    radar_fecha     TEXT CHECK (radar_fecha IS NULL OR radar_fecha GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;

CREATE INDEX items_publicado_en ON items (publicado_en);
CREATE INDEX items_radar_fecha ON items (radar_fecha);
CREATE INDEX items_fuente_id ON items (fuente_id);

-- Weekly recap without AI: one row per term and 7-day window.
CREATE TABLE tendencias (
    id                TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    semana_inicio     TEXT NOT NULL CHECK (semana_inicio GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    semana_fin        TEXT NOT NULL CHECK (semana_fin GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    termino           TEXT NOT NULL CHECK (length(termino) BETWEEN 1 AND 120),
    origen            TEXT NOT NULL CHECK (origen IN ('palabra_clave', 'frecuente')),
    menciones         INTEGER NOT NULL CHECK (menciones >= 0),
    fuentes_distintas INTEGER NOT NULL CHECK (fuentes_distintas >= 0),
    ejemplo_item_id   TEXT REFERENCES items(id),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    UNIQUE (semana_fin, termino)
) STRICT;

-- Created now, used in a later step (AI summaries).
CREATE TABLE resumenes (
    id               TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    tipo             TEXT NOT NULL CHECK (tipo IN ('dia', 'semana')),
    periodo_inicio   TEXT NOT NULL CHECK (periodo_inicio GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    periodo_fin      TEXT NOT NULL CHECK (periodo_fin GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    texto            TEXT NOT NULL,
    ejecucion_ia_id  TEXT REFERENCES ejecuciones_ia(id),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;

-- Only numbers about each model call. Never the prompt or the answer.
CREATE TABLE ejecuciones_ia (
    id              TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    proveedor       TEXT NOT NULL CHECK (length(proveedor) BETWEEN 1 AND 80),
    modelo          TEXT NOT NULL CHECK (length(modelo) BETWEEN 1 AND 120),
    tokens_entrada  INTEGER NOT NULL DEFAULT 0 CHECK (tokens_entrada >= 0),
    tokens_salida   INTEGER NOT NULL DEFAULT 0 CHECK (tokens_salida >= 0),
    coste_usd       REAL NOT NULL DEFAULT 0 CHECK (coste_usd >= 0),
    duracion_ms     INTEGER NOT NULL DEFAULT 0 CHECK (duracion_ms >= 0),
    ok              INTEGER NOT NULL CHECK (ok IN (0, 1)),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;
