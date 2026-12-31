<div align="center">

# Turncoat

**Catch the update that turns your browser extension against you.**

![Status: in development](https://img.shields.io/badge/status-in_development-orange)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?logo=flask&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-2EAD33)

[How it works](#how-it-works) ·
[Features](#features) ·
[Sample report](#sample-report) ·
[Roadmap](#roadmap) ·
[Limitations](#limitations) ·
[Documentation](#documentation)

</div>

Turncoat detects malicious browser extension updates by comparing how the old and new versions behave. It is a web app that runs locally on your computer and opens in your browser.

> [!NOTE]
> **Status: In development.** Turncoat is not built yet. These documents describe the planned design. Setup instructions will be added once there is a working version to install.

## The problem

Browser extensions update automatically. A trusted extension can turn malicious overnight if its developer's account is hijacked or it is sold to someone else.

The user usually approved it once and does not check it again. Turncoat is designed to answer one question: **what does the new version do that the old one did not?**

## How it works

Upload the old and new versions of an extension. Turncoat will compare their code, run each one through the same actions in a fresh test browser, and report what changed.

```mermaid
flowchart LR
    A["Upload old and<br/>new versions"] --> B["Compare<br/>the code"]
    B --> C["Run the<br/>old version"]
    C --> D["Run the<br/>new version"]
    D --> E["Compare<br/>behaviour"]
    E --> F["Score and<br/>report"]
```

During each run, the test browser logs in to a fake website with a decoy password and a decoy cookie. If the new version sends either one anywhere the old version did not, Turncoat will flag it and show the evidence.

[WORKFLOW.md](WORKFLOW.md) explains every step in detail.

## Features

All features are planned.

| Feature | What it will do |
| --- | --- |
| Safe extraction | Unpack uploaded ZIP files while blocking path traversal and oversized archives |
| Static comparison | Find newly added permissions, website access and server addresses without running the code |
| Identical test runs | Put both versions through the same actions, each in a fresh Chromium profile |
| Traffic recording | Record every outgoing request made during each run |
| Decoy data detection | Look for the fake password and cookie in outgoing requests, as plain text and Base64 |
| Explainable risk score | Give a score from 0 to 100, built from four fixed categories |
| Evidence report | Show the address, time and data sent for suspicious requests, with advice |

### Risk score

Each category counts once, and only if it is new in the new version. These are initial values and may be adjusted.

| Category | Points |
| --- | ---: |
| New sensitive permission: `cookies`, `webRequest`, `scripting`, `tabs`, `history` or `clipboardRead` | 15 |
| New access to all websites: `<all_urls>` or `*://*/*` | 15 |
| Contacts a new server: new host or port | 20 |
| Sends decoy data | 50 |

| Score | Level |
| --- | --- |
| 0–29 | Low |
| 30–59 | Medium |
| 60–100 | High |

**Low does not mean safe.** It means nothing suspicious was seen in this test.

## Tech stack

| Technology | Role |
| --- | --- |
| Python | Core analysis |
| Flask | Web interface |
| Playwright | Automates the browser so both versions get identical actions |
| Chromium | Test browser, using the build bundled with Playwright |
| mitmproxy | Records outgoing traffic |
| JavaScript and HTML | Test extensions and the fake login page |

[TECHNOLOGIES.md](TECHNOLOGIES.md) explains why each one was chosen.

## Sample report

> [!IMPORTANT]
> **This is an example, not real output.** It illustrates the planned report using the demo scenario below. The time and wording are placeholders.

**Notes: version 1 → version 2**

**Risk score: 100 / 100 · High**

| Finding | Detail | Points |
| --- | --- | ---: |
| New sensitive permission | `cookies` | 15 |
| New access to all websites | `<all_urls>` | 15 |
| Contacts a new server | `localhost:5002` | 20 |
| Sends decoy data | Fake password | 50 |

**Evidence**

| Address | Time | Data sent |
| --- | --- | --- |
| `http://localhost:5002` | 12:00:00 | Fake password, found as plain text |

**Advice:** Do not use this update. Remove the extension if it has already been installed.

## Demo scenario

The planned demo uses a purpose-built test extension called **Notes**.

| | Version 1 | Version 2 |
| --- | --- | --- |
| Permissions | `storage` | `storage`, `cookies` |
| Website access | None | All websites |
| Behaviour | Harmless | Reads the fake password on the fake login page and sends it to the local attacker server |

**Expected result: High risk.** The attacker server is a second local server that is part of the test setup. Nothing leaves the computer.

## Roadmap

| Stage | Scope | Status |
| --- | --- | --- |
| 1. Test extensions | Both versions of Notes | Planned |
| 2. Static comparison | Safe extraction, manifest checks and code comparison | Planned |
| 3. Sandbox and capture | Local test servers, automated browser runs and traffic recording | Planned |
| 4. Scoring | Behaviour comparison and risk score | Planned |
| 5. Dashboard | Upload page and report | Planned |

Release dates: Not decided.

## Limitations

- **Delayed attacks:** code that waits for days, or for a command from its server, may be missed.
- **Hidden data:** scrambled or encrypted data may not be detected.
- **Limited coverage:** only the pages and actions in the test are exercised.
- **Manifest V3 only:** both extension versions must use Manifest V3.

## Prior work

Turncoat builds on ideas that others have already explored.

| Work | What it is |
| --- | --- |
| [You've Changed: Detecting Malicious Browser Extensions through their Update Deltas](https://kapravelos.com/publications/extensiondeltas-CCS20.pdf) (2020) | A study of extension update differences |
| [XtLens](https://arxiv.org/abs/2612.36273) (2026) | Dynamic analysis of extensions with decoy credentials |
| [Extuno](https://extuno.com/how-it-works) | A commercial service that includes version comparison |

Turncoat's focus is to be small, open and explainable, with evidence for every finding.

## Safety

- Use only fake data and the project's own test extensions.
- Keep all test traffic on localhost.
- Never run real malware or use real accounts.
- Never commit certificates, keys, browser profiles or uploaded files.

## Documentation

| Document | Contents |
| --- | --- |
| [WORKFLOW.md](WORKFLOW.md) | Each step in plain English, with architecture and sequence diagrams |
| [TECHNOLOGIES.md](TECHNOLOGIES.md) | What each technology does and why it was chosen |
| [AGENTS.md](AGENTS.md) | Project structure, build order and rules for contributors and coding agents |
