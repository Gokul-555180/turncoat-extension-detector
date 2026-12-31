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
    -- How much was done: 'files_only' means that no comparison of behaviour was
    -- made, 'incomplete' that the extension sent traffic around the recorder.
    scope       TEXT CHECK (scope IN ('files_only', 'incomplete', 'full')),
    notice      TEXT,  -- why a completed check is not a full one

    CHECK ((score IS NULL) = (level IS NULL)),
    CHECK ((scope IS NOT NULL) = (status = 'completed')),
    -- Only a full, completed update check has a score, and it must have one.
    -- A failed, files-only or incomplete run can therefore never be shown as
    -- Low, and a first-install check never gets a score.
    CHECK ((score IS NOT NULL) = (mode = 'update' AND scope IS 'full')),
    CHECK ((error IS NOT NULL) = (status = 'failed')),
    CHECK (notice IS NULL OR status = 'completed'),
    CHECK (scope IS NOT 'incomplete' OR notice IS NOT NULL)
);

-- What was uploaded. The files themselves are deleted when the run ends.
-- They are stored only after the browser and server hashes match, so one hash
-- column is enough. All three text columns come from an untrusted upload.
CREATE TABLE IF NOT EXISTS uploaded_files (
    run_id            TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    role              TEXT NOT NULL CHECK (role IN ('old', 'new', 'single')),
    original_name     TEXT NOT NULL,
    sha256            TEXT NOT NULL
        CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    extension_name    TEXT NOT NULL,
    extension_version TEXT NOT NULL,

    PRIMARY KEY (run_id, role)
);

-- A summary only. Headers, bodies and query strings are never stored here, and
-- decoy data in a host or path is masked before the row is written.
CREATE TABLE IF NOT EXISTS observed_requests (
    id          INTEGER PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    browser_run TEXT NOT NULL CHECK (browser_run IN ('baseline', 'old', 'new')),
    method      TEXT NOT NULL,
    scheme      TEXT NOT NULL,
    host        TEXT NOT NULL,
    port        INTEGER NOT NULL CHECK (port BETWEEN 1 AND 65535),
    path        TEXT NOT NULL CHECK (instr(path, '?') = 0 AND instr(path, '#') = 0),
    decoy_seen  INTEGER NOT NULL CHECK (decoy_seen IN (0, 1))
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
