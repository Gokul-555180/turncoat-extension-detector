-- One row per check the user starts.
CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    mode        TEXT NOT NULL CHECK (mode IN ('update', 'first_install')),
    status      TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    created_at  TEXT NOT NULL,
    finished_at TEXT,
    error       TEXT,
    score       INTEGER CHECK (score BETWEEN 0 AND 100),
    level       TEXT CHECK (level IN ('low', 'medium', 'high')),

    CHECK ((score IS NULL) = (level IS NULL)),
    -- Only a completed update check has a score. A failed run can therefore
    -- never be shown as Low, and a first-install check never gets one.
    CHECK ((score IS NOT NULL) = (mode = 'update' AND status = 'completed')),
    CHECK ((error IS NOT NULL) = (status = 'failed'))
);

-- Files are stored only after the browser and server hashes match, so one
-- hash column is enough. It is checked again before analysis.
CREATE TABLE IF NOT EXISTS uploaded_files (
    id                INTEGER PRIMARY KEY,
    run_id            TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    role              TEXT NOT NULL CHECK (role IN ('old', 'new', 'single')),
    original_name     TEXT NOT NULL,
    stored_name       TEXT NOT NULL UNIQUE,
    sha256            TEXT NOT NULL
        CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    size_bytes        INTEGER NOT NULL CHECK (size_bytes > 0),
    extension_name    TEXT,
    extension_version TEXT,

    UNIQUE (run_id, role)
);

CREATE TABLE IF NOT EXISTS observed_requests (
    id          INTEGER PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    browser_run TEXT NOT NULL CHECK (browser_run IN ('clean', 'old', 'new', 'single')),
    sequence    INTEGER NOT NULL,
    observed_at TEXT NOT NULL,
    method      TEXT NOT NULL,
    url         TEXT NOT NULL,
    host        TEXT NOT NULL,
    port        INTEGER NOT NULL CHECK (port BETWEEN 1 AND 65535),
    body        BLOB NOT NULL,
    stubbed     INTEGER NOT NULL CHECK (stubbed IN (0, 1)),

    UNIQUE (run_id, browser_run, sequence)
);

CREATE TABLE IF NOT EXISTS findings (
    id                  INTEGER PRIMARY KEY,
    run_id              TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    section             TEXT NOT NULL CHECK (section IN ('can_do', 'did')),
    category            TEXT NOT NULL,
    title               TEXT NOT NULL,
    evidence            TEXT NOT NULL,
    file_path           TEXT,
    observed_request_id INTEGER REFERENCES observed_requests (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS findings_by_run ON findings (run_id);
