-- Install in a dedicated M+2 database. Legacy identifiers are opaque strings.
CREATE TABLE IF NOT EXISTS m2_users (
    username text PRIMARY KEY CHECK (length(trim(username)) > 0),
    password_hash text NOT NULL CHECK (password_hash LIKE 'pbkdf2_sha256$%'),
    role text NOT NULL CHECK (role IN ('Member','Leader','Guest')),
    active boolean NOT NULL DEFAULT true,
    must_change boolean NOT NULL DEFAULT false,
    failed_attempts integer NOT NULL DEFAULT 0,
    last_failure timestamptz,
    recruit integer NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS m2_user_login ON m2_users (lower(username));
ALTER TABLE m2_users ADD COLUMN IF NOT EXISTS team text NOT NULL DEFAULT '';
ALTER TABLE m2_users ADD COLUMN IF NOT EXISTS avatar text NOT NULL DEFAULT '';
ALTER TABLE m2_users ADD COLUMN IF NOT EXISTS last_read text NOT NULL DEFAULT '';
ALTER TABLE m2_users ADD COLUMN IF NOT EXISTS demo_created boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS m2_sessions (
    token_hash text PRIMARY KEY,
    username text NOT NULL REFERENCES m2_users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    last_seen timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS m2_session_expiry ON m2_sessions (expires_at);

CREATE TABLE IF NOT EXISTS m2_cases (
    owner text NOT NULL REFERENCES m2_users,
    case_id text NOT NULL CHECK (case_id <> ''),
    customer_id text NOT NULL CHECK (customer_id <> ''),
    name text NOT NULL CHECK (length(trim(name)) > 0),
    track text NOT NULL CHECK (track IN ('做數','招募')),
    stage text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','won','done','paused')),
    fyc numeric(16,2) NOT NULL DEFAULT 0,
    next_action text NOT NULL DEFAULT '',
    next_date date,
    factfind text NOT NULL DEFAULT '',
    coverage text NOT NULL DEFAULT '',
    proposal_url text NOT NULL DEFAULT '',
    selling_products text NOT NULL DEFAULT '',
    updated_at timestamptz DEFAULT now(),
    version integer NOT NULL DEFAULT 1,
    PRIMARY KEY (owner,case_id)
);
CREATE INDEX IF NOT EXISTS m2_agenda ON m2_cases (owner, next_date) WHERE status='open';
CREATE INDEX IF NOT EXISTS m2_customer ON m2_cases (owner, customer_id);
ALTER TABLE m2_cases ADD COLUMN IF NOT EXISTS year integer;
ALTER TABLE m2_cases ADD COLUMN IF NOT EXISTS quarter integer CHECK (quarter BETWEEN 1 AND 4);
ALTER TABLE m2_cases ADD COLUMN IF NOT EXISTS recruit_category text NOT NULL DEFAULT '';

-- A scored activity and its private follow-up are one atomic event. An
-- unlinked historic activity can still contribute to weekly counts.
CREATE TABLE IF NOT EXISTS m2_events (
    owner text NOT NULL REFERENCES m2_users,
    id text NOT NULL,
    case_id text,
    act_date date NOT NULL,
    outcome text NOT NULL,
    points integer,
    stage text NOT NULL DEFAULT '',
    next_action text NOT NULL DEFAULT '',
    next_date date,
    note text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner,id),
    FOREIGN KEY (owner,case_id) REFERENCES m2_cases
);
CREATE INDEX IF NOT EXISTS m2_timeline ON m2_events (owner,case_id,act_date DESC);
CREATE INDEX IF NOT EXISTS m2_activity ON m2_events (owner,act_date) WHERE points IS NOT NULL;

CREATE TABLE IF NOT EXISTS m2_fyc (
    owner text NOT NULL REFERENCES m2_users,
    month text NOT NULL,
    amount numeric(16,2) NOT NULL,
    PRIMARY KEY (owner,month)
);
ALTER TABLE m2_fyc ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT '';
ALTER TABLE m2_fyc ADD COLUMN IF NOT EXISTS updated_at timestamptz;

CREATE TABLE IF NOT EXISTS m2_operations (
    owner text NOT NULL REFERENCES m2_users,
    id uuid NOT NULL,
    fingerprint text NOT NULL,
    case_id text NOT NULL,
    PRIMARY KEY (owner,id),
    FOREIGN KEY (owner,case_id) REFERENCES m2_cases DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE IF NOT EXISTS m2_admin_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor text NOT NULL REFERENCES m2_users,
    account text NOT NULL REFERENCES m2_users,
    action text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
