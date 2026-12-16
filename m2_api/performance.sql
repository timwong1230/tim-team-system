-- Absence means use the members' calculated YTD; zero is a valid override.
CREATE TABLE IF NOT EXISTS m2_team_sc (
    year integer PRIMARY KEY,
    amount numeric(16,2) NOT NULL CHECK (amount >= 0)
);
