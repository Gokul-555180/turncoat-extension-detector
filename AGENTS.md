# AGENTS.md

Guidance for anyone, human or coding agent, working on Turncoat.

## Project goal

Turncoat is a local web app that checks Chrome extensions (Manifest V3 only) for risky behaviour. It is not hosted online, not a mobile app and not a browser extension. It has two modes:

- **Update check:** old and new ZIP. Finds what the new version can do, and does, that the old one did not. Has a score.
- **First-install check:** one ZIP, compared with a clean browser. Reports "what it can do" and "what it did" separately. **Never give it a score.**

It should stay small, open and explainable, with evidence for every finding.

**Status: In development.** Phases 1 to 4 are built. Phase 5, comparison and scoring, is next. Describe unbuilt features as planned, and never document results or commands that have not been tested.

Read these before making changes:

- [README.md](README.md): overview, scoring and limitations
- [WORKFLOW.md](WORKFLOW.md): how each step works
- [TECHNOLOGIES.md](TECHNOLOGIES.md): what each technology is for
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): modules, data flow, safety design, and every decision made or still open
- [docs/API.md](docs/API.md): the API contract
- [docs/ROADMAP.md](docs/ROADMAP.md): the seven phases and when each is done

## Folder structure

```text
turncoat-extension-detector/
├── backend/
│   ├── __init__.py          App factory
│   ├── __main__.py          Starts the server
│   ├── config.py            Ports, limits and scoring values
│   ├── models.py            Data types passed between modules
│   ├── runs.py              Starts and ends runs, and deletes their files
│   ├── worker.py            Runs queued checks in the background, one at a time
│   ├── lock.py              Allows only one running copy
│   ├── api/                 HTTP endpoints
│   ├── integrity/           Safe upload, hashing, extraction and deletion
│   ├── analysis/            File analysis and comparison
│   ├── sandbox/             Playwright runs in fresh profiles, without internet (Linux)
│   ├── capture/             mitmproxy recording and request summaries
│   ├── scoring/             Update score
│   ├── db/                  SQLite schema and connection
│   └── tests/               Automated tests
├── frontend/                React, TypeScript and Vite
├── samples/                 Notes versions 1 and 2
├── docs/                    Architecture, API and roadmap
├── instance/                Database, lock file and uploads (created when needed, not in git)
├── requirements.txt         Pinned Python dependencies
└── pytest.ini
```

## Commands

Run from the project folder. On Windows, use `.venv\Scripts\python` instead of `.venv/bin/python`.

| Task | Command |
| --- | --- |
| Start the backend | `.venv/bin/python -m backend` |
| Run the tests | `.venv/bin/python -m pytest` |
| Check whether extensions can be run here | `.venv/bin/python -m backend.sandbox` |
| Start the frontend | `npm run dev` in `frontend/` |
| Check and build the frontend | `npm run build` in `frontend/` |

Set `TURNCOAT_PORT` in both terminals to move the backend off port 5000.

## Build order

Work on one phase at a time, in the order given in [docs/ROADMAP.md](docs/ROADMAP.md). Finish and check each phase before starting the next. The finished demo should rate the Notes update as High risk.

## Fixed values

Keep these the same in the code and in every document.

| Service | Port |
| --- | ---: |
| Flask | 5000 |
| Fake login site | 5001 |
| Collector | 5002 |
| WebSocket answerer, sandbox only | 5003 |
| Frontend development server | 5173 |
| mitmproxy | 8080 |

The score is for update checks only.

| Category, counted once and only if new | Points |
| --- | ---: |
| Sensitive permission: `cookies`, `webRequest`, `scripting`, `tabs`, `history` or `clipboardRead` | 15 |
| Access to all websites: `<all_urls>` or any pattern whose host is exactly `*`, in permissions or content scripts | 15 |
| Contacts a new server: new host or port | 20 |
| Sends decoy data, as plain text or Base64 | 50 |

Levels: 0–29 Low, 30–59 Medium, 60–100 High.

Upload limits: 20 MB for each ZIP, 50 MB unpacked, 2000 files, 1 MB for `manifest.json`. Uploads that are never analysed are deleted after 1 hour.

Browser runs: 30 seconds of waiting, at most 2 minutes for each run. A run that crashes or times out makes the check fail.

Until Phase 5, a check completes as "files only", or as "incomplete" when the extension avoided the recorder. Neither has a score or a level. Never show them as 0, Low or clean.

Never present Low as "safe". It means nothing suspicious was seen in this test.

## Code style

- Write clean, readable Python. Prefer simple code over clever code.
- Give each function one job and a descriptive name.
- Keep scoring values, limits and ports in `backend/config.py`, not scattered through the code.
- Pass data between modules with the types in `backend/models.py`.
- Unbuilt functions raise `NotImplementedError`. They never return an empty result.
- Add comments where the reason is not obvious, not to repeat the code.
- Show clear error messages. Do not hide failures: an incomplete test run must never appear as Low risk.

## Safety rules

- Use only fake data and the project's own sample extensions.
- Keep the `Host` and `Origin` checks in `backend/api/guard.py` on every endpoint.
- Run extensions only through `run_in_sandbox` in `backend/sandbox/machine.py`. If the private network cannot be built, check files only. Never run an extension with less protection.
- Never start Chromium with its own sandbox off, and never remove the checks for it.
- Keep all test traffic on localhost. The proxy must never forward a request to the internet.
- Never run real malware or use real accounts.
- Never commit certificates, keys, browser profiles or uploaded files.
- Treat every uploaded extension as hostile. Reject damaged or unsafe archives; never repair them or silently skip a file.
- Delete uploaded and unpacked files when a run ends, however it ends. Open runs only with `open_run` in `backend/runs.py`, which does this.
- Never delete anything outside `instance/uploads/`.
- Store only a summary of each request, never headers, bodies or query strings. Mask decoy data in hosts and paths.
- Treat extension names, versions and file names as untrusted text.
- Never import or execute extension code outside the sandbox browser.
- Show captured data as plain text, never as HTML or links.

## Ask first

Ask before adding dependencies or changing the scoring.

If something is not specified, do not guess. Write "Not decided" in the documentation and raise the question.
