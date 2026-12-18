-- FWD portal in-force client book (per advisor owner). Re-runnable.
CREATE TABLE IF NOT EXISTS m2_book_people (
    owner text NOT NULL REFERENCES m2_users ON DELETE CASCADE,
    person_key text NOT NULL CHECK (person_key <> ''),
    name_zh text NOT NULL DEFAULT '',
    name_en text NOT NULL DEFAULT '',
    gender text NOT NULL DEFAULT '',
    dob date,
    phone text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner, person_key)
);
CREATE INDEX IF NOT EXISTS m2_book_people_dob ON m2_book_people (owner, dob);

CREATE TABLE IF NOT EXISTS m2_book_covers (
    owner text NOT NULL REFERENCES m2_users ON DELETE CASCADE,
    cover_id text NOT NULL CHECK (cover_id <> ''),
    person_key text NOT NULL,
    agent_code text NOT NULL DEFAULT '',
    agent_name text NOT NULL DEFAULT '',
    relation text NOT NULL DEFAULT '',
    policy_no text NOT NULL,
    old_policy_no text NOT NULL DEFAULT '',
    policy_status text NOT NULL DEFAULT '',
    benefit_status text NOT NULL DEFAULT '',
    benefit_seq text NOT NULL DEFAULT '1',
    benefit_name text NOT NULL,
    pillar text NOT NULL DEFAULT '其他',
    insured_name text NOT NULL DEFAULT '',
    currency text NOT NULL DEFAULT '',
    premium numeric(16,2) NOT NULL DEFAULT 0,
    premium_due date,
    anniversary date,
    maturity date,
    payment_cycle text NOT NULL DEFAULT '',
    effective_date date,
    issue_date date,
    cool_off date,
    premium_holiday text NOT NULL DEFAULT '',
    apl text NOT NULL DEFAULT '',
    loading text NOT NULL DEFAULT '',
    direct_sell text NOT NULL DEFAULT '',
    company text NOT NULL DEFAULT 'FWD',
    batch_id uuid,
    PRIMARY KEY (owner, cover_id),
    FOREIGN KEY (owner, person_key) REFERENCES m2_book_people ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS m2_book_covers_person ON m2_book_covers (owner, person_key);
CREATE INDEX IF NOT EXISTS m2_book_covers_due ON m2_book_covers (owner, premium_due)
    WHERE premium_due IS NOT NULL;

CREATE TABLE IF NOT EXISTS m2_book_previews (
    owner text PRIMARY KEY REFERENCES m2_users ON DELETE CASCADE,
    token uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    filename text NOT NULL DEFAULT '',
    payload jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS m2_book_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    imported_at timestamptz NOT NULL DEFAULT now(),
    owner text NOT NULL REFERENCES m2_users,
    batch_id uuid NOT NULL,
    filename text NOT NULL DEFAULT '',
    person_count integer NOT NULL,
    cover_count integer NOT NULL,
    policy_count integer NOT NULL
);
