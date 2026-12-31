# Architecture

How Turncoat's parts fit together, and the rules that keep it safe.

> [!NOTE]
> **Status: In development.** Phases 1 to 4 are built: the foundation, safe uploads with integrity checks, file analysis, and sandbox runs with traffic capture on Linux. Comparing behaviour, scoring and reports are planned. See the [roadmap](ROADMAP.md).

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

This is the planned flow. Today an upload goes through `integrity` and is queued. The worker then unpacks it, runs `analysis/files.py`, runs the extension with `sandbox` and `capture`, and saves the findings and a summary of each request. The check ends as "files only", because the behaviour and scoring parts do not exist yet.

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
| `api/` | HTTP endpoints. See the [API contract](API.md) | Health, uploads and reading one check are built. The rest in Phase 5 |
| `integrity/` | Safe upload, hashing, archive checks, extraction and deletion | Built |
| `analysis/files.py` | Turns what the files say into findings, for both modes | Built |
| `analysis/manifest.py` | Reads permissions, websites and scripts from the manifest | Built |
| `analysis/websites.py` | The one rule for what counts as all websites | Built |
| `analysis/purpose.py` | Compares sensitive access with the name and description | Built |
| `analysis/code_checks.py` | Looks for risky patterns in the code, as text | Built |
| `sandbox/machine.py` | Finds out whether this computer can run extensions, and refuses if not | Built |
| `sandbox/runner.py` | Starts each run, ends it when it takes too long, and deletes its files | Built |
| `sandbox/wall.py` | The program inside the private network: starts everything for one run | Built |
| `sandbox/network.py` | Sets up the network without a way out, and watches what avoids the proxy | Built |
| `sandbox/browser.py` | Starts Chromium with its own sandbox on, and does the scripted actions | Built |
| `sandbox/sites.py` | The fake login site and the collector | Built |
| `capture/recorder.py` | Records traffic with mitmproxy, and answers outside requests | Built |
| `capture/summary.py` | Reduces requests to what may be stored, and masks decoy data | Built |
| `capture/monitoring.py` | Findings about traffic that could not be fully recorded | Built |
| `analysis/behaviour.py` | Compares two recordings | Phase 5 |
| `scoring/` | Scores update checks | Phase 5 |
| `db/` | SQLite schema and connection | Built |
| `runs.py` | Starts and ends a run, and always deletes its files | Built |
| `worker.py` | Runs queued checks in the background, one at a time | Built. Does not compare behaviour yet |
| `lock.py` | Stops a second copy from using the same folder | Built |

Two files are shared by all of them: `config.py` holds every port, limit and scoring value, and `models.py` holds the data types.

Functions that are not built yet raise `NotImplementedError`. They never return an empty result, because "no findings" would look like good news.

### Ports

| Service | Port |
| --- | ---: |
| Flask | 5000 |
| Fake login site | 5001 |
| Collector | 5002 |
| WebSocket answerer | 5003 |
| Frontend development server | 5173 |
| mitmproxy | 8080 |

Ports 5001, 5002, 5003 and 8080 are used only inside the sandbox's private network. They are not open on the computer itself.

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
| `runs` | One row per check: mode, status, scope, notice, score and level |
| `uploaded_files` | Each ZIP's file name and SHA-256, and the extension's name and version. No file contents |
| `observed_requests` | A summary of each request: run (`baseline`, `old` or `new`), method, scheme, host, port, path and whether decoy data was seen |
| `findings` | Each finding, linked to the request that proves it where there is one |

The database itself refuses misleading results:

- A completed check must say how much was done: `files_only`, `incomplete` or `full`. No other check has a scope.
- An `incomplete` check must have a notice that says why.
- A score can exist only on a `full` update check, so a failed, files-only or incomplete check can never be shown as Low.
- An update check cannot be marked `full` without a score.
- A failed run must have an error message, and no other run may have one.
- A stored path cannot contain a query string or fragment.

**Version:** the schema is version 4, stored in SQLite's `user_version`. A version 2 or 3 database is upgraded when the backend starts and keeps its data. An empty Phase 1 database is upgraded too. One that holds data, or has any other version, is left alone: the backend stops and asks you to move the file. Raise the version whenever the schema changes.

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
| Browser profiles, the certificate of each run, and recorded headers, bodies and query strings | The run ends, however it ends |
| Run times, file names, hashes, extension names and versions, findings and request summaries | Kept in SQLite |

- **After a crash:** the next start deletes every leftover upload and marks unfinished runs as failed.
- **If a file cannot be deleted**, for example because another program has it open, Turncoat logs it. They are tried again every minute, including the files of a rejected upload.
- **Only run folders are deleted:** those with a Turncoat run ID as their name, directly inside `instance/uploads/`. Links are never followed.
- **Decoy data is masked** if it appears in a stored host or path.

### Reading extension files

- Files are read as text. Nothing in them is imported or executed.
- Every repeat in a search pattern has a limit, so no file can make a search take very long.
- Each kind of finding has its own limit of 100, and what was left out is stated. A flood of server addresses therefore cannot hide a permission or risky code.
- A manifest whose permissions or scripts are malformed fails the check with a clear message. They are never treated as empty.
- Everything taken from a file is cleaned and shortened before it is stored.

