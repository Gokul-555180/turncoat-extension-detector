# Architecture

How Turncoat's parts fit together, and the rules that keep it safe.

> [!NOTE]
> **Status: In development.** Phases 1 and 2 are built: the foundation, and safe uploads with integrity checks. Analysis, test runs, scoring and reports are planned. See the [roadmap](ROADMAP.md).

[Data flow](#data-flow) ·
[Modules](#modules) ·
[Database](#database) ·
[Safety design](#safety-design) ·
[Decisions](#decisions) ·
[Open decisions](#open-decisions) ·
[Back to README](../README.md)

## Two modes

| | Update check | First-install check |
| --- | --- | --- |
| Input | Old ZIP and new ZIP | One ZIP |
| Baseline | The old version | A clean browser with no extension |
| Question | What does the new version do that the old one did not? | What appears only when the extension is installed? |
| Result | Score from 0 to 100, with findings | Two lists: "what it can do" and "what it did" |
| Score | Yes | No |

A first-install check has no score on purpose. Compared with an empty browser everything looks new, so the update score would be misleading.

## Data flow

This is the planned flow. Today an upload goes through the checks in `integrity`, is saved, and waits. `open_run`, which unpacks a waiting upload and marks its run as running, is built and tested, but nothing calls it until analysis exists.

Names such as `Capture` and `Finding` are the data types passed between modules, defined in [`backend/models.py`](../backend/models.py).

```mermaid
flowchart TD
    UI["Frontend<br/>React"] -->|"ZIP files, hashes"| API["api"]
    API -->|"upload stream"| Integrity["integrity"]
    Integrity -->|"ExtractedExtension"| Files["analysis<br/>files"]
    Integrity -->|"ExtractedExtension"| Sandbox["sandbox<br/>and capture"]
    Sandbox -->|"Capture of each run"| Behaviour["analysis<br/>behaviour"]
    Files -->|"Finding"| Mode{"Which<br/>mode?"}
    Behaviour -->|"Finding"| Mode
    Mode -->|"Update"| Score["scoring<br/>UpdateResult"]
    Mode -->|"First install"| Lists["No score<br/>FirstInstallResult"]
    Score --> DB[("SQLite")]
    Lists --> DB
    DB -->|"report"| API
```

## Modules

| Package | Responsibility | Built in |
| --- | --- | --- |
| `api/` | HTTP endpoints. See the [API contract](API.md) | Health and uploads built, the rest in Phase 5 |
| `integrity/` | Safe upload, hashing, archive checks, extraction and deletion | Built. Extraction is not used by the app yet |
| `analysis/files.py` | Reads the manifest and code without running them | Phase 3 |
| `sandbox/` | Runs an extension in a fresh Chromium profile | Phase 4 |
| `capture/` | Records traffic with mitmproxy | Phase 4 |
| `analysis/behaviour.py` | Compares two recordings | Phase 5 |
| `scoring/` | Scores update checks | Phase 5 |
| `db/` | SQLite schema and connection | Built |
| `runs.py` | Starts and ends a run, and always deletes its files | Built. Only queuing and cleanup are used by the app so far |
| `lock.py` | Stops a second copy from using the same folder | Built |

Two files are shared by all of them: `config.py` holds every port, limit and scoring value, and `models.py` holds the data types.

Functions that are not built yet raise `NotImplementedError`. They never return an empty result, because "no findings" would look like good news.

### Ports

| Service | Port |
| --- | ---: |
| Flask | 5000 |
| Fake login site | 5001 |
| Collector | 5002 |
| Frontend development server | 5173 |
| mitmproxy | 8080 |

## Database

SQLite, defined in [`backend/db/schema.sql`](../backend/db/schema.sql) and stored in `instance/turncoat.db`, which git ignores. `instance/turncoat.lock` beside it is what stops a second copy from starting.

```mermaid
erDiagram
    runs ||--o{ uploaded_files : "has"
    runs ||--o{ findings : "has"
    runs ||--o{ observed_requests : "has"
    observed_requests |o--o{ findings : "proves"
```

| Table | Holds |
| --- | --- |
| `runs` | One row per check: mode, status, score and level |
| `uploaded_files` | Each ZIP's file name and SHA-256, and the extension's name and version. No file contents |
| `observed_requests` | A summary of each request: run (`baseline`, `old` or `new`), method, scheme, host, port, path and whether decoy data was seen |
| `findings` | Each finding, linked to the request that proves it where there is one |

The database itself refuses misleading results:

- A score can exist only on a completed update check, so a failed run can never be shown as Low.
- An update check cannot be marked completed without a score.
- A failed run must have an error message, and no other run may have one.
- A stored path cannot contain a query string or fragment.

**Version:** the schema is version 2, stored in SQLite's `user_version`. An empty Phase 1 database is upgraded when the backend starts. One that holds data, or has any other version, is left alone: the backend stops and asks you to move the file. Raise the version whenever the schema changes.

## Safety design

Every uploaded extension is treated as hostile.

### Uploads

| Threat | Protection |
| --- | --- |
| File damaged on the way | SHA-256 computed in the browser and again on the server; they must match |
| File damaged before upload | Every entry is read in full to verify its CRC |
| Half-written file | Written to a temporary file, then renamed |
| File changed after upload | Stored hash checked again before analysis |
| Path traversal, symlinks, special files, encrypted or duplicate entries, unusual compression | The whole archive is rejected |
| Names that differ only by case, or that Windows cannot store | The whole archive is rejected |
| Data hidden before, between or after the listed files | The whole archive is rejected |
| ZIP bomb | Limits of 20 MB for each ZIP, 50 MB unpacked, 2000 files, 2000 folders and 1 MB for `manifest.json`. An entry that unpacks to a different size than it claims is rejected |
| A CRX file, or a ZIP without a Manifest V3 `manifest.json` at the top level | Rejected |

A damaged file is rejected with a clear message asking for a fresh copy. Turncoat never repairs a file and then analyses it, and never silently skips an entry. Comments inside a ZIP are allowed, but ignored and never unpacked.

> [!IMPORTANT]
> **What these checks do not prove.** A CRC catches accidental damage, not deliberate tampering: anyone who changes a file can also update its CRC. Matching SHA-256 values show that the server received the same file the browser read. They do not show that the file is genuine or came from the real developer.

Extension names, versions and file names are untrusted text. Control characters are replaced and long values are shortened before they are stored, and the frontend shows them as plain text.

### What is kept

| Data | Kept until |
| --- | --- |
| Uploaded ZIPs and unpacked files | The run ends, whether it succeeds or fails |
| Uploads waiting to be analysed | 1 hour, set by `MAX_WAITING_SECONDS` |
| Recorded headers, bodies and query strings (planned) | The run ends |
| Run times, file names, hashes, extension names and versions, findings and request summaries | Kept in SQLite |

- **After a crash:** the next start deletes every leftover upload and marks unfinished runs as failed.
- **If a file cannot be deleted**, for example because another program has it open, Turncoat logs it. Files of a run that has ended are tried again every minute. Files of a rejected upload, which has no run, wait until the next start.
- **Only run folders are deleted:** those with a Turncoat run ID as their name, directly inside `instance/uploads/`. Links are never followed.
- **Decoy data is masked** if it appears in a stored host or path (planned with traffic capture).

### Running extensions

- Extension code runs only inside the sandbox browser. The backend reads it as text and never imports or executes it.
- Extensions load only in a Playwright persistent context, using `channel="chromium"`, `--load-extension` and `--disable-extensions-except`.
- Each run gets a fresh profile, which is deleted afterwards.
- The decoy password and cookie are fake and have no real value.

> [!WARNING]
> **The sandbox browser is not a security boundary for your computer.** It isolates one test from another. It is not designed to contain an extension that exploits a flaw in the browser. Run unknown real extensions only inside a virtual machine that holds nothing you care about.

### Traffic

- **No request reaches the internet.** During a run the proxy connects only to Turncoat's local test servers. It records every other request and answers it with a stub.
- **Localhost must go through the proxy.** Chromium normally skips the proxy for local addresses. If that happened here, a stolen password sent to `localhost:5002` would be missed.

In a Phase 1 experiment with a simple recording proxy, a preinstalled Playwright 1.66 driving Chromium 159 did send localhost requests through it, from both a content script and a service worker. With Playwright's own localhost handling switched off, those requests bypassed the proxy. That is a different version from the one pinned in `requirements.txt`, so the result must be confirmed again. Phase 4 must therefore set the `<-loopback>` proxy rule explicitly and prove it with an automated test using mitmproxy.

### Local web server

The backend listens only on `127.0.0.1` and rejects two kinds of request:

- **Wrong host:** the `Host` header must be `localhost` or `127.0.0.1` on the app's port. A website therefore cannot reach the backend by pointing its own domain at your computer.
- **Wrong origin:** a request sent by any other website is refused, so a page you visit cannot upload files to Turncoat. Requests without an `Origin` header, such as those from curl, are allowed.

The Vite development server passes API requests on under the backend's own address, and it refuses unknown host names itself.

## Decisions

Agreed with the project owner. Do not change these without asking.

| Topic | Decision | Phase |
| --- | --- | ---: |
| Python version | 3.12 or newer | 1 |
| First-install checks | Never have a score. They report "what it can do" and "what it did" separately | 1 |
| Upload limits | 20 MB for each ZIP, in one config setting. 50 MB unpacked and 2000 files | 2 |
| Deleting files | ZIPs and unpacked files are deleted as soon as a run ends, whether it succeeds or fails. Leftovers from a crash are cleared on the next start | 2 |
| Uploads never analysed | Deleted after 1 hour, in a config setting | 2 |
| Where files may be deleted | Only inside Turncoat's own upload folder | 2 |
| What SQLite keeps | File names, SHA-256 hashes, extension names and versions, run times, findings and request summaries. Names and versions are untrusted text | 2 |
| Recorded traffic | Raw recordings, headers, bodies and query strings are deleted when a run ends | 2 |
| Request summary | Run (`baseline`, `old` or `new`), method, scheme, host, port, path and whether decoy data was seen. The time of each request is not kept | 2 |
| Decoy data in a host or path | Masked before it is stored | 2 |
| `GET /api/runs/{id}/requests` | Kept, and returns only the summary | 2 |
| Who may call the API | Requests from other origins, or with a `Host` other than `localhost` or `127.0.0.1` on the app's port, are refused | 2 |

Decisions about recorded traffic apply from Phase 4, when recording is built. The database and data types already follow them.

## Open decisions

| Topic | Needed by | Status |
| --- | --- | --- |
| Where an extension's "stated purpose" comes from: its manifest description or the user | Phase 3 | Not decided. Proposal: show the manifest description beside the permissions |
| Whether patterns such as `https://*/*` count as access to all websites | Phase 3 | Not decided. Proposal: yes. This changes the scoring, so it needs approval |
| When a queued check starts, and whether it runs in the background | Phase 3 | Not decided |
| How an update check ends before scoring exists. The database cannot complete one without a score, and scoring arrives in Phase 5 | Phase 3 | Not decided |
| Pages visited and waiting time in each run | Phase 4 | Not decided |
| Framework for the local test servers | Phase 4 | Not decided |
