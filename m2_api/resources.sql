-- Shared team catalogues. Keep the legacy CSV column names and opaque ids.
CREATE TABLE IF NOT EXISTS m2_quarterly_offers (
    id text PRIMARY KEY,
    quarter text NOT NULL CHECK (quarter IN ('Q1','Q2','Q3','Q4')),
    kind text NOT NULL CHECK (kind IN ('customer','agent')),
    title text NOT NULL CHECK (trim(title) <> ''),
    detail text NOT NULL DEFAULT '',
    note text NOT NULL DEFAULT '',
    sort integer NOT NULL DEFAULT 0,
    updated_at timestamptz DEFAULT now(),
    section text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS m2_offer_order ON m2_quarterly_offers(quarter,kind,sort);

CREATE TABLE IF NOT EXISTS m2_common_forms (
    id text PRIMARY KEY,
    title text NOT NULL,
    category text NOT NULL DEFAULT '其他',
    filename text NOT NULL,
    mime text NOT NULL DEFAULT 'application/octet-stream',
    drive_file_id text UNIQUE,
    size_bytes bigint NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    uploaded_by text NOT NULL DEFAULT '',
    uploaded_at timestamptz DEFAULT now(),
    note text NOT NULL DEFAULT '',
    content bytea,
    CHECK ((drive_file_id IS NULL) <> (content IS NULL)),
    CHECK (drive_file_id ~ '^[A-Za-z0-9_-]+$')
);

CREATE TABLE IF NOT EXISTS m2_forms_folder (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    folder_id text NOT NULL CHECK (folder_id ~ '^[A-Za-z0-9_-]+$')
);
