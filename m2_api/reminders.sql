-- Apply after schema.sql. No migration from legacy bot settings.
CREATE TABLE IF NOT EXISTS m2_telegram_pending (
    username text PRIMARY KEY REFERENCES m2_users ON DELETE CASCADE,
    code_hash text NOT NULL,
    expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS m2_telegram_links (
    username text PRIMARY KEY REFERENCES m2_users ON DELETE CASCADE,
    chat_id bigint NOT NULL UNIQUE CHECK (chat_id > 0)
);

-- Keep claims through unlink/relink. A timeout does not prove non-delivery.
CREATE TABLE IF NOT EXISTS m2_telegram_attempts (
    username text NOT NULL REFERENCES m2_users ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('daily', 'weekly')),
    hk_date date NOT NULL,
    outcome text NOT NULL DEFAULT 'claimed' CHECK (outcome IN ('claimed', 'sent', 'error')),
    PRIMARY KEY (username, kind, hk_date)
);