[WORKFLOW.md](../WORKFLOW.md#code-checks) lists the checks.

### Running extensions

- Extension code runs only inside the sandbox browser. The backend reads it as text and never imports or executes it.
- Extensions load only in a Playwright persistent context, using `--load-extension` and `--disable-extensions-except`. A run in which Chromium did not accept the extension fails.
- Each run gets a fresh profile, which is deleted afterwards.
- The decoy username, password and cookie are fake, new for each check, and the same for both runs of a check.
- Both runs of a check do the same steps and wait 30 seconds.
- A run that crashes, does not start or takes longer than 2 minutes makes the check fail. So does one that records more than 5000 requests or 50 MB, because dropping the rest would let an extension hide a request behind a flood.
- If this computer cannot build the private network, no extension is started. The check ends as "files only" with a notice that says what is missing.

**Chromium's own sandbox must be on.** Three separate checks make sure of it:

1. Chromium is started by a small script that refuses every option that turns the sandbox off.
2. Before the extension is started, Chromium runs once without it, and its processes are checked.
3. The processes are checked again at the start and the end of the run. Every process that shows a page must be limited by a system call filter.

If any of them fails, the check fails.

> [!WARNING]
> **The sandbox browser is not a security boundary for your computer.** It isolates one test from another. It is not designed to contain an extension that exploits a flaw in the browser. An extension may also be able to read files that your user account can read, although it has no way to send them anywhere. Run unknown real extensions only inside a virtual machine that holds nothing you care about.

### Traffic

- **No request reaches the internet.** The browser, the proxy and the test servers of a run share a private Linux network that has no connection to the outside. This holds even if an extension turns the proxy off.
- **The proxy never forwards.** It connects only to Turncoat's local test servers. It records every other request and answers it itself with an empty reply.
- **Localhost must go through the proxy.** Chromium normally skips the proxy for local addresses. If that happened here, a stolen password sent to `localhost:5002` would be missed. Turncoat sets the `<-loopback>` proxy rule to prevent it.
- **Traffic that avoids the proxy is watched for.** Two kinds of traffic can still go unreported, see [below](#what-cannot-be-recorded). The private network leads to a dead end that Turncoat watches, and the test servers notice requests that did not come through the proxy. At the end of a run, Turncoat sends two requests of its own to prove that recording still works.
- **An extension that avoids the proxy makes the check `incomplete`**, never clean. What was recorded is kept, and a high-risk finding says what happened.
- **HTTPS is readable.** Each run makes its own certificate, which only its own browser accepts. Nothing is installed on the computer.

Automated tests prove this with the pinned Playwright, for page requests, content scripts, service workers and WebSockets. They pass on Linux with Chromium 153, which belongs to that Playwright version, and with Chromium 159.

#### What cannot be recorded

| Traffic | What happens |
| --- | --- |
| WebRTC | Blocked. The server and port are reported, the contents are unknown |
| WebRTC through a relay server over TCP | Blocked. Only the contact is stored, as a `CONNECT` request, and no finding is made |
| WebTransport | Blocked, but it leaves no trace, so it is not reported |
| WebSocket messages from the server | There are none. Outside WebSockets are accepted, but never get a reply |
| Traffic of an extension that turned the proxy off | Blocked. The contact is reported, the contents may be missing |
| Decoy data that was compressed, encrypted or changed | Recorded, but not recognised. Plain text, `%` codes and Base64 are |

Two more things to know when reading results:

- Chromium makes requests of its own, for example to `accounts.google.com`. They are recorded and blocked like all others, and vary from run to run.
- Code that waits for a real answer from a server gets an empty one, so it may do nothing.

Not tested: Windows with WSL2, computers with IPv6, and Ubuntu's AppArmor restriction on private networks.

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
| Stated purpose | The name and description in the manifest. The author writes them, so they may raise a warning but never lower one. A matching word only means no extra warning, and is never shown as "safe" or "explained" | 3 |
| Access to all websites | `<all_urls>`, or any pattern whose host is exactly `*`. The same rule is used for permissions and content scripts | 3 |
| Content scripts | All-websites access in a content script counts even without `host_permissions` | 3 |
| Optional permissions | Reported but not scored. One that becomes required counts as new | 3 |
| When a check starts | Right after upload, in a background worker, one check at a time | 3 |
| Checks before scoring exists | Can complete with no score and no level, marked "files only". Never shown as 0 or Low | 3 |
| Many findings | Limited separately for each type | 3 |
| `GET /api/runs/{id}` | Built in Phase 3 instead of Phase 5, so results can be read | 3 |
| Pages in each run | A login form, a profile page with fake personal data, and a second page. Old and new versions get the same steps | 4 |
| Waiting time in each run | 30 seconds | 4 |
| Framework for the local test servers | Flask | 4 |
| Outside requests | Recorded and answered locally. Never forwarded | 4 |
| A run that crashes or times out | The check is marked failed, never "no traffic" | 4 |
| Where extensions can be run | Linux, and Windows with WSL2 as the demo target. Windows and macOS alone get file checks only, with a clear message | 4 |
| Linux that blocks private networks | File results only, with setup instructions. Never run without protection | 4 |
| An extension that turns the proxy off | The check is incomplete, never clean. Everything recorded is kept, and "tried to turn off monitoring" is a high-risk finding | 4 |
| WebRTC | Blocked. The attempt is reported as contact that Turncoat cannot read | 4 |
| Chromium's own sandbox | Must be on. Otherwise Turncoat refuses to run, and a test checks this | 4 |
| pyroute2 0.9.8 | Added as a dependency on Linux only | 4 |

## Open decisions

| Topic | Needed by | Status |
| --- | --- | --- |
| How to tell Chromium's own requests from the extension's, so that they never count as "contacts a new server" | Phase 5 | Not decided |
| Whether an update check that is `incomplete` gets advice or a level of its own | Phase 5 | Not decided |
