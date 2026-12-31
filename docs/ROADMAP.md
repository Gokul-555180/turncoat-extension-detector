# Roadmap

Seven phases, built in order. Each one is finished and checked before the next begins.

| Phase | Scope | Status |
| --- | --- | --- |
| 1. Architecture and foundation | Folders, data types, database, health endpoint, samples | Complete |
| 2. Safe upload and integrity checks | Hashing, archive checks, safe extraction, deletion | Complete |
| 3. File analysis | Manifest and code for both modes, background worker, `GET /api/runs/{id}` | Complete |
| 4. Sandbox runs and traffic capture | Chromium, mitmproxy, local test servers, on Linux | Complete |
| 5. Comparison and scoring | Behaviour, first-install results, score, history | Planned |
| 6. Frontend | Upload, progress, report and history pages | Planned |
| 7. Hardening and demo | End-to-end tests, documentation, demo | Planned |

Release dates: Not decided.

## Done when

1. **Architecture and foundation.** A fresh clone installs, the backend starts, the frontend shows the health response and `pytest` passes.
2. **Safe upload and integrity checks.** Both sample ZIPs are accepted with matching hashes, and a test proves that each kind of bad archive is rejected with a clear message: damaged, path traversal, symlink, encrypted, duplicate entry and over each limit.
3. **File analysis.** Comparing Notes 1 and 2 reports exactly the new `cookies` permission, the new access to all websites and the new server address. Each first-install code check has one test that triggers it and one that does not.
4. **Sandbox runs and traffic capture.** Tests prove that localhost requests from both a content script and a service worker are captured, that outside requests are stubbed and recorded, and that profiles are deleted even when a run fails.
5. **Comparison and scoring.** The Notes update scores 100 (High) with evidence, comparing Notes 1 with itself scores 0, a first-install check returns its two lists without a score, and past runs can be read back.
6. **Frontend.** Both modes can be completed in the browser, from upload to report, and errors are shown clearly.
7. **Hardening and demo.** End-to-end tests pass for both modes, and the documented setup and demo have been followed from a fresh clone: with extensions running on Linux and on Windows with WSL2, and with file checks only on Windows and macOS.
