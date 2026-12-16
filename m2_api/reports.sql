CREATE TABLE IF NOT EXISTS m2_report_agents (
    username text PRIMARY KEY REFERENCES m2_users ON DELETE CASCADE,
    code text UNIQUE NOT NULL CHECK (code <> '')
);

-- Only the latest matched changes per leader, never the file or unrecognised rows.
CREATE TABLE IF NOT EXISTS m2_report_previews (
    leader text PRIMARY KEY REFERENCES m2_users ON DELETE CASCADE,
    token uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    kind text NOT NULL CHECK (kind IN ('daily', 'mdrt')),
    source text NOT NULL CHECK (source IN ('upload', 'drive')),
    changes jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS m2_report_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    synced_at timestamptz NOT NULL DEFAULT now(),
    leader text NOT NULL REFERENCES m2_users,
    kind text NOT NULL,
    source text NOT NULL,
    periods text[] NOT NULL,
    updated integer NOT NULL
);
