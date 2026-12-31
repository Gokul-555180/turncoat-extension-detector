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
> **Status: In development.** Phases 1 to 4 of 7 are built. You can upload ZIP files, and Turncoat checks that they are safe to unpack and reads their files for permissions, website access and risky code. On Linux it also runs each extension in a closed-off test browser and records its traffic. **It does not compare that traffic or give a score yet.** Results are "files only" and can be read through the [API](docs/API.md#get-apirunsid), because the report page does not exist yet. Everything else here describes the planned design.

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

The test browser has no way to reach the internet. Every outside request is recorded and answered on your computer.

[WORKFLOW.md](WORKFLOW.md) explains every step in detail.

## Setup

You need:

- [Python](https://www.python.org/downloads/) 3.12 or newer
- [Node.js](https://nodejs.org/) 22.12 or newer (20.19 or newer in the 20 series also works)

These steps have been run on Linux. The Windows and macOS versions have not been tested yet.

What works depends on your system:

| System | File checks | Running extensions |
| --- | --- | --- |
| Linux | Yes | Yes, if [the check](#6-prepare-the-test-browser) passes |
| Windows with WSL2 | Yes | Expected to work, [not tested yet](#windows-with-wsl2) |
| Windows or macOS alone | Yes | No. Results say that only the files were checked |

If your computer cannot run extensions safely, Turncoat checks the files only and says what is missing. It never runs an extension with less protection.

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

The tests that run extensions are skipped, with the reason, on a computer that cannot do that.

### 6. Prepare the test browser

Linux only. Without this step, Turncoat checks files only.

Download the browser that belongs to Playwright. The command may ask for your password, because it also installs system packages:

```bash
.venv/bin/python -m playwright install --with-deps chromium
```

This download command has not been tested by the project yet. The same browser version, downloaded another way, passed the tests.

Then check whether this computer can run extensions:

```bash
.venv/bin/python -m backend.sandbox
```

It tests each requirement, builds the closed-off network and starts the browser once, without an extension. Every line should say `OK`. Otherwise it says `MISSING`, what is missing and, for the usual causes, the command that fixes it.

On recent Ubuntu versions, a security setting can block the private networks Turncoat needs. The check then prints a command that allows them **for every program** until the next restart. That makes Ubuntu's protection a little weaker, so decide whether you want it. This case has not been tested on a real Ubuntu desktop.

### Windows with WSL2

> [!WARNING]
> **Not tested yet.** Nobody has followed these steps on a Windows computer. This warning stays until they are confirmed.

WSL2 runs a real Linux inside Windows. Turncoat runs completely inside it, and you open it in your normal Windows browser.

1. In PowerShell, opened as administrator, install Ubuntu 24.04. Restart if Windows asks, then choose a username and password for Ubuntu:

   ```powershell
   wsl --install -d Ubuntu-24.04
   ```

2. Check that it says version 2:

   ```powershell
   wsl --list --verbose
   ```

3. Open **Ubuntu 24.04** from the Start menu. Type everything from here on in that window. Install the basic tools:

   ```bash
   sudo apt update && sudo apt install -y git python3-venv
   ```

4. Install Node.js 22.12 or newer inside Ubuntu, following [nodejs.org](https://nodejs.org/en/download). Ubuntu's own package is too old.

5. Go to your Linux home folder. A folder under `/mnt/c` is slower and handles file permissions differently:

   ```bash
   cd ~
   ```

6. Follow the Linux commands in steps [1](#1-get-the-code), [2](#2-install-the-backend), [3](#3-install-the-frontend) and [6](#6-prepare-the-test-browser). Go on when every line of the check says `OK`.

7. Start both parts as in [step 4](#4-start-both-parts), in two Ubuntu windows, and open <http://127.0.0.1:5173> in your Windows browser.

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

## Features

| Feature | What it does | Status |
| --- | --- | --- |
| Upload integrity | Confirm each file arrived intact, and reject damaged or unsafe ZIP files | Built |
| File analysis | Find permissions, website access, server addresses and risky code without running it | Built |
| Identical test runs | Repeat the same actions in a fresh Chromium profile each time | Built, Linux only |
| Traffic recording | Record outgoing requests and stop any from reaching the internet | Built, Linux only. See [what it cannot record](#limitations) |
| Avoided recording | Report an extension that sends traffic around the recorder, and mark the check incomplete | Built, Linux only |
| Decoy data detection | Look for the fake password and cookie in outgoing requests, as plain text and Base64 | Built, Linux only. Not reported as a finding until Phase 5 |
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
| Chromium | Test browser, using the build that belongs to Playwright |
| Linux namespaces | Close the test browser off from the internet |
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
| 4. Sandbox runs and traffic capture | Complete |
| 5. Comparison and scoring | Planned |
| 6. Frontend | Planned |
| 7. Hardening and demo | Planned |

[docs/ROADMAP.md](docs/ROADMAP.md) says when each phase counts as done.

## Limitations

- **Delayed attacks:** code that waits for days, or for a command from its server, may be missed.
- **Hidden data:** scrambled, compressed or encrypted data may not be detected.
- **Traffic that is blocked but not readable:** for WebRTC, Turncoat sees that a server was contacted but not what would have been sent. WebTransport is blocked and leaves no trace at all, so it is not reported.
- **Running extensions needs Linux.** Everywhere else, only the files are checked.
- **The test can be noticed:** an extension can find out that it runs in a test browser or that the internet is missing, and behave well.
- **Reading code is not proof:** the file analysis looks for known patterns in text. A determined author can write code that none of them recognise, and harmless code can match.
- **Stated purpose can be gamed:** a first-install check warns when the extension's name and description do not mention a reason for its access. The author writes both, so they can add keywords to avoid the warning. No warning does not mean the access is justified.
- **Limited coverage:** only the pages and actions in the test are exercised. The extension's own popup is never opened.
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
- Run unknown real extensions only inside a virtual machine. The sandbox blocks the network, but it is not a security boundary for your computer: an extension with access to files can read those your user account can read, although it cannot send them anywhere. WSL2 does not count as such a virtual machine, because it can open your Windows files.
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
