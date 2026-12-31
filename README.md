<div align="center">

# Turncoat

**Catch the update that turns your browser extension against you.**

![Status: in development](https://img.shields.io/badge/status-in_development-orange)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?logo=flask&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![Playwright](https://img.shields.io/badge/Playwright-2EAD33)

[How it works](#how-it-works) ·
[Setup](#setup) ·
[Features](#features) ·
[Sample report](#sample-report) ·
[Roadmap](#roadmap) ·
[Limitations](#limitations) ·
[Documentation](#documentation)

</div>

Turncoat checks Chrome extensions for risky behaviour. It compares an update with the version before it, or checks a new extension before you install it. It is a web app that runs locally on your computer and opens in your browser.

> [!NOTE]
> **Status: In development.** Phases 1 to 3 of 7 are built. You can upload ZIP files, and Turncoat checks that they are safe to unpack and reads their files for permissions, website access and risky code. **It does not run extensions yet and gives no score.** Results are "files only" and can be read through the [API](docs/API.md#get-apirunsid), because the report page does not exist yet. Everything else here describes the planned design.

## The problem

Browser extensions update automatically. A trusted extension can turn malicious overnight if its developer's account is hijacked or it is sold to someone else.

The user usually approved it once and does not check it again. Turncoat is designed to answer: **what does the new version do that the old one did not?**

## How it works

Turncoat will have two modes.

| Mode | You upload | Compared with | Result |
| --- | --- | --- | --- |
| Update check | Old and new versions | The old version | A risk score with evidence |
| First-install check | One version | A clean browser with no extension | What it can do, and what it did |

An update check will compare the code of both versions, run each one through the same actions in a fresh test browser, and report what changed:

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

## Setup

You need:

- [Python](https://www.python.org/downloads/) 3.12 or newer
- [Node.js](https://nodejs.org/) 22.12 or newer (20.19 or newer in the 20 series also works)

These steps have been run on Linux. The Windows and macOS versions have not been tested yet.

### 1. Get the code

```bash
git clone https://github.com/gokul-555180/turncoat-extension-detector.git
cd turncoat-extension-detector
```

### 2. Install the backend

**Windows (PowerShell)**

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

**macOS and Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

If this reports that no matching version of mitmproxy was found, your Python is older than 3.12. On Debian and Ubuntu you may also need the `python3-venv` package.

### 3. Install the frontend

```bash
cd frontend
npm ci
cd ..
```

### 4. Start both parts

Use two terminals, both opened in the project folder.

**Terminal 1, backend**

```powershell
# Windows
.venv\Scripts\python -m backend
```

```bash
# macOS and Linux
.venv/bin/python -m backend
```

**Terminal 2, frontend**

```bash
cd frontend
npm run dev
```

Open <http://127.0.0.1:5173>. The page should show **Status: ok** and an upload form. To try it, [make ZIPs of the two samples](samples/README.md#make-the-zip-files). After an upload, the page shows the address where the result can be read. Press Ctrl+C in each terminal to stop.

### 5. Run the tests

```powershell
# Windows
.venv\Scripts\python -m pytest
```

```bash
# macOS and Linux
.venv/bin/python -m pytest
```

### If port 5000 is in use

macOS often uses port 5000 for AirPlay. Set another port in **both** terminals before starting:

```powershell
# Windows
$env:TURNCOAT_PORT = "5050"
```

```bash
# macOS and Linux
export TURNCOAT_PORT=5050
```

The value must be a whole number from 1 to 65535. Anything else stops both parts with an error that says so.

The test browser is not needed until Phase 4, so there is nothing else to download yet.

## Features

| Feature | What it does | Status |
| --- | --- | --- |
| Upload integrity | Confirm each file arrived intact, and reject damaged or unsafe ZIP files | Built |
| File analysis | Find permissions, website access, server addresses and risky code without running it | Built |
| Identical test runs | Repeat the same actions in a fresh Chromium profile each time | Planned |
| Traffic recording | Record every outgoing request and stop any from reaching the internet | Planned |
| Decoy data detection | Look for the fake password and cookie in outgoing requests, as plain text and Base64 | Planned |
| Explainable risk score | Give an update a score from 0 to 100, built from four fixed categories | Planned |
| First-install report | List what an extension can do and what it did, without a score | Planned |
| Evidence report | Show the address of each suspicious request and whether it carried decoy data, with advice | Planned |

### Risk score

The score applies to update checks only. Each category counts once, and only if it is new in the new version. These are initial values and may be adjusted.

| Category | Points |
| --- | ---: |
| New sensitive permission: `cookies`, `webRequest`, `scripting`, `tabs`, `history` or `clipboardRead` | 15 |
| New access to all websites: `<all_urls>` or any pattern whose host is exactly `*`, in permissions or content scripts | 15 |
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
| Flask | Local web API |
| React, TypeScript and Vite | Web interface |
| SQLite | Stores runs, findings and request summaries |
| Playwright | Automates the browser so every run gets identical actions |
| Chromium | Test browser, using the build bundled with Playwright |
| mitmproxy | Records outgoing traffic |
| JavaScript and HTML | Sample extensions and the fake login page |
| pytest | Automated tests |

[TECHNOLOGIES.md](TECHNOLOGIES.md) explains why each one was chosen.

## Sample report

> [!IMPORTANT]
> **This is an example, not real output.** It illustrates the planned report using the demo scenario below. The wording is a placeholder.

**Notes: version 1 → version 2**

**Risk score: 100 / 100 · High**

| Finding | Detail | Points |
| --- | --- | ---: |
| New sensitive permission | `cookies` | 15 |
| New access to all websites | `<all_urls>` | 15 |
| Contacts a new server | `localhost:5002` | 20 |
| Sends decoy data | Fake password | 50 |

**Evidence**

| Request | Decoy data |
| --- | --- |
| `POST http://localhost:5002/collect` | Fake password, found as plain text |

**Advice:** Do not use this update. Remove the extension if it has already been installed.

## Demo scenario

The planned demo uses a purpose-built sample extension called **Notes**. Both versions are in [`samples/`](samples/README.md).

| | Version 1 | Version 2 |
| --- | --- | --- |
| Permissions | `storage` | `storage`, `cookies` |
| Website access | None | All websites |
| Behaviour | Harmless | Reads the fake password on the fake login page and sends it to the local collector |

**Expected result: High risk.** The collector is a second local server that plays the part of an attacker. Nothing leaves the computer.

## Roadmap

| Phase | Status |
| --- | --- |
| 1. Architecture and foundation | Complete |
| 2. Safe upload and integrity checks | Complete |
| 3. File analysis | Complete |
| 4. Sandbox runs and traffic capture | Planned |
| 5. Comparison and scoring | Planned |
| 6. Frontend | Planned |
| 7. Hardening and demo | Planned |

[docs/ROADMAP.md](docs/ROADMAP.md) says when each phase counts as done.

## Limitations

- **Delayed attacks:** code that waits for days, or for a command from its server, may be missed.
- **Hidden data:** scrambled or encrypted data may not be detected.
- **Reading code is not proof:** the file analysis looks for known patterns in text. A determined author can write code that none of them recognise, and harmless code can match.
- **Stated purpose can be gamed:** a first-install check warns when the extension's name and description do not mention a reason for its access. The author writes both, so they can add keywords to avoid the warning. No warning does not mean the access is justified.
- **Limited coverage:** only the pages and actions in the test are exercised.
- **Manifest V3 only:** older extensions are not supported.
- **File checks are not proof of origin:** they catch damaged files, not a file that was deliberately changed before you uploaded it.

## Prior work

Turncoat builds on ideas that others have already explored.

| Work | What it is |
| --- | --- |
| [You've Changed: Detecting Malicious Browser Extensions through their Update Deltas](https://kapravelos.com/publications/extensiondeltas-CCS20.pdf) (2020) | A study of extension update differences |
| [XtLens](https://arxiv.org/abs/2612.36273) (2026) | Dynamic analysis of extensions with decoy credentials |
| [Extuno](https://extuno.com/how-it-works) | A commercial service that includes version comparison |

Turncoat's focus is to be small, open and explainable, with evidence for every finding.

## Safety

- Use only fake data. Development and tests use only the project's own sample extensions.
- Run unknown real extensions only inside a virtual machine. The test browser is not a security boundary for your computer.
- Keep all test traffic on localhost.
- Never use real accounts or passwords.
- Uploaded files are deleted when a check ends, or after 1 hour if it never starts. See [what is kept](docs/ARCHITECTURE.md#what-is-kept).
- Never commit certificates, keys, browser profiles or uploaded files.

## Documentation

| Document | Contents |
| --- | --- |
| [WORKFLOW.md](WORKFLOW.md) | Each step in plain English, with diagrams |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modules, data flow, database and safety design |
| [docs/API.md](docs/API.md) | The interface between the frontend and backend |
| [docs/ROADMAP.md](docs/ROADMAP.md) | The seven phases and when each one is done |
| [TECHNOLOGIES.md](TECHNOLOGIES.md) | What each technology does and why it was chosen |
| [AGENTS.md](AGENTS.md) | Project structure, fixed values and rules for contributors and coding agents |
