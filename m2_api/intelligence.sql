-- Single-team reference material only. Never store the original PDF or chat history.
CREATE TABLE IF NOT EXISTS m2_coach_documents (
    id uuid PRIMARY KEY,
    digest text NOT NULL UNIQUE,
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    pages integer NOT NULL CHECK (pages > 0),
    body text NOT NULL CHECK (length(body) BETWEEN 50 AND 250000),
    uploaded_by text NOT NULL REFERENCES m2_users,
    uploaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS m2_news (
    day date PRIMARY KEY,
    items jsonb NOT NULL
);
