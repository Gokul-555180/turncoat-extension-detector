# AGENTS.md

Guidance for anyone, human or coding agent, working on Turncoat.

## Project goal

Turncoat detects malicious browser extension updates by comparing how the old and new versions behave. It is a local web app: not hosted online, not a mobile app and not a browser extension.

It should stay small, open and explainable, with evidence for every finding.

**Status: In development.** No application code exists yet. Describe unbuilt features as planned, and never document results or commands that have not been tested.

Read these before making changes:

- [README.md](README.md): overview, scoring and limitations
- [WORKFLOW.md](WORKFLOW.md): how each step works
- [TECHNOLOGIES.md](TECHNOLOGIES.md): what each technology is for

## Proposed folder structure

This is a starting point and may change as the project is built.

```text
turncoat-extension-detector/
├── app.py                   Flask routes: /, /analyse, /report
├── turncoat/
│   ├── extract.py           Safe ZIP extraction and manifest checks
│   ├── static_compare.py    Permissions, website access, server addresses
│   ├── sandbox.py           Playwright runs in fresh Chromium profiles
│   ├── capture.py           mitmproxy recording
│   ├── behaviour.py         Comparison of the two recordings
│   ├── scoring.py           Risk score and level
│   └── report.py            Report data, evidence and advice
├── templates/               Upload and report pages
├── test_servers/
│   ├── fake_login/          Fake login site, port 5001
│   └── attacker/            Local attacker server, port 5002
├── test_extensions/
│   ├── notes_v1/            Harmless version
│   └── notes_v2/            Version that sends the fake password
├── tests/                   Automated tests
├── .gitignore
├── README.md
├── WORKFLOW.md
├── TECHNOLOGIES.md
├── AGENTS.md
└── CLAUDE.md
```

## Build order

Finish and check each stage before starting the next.

1. **Test extensions.** Create `.gitignore` first, covering everything listed under [Safety rules](#safety-rules). Then build both versions of Notes. Version 1 uses only `storage`. Version 2 adds `cookies` and all-websites access, reads the fake password on the fake login page and sends it to the attacker server.
2. **Static comparison.** Extract archives safely, check each `manifest.json`, and find new permissions, website access and server addresses.
3. **Sandbox and capture.** Build the local test servers, run both versions with identical actions and record their traffic. Confirm that localhost traffic passes through mitmproxy before relying on any recording.
4. **Scoring.** Compare the two recordings and apply the values below.
5. **Dashboard.** Build the upload page and the report.

The finished demo should rate the Notes update as High risk.

## Fixed values

Keep these the same in the code and in every document.

| Service | Port |
| --- | ---: |
| Flask | 5000 |
| Fake login site | 5001 |
| Attacker server | 5002 |
| mitmproxy | 8080 |

| Category, counted once and only if new | Points |
| --- | ---: |
| Sensitive permission: `cookies`, `webRequest`, `scripting`, `tabs`, `history` or `clipboardRead` | 15 |
| Access to all websites: `<all_urls>` or `*://*/*` | 15 |
| Contacts a new server: new host or port | 20 |
| Sends decoy data, as plain text or Base64 | 50 |

Levels: 0–29 Low, 30–59 Medium, 60–100 High.

Never present Low as "safe". It means nothing suspicious was seen in this test.

## Code style

- Write clean, readable Python. Prefer simple code over clever code.
- Give each function one job and a descriptive name.
- Keep scoring values and ports in one place, not scattered through the code.
- Add comments where the reason is not obvious, not to repeat the code.
- Show clear error messages. Do not hide failures: an incomplete test run must never appear as Low risk.

## Safety rules

- Use only fake data and the project's own test extensions.
- Keep all test traffic on localhost.
- Never run real malware or use real accounts.
- Never commit certificates, keys, browser profiles or uploaded files.
- Treat every uploaded archive as untrusted. Block path traversal and oversized archives.
- Never execute extension code outside the test browser.

## Ask first

Ask before adding dependencies or changing the scoring.

If something is not specified, do not guess. Write "Not decided" in the documentation and raise the question.
