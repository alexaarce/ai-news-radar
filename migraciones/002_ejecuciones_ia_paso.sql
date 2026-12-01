-- 002_ejecuciones_ia_paso: ejecuciones_ia records the step and the lint result,
-- and tokens/cost may be unknown (NULL) when a provider does not report them.
-- Still numbers and labels only: never the prompt or the answer.

CREATE TABLE ejecuciones_ia_nueva (
    id              TEXT PRIMARY KEY CHECK (id GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    paso            TEXT NOT NULL DEFAULT 'tendencias' CHECK (paso GLOB '[a-z0-9_]*' AND length(paso) BETWEEN 1 AND 40),
    proveedor       TEXT NOT NULL CHECK (length(proveedor) BETWEEN 1 AND 80),
    modelo          TEXT NOT NULL CHECK (length(modelo) BETWEEN 1 AND 120),
    tokens_entrada  INTEGER CHECK (tokens_entrada IS NULL OR tokens_entrada >= 0),
    tokens_salida   INTEGER CHECK (tokens_salida IS NULL OR tokens_salida >= 0),
    coste_usd       REAL CHECK (coste_usd IS NULL OR coste_usd >= 0),
    duracion_ms     INTEGER NOT NULL DEFAULT 0 CHECK (duracion_ms >= 0),
    ok              INTEGER NOT NULL CHECK (ok IN (0, 1)),
    rechazada_lint  INTEGER NOT NULL DEFAULT 0 CHECK (rechazada_lint IN (0, 1)),
    errores_lint    INTEGER NOT NULL DEFAULT 0 CHECK (errores_lint >= 0),
    creado_en       TEXT NOT NULL CHECK (creado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    creado_por      TEXT NOT NULL CHECK (length(creado_por) BETWEEN 1 AND 80),
    actualizado_en  TEXT NOT NULL CHECK (actualizado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'),
    actualizado_por TEXT NOT NULL CHECK (length(actualizado_por) BETWEEN 1 AND 80),
    borrado_en      TEXT CHECK (borrado_en IS NULL OR borrado_en GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z')
) STRICT;

INSERT INTO ejecuciones_ia_nueva (
    id, proveedor, modelo, tokens_entrada, tokens_salida, coste_usd, duracion_ms, ok,
    creado_en, creado_por, actualizado_en, actualizado_por, borrado_en
)
SELECT
    id, proveedor, modelo, tokens_entrada, tokens_salida, coste_usd, duracion_ms, ok,
    creado_en, creado_por, actualizado_en, actualizado_por, borrado_en
FROM ejecuciones_ia;

DROP TABLE ejecuciones_ia;
ALTER TABLE ejecuciones_ia_nueva RENAME TO ejecuciones_ia;

CREATE INDEX resumenes_periodo ON resumenes (tipo, periodo_fin);
