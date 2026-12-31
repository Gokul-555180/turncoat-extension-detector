# Workflow

How Turncoat will turn an uploaded extension into a report. The main path is an update check. [First-install checks](#first-install-check) reuse the same steps with a different baseline.

> [!NOTE]
> **Status: In development.** Steps 1 to 3, and step 2 of the [first-install check](#first-install-check), are built. A check ends after them, marked "files only", with no score and no level. The rest of this document, including the diagrams, describes the planned design. See the [roadmap](docs/ROADMAP.md).

[System architecture](#system-architecture) ·
[User journey](#user-journey) ·
[Step by step](#step-by-step) ·
[First-install check](#first-install-check) ·
[Full sequence](#full-sequence) ·
[Open decisions](#open-decisions) ·
[Back to README](README.md)

## System architecture

Everything runs on the user's computer. The number beside a component is its planned local port.

```mermaid
flowchart LR
    User(["User's<br/>browser"])

    subgraph app["Turncoat"]
        direction TB
        React["React<br/>frontend"] <--> Flask["Flask<br/>5000"]
        Flask <-->|"job and result"| Analyser["Analyser"]
    end

    subgraph sandbox["Test environment"]
        direction TB
        Playwright["Playwright"] -->|"scripted actions"| Chromium["Chromium"]
        Chromium -->|"all requests"| Proxy["mitmproxy<br/>8080"]
    end

    subgraph servers["Local test servers"]
        direction TB
        Login["Fake login site<br/>5001"] ~~~ Collector["Collector<br/>5002"]
    end

    User <-->|"files, report"| app
    app -->|"start run"| sandbox
    sandbox -.->|"recordings"| app
    sandbox -->|"via mitmproxy"| servers
```

| Component | Responsibility | Port |
| --- | --- | ---: |
| React frontend | Upload page and report. Uses port 5173 during development | – |
| Flask | Receives uploads, starts the analysis and returns results | 5000 |
| Analyser | The Python packages that check, compare and score. See [Architecture](docs/ARCHITECTURE.md#modules) | – |
| Playwright | Opens Chromium and performs the scripted actions | – |
| Chromium | Runs one extension version at a time in a fresh profile | – |
| mitmproxy | Records every outgoing request from the test browser | 8080 |
| Fake login site | Gives the extension a login page to interact with | 5001 |
| Collector | Plays the part of an attacker's server that receives stolen data | 5002 |

## User journey

This is an update check. The user uploads two files and reads one report. Everything between is automatic.

```mermaid
flowchart TD
    Open["Open Turncoat in a browser"] --> Upload["Upload the old and new ZIP files"]
    Upload --> Click["Click Analyse"]
    Click --> Valid{"Are both files valid?"}
    Valid -->|"No"| Error["See an error message"]
    Error --> Upload
    Valid -->|"Yes"| Wait["Wait while both versions are tested"]
    Wait --> Report["Read the score, level, changes and evidence"]
    Report --> Act["Follow the advice"]
```

The frontend talks to the backend through the endpoints in [docs/API.md](docs/API.md).

## Step by step

### 1. Upload

The user selects two ZIP files, the old version and the new version, and clicks **Analyse** (labelled **Upload** until the report page is built). Both versions must use Manifest V3.

The browser computes a SHA-256 hash of each file before sending it. The server computes it again, and the two must match. Requests from other websites are refused.

### 2. Extract and check

Uploaded archives are untrusted. Turncoat reads every entry to verify its CRC, and rejects the whole file if it finds:

- **Damage:** an entry that fails its CRC check.
- **Path traversal:** files that try to write outside their own folder.
- **Symlinks, special files, encrypted entries or duplicate entries.**
- **Hidden data or unusable names:** content outside the listed files, or file names that some systems cannot store.
- **Oversized archives:** a ZIP over 20 MB, more than 50 MB unpacked, or more than 2000 files.

Each version must have a valid `manifest.json` at the top level of the ZIP, not inside another folder. If any check fails, the user sees a clear error and the analysis stops. Turncoat never repairs a damaged file and never silently skips an entry.

Uploaded and unpacked files are deleted as soon as the check ends, whether it succeeds or fails. An upload that is never analysed is deleted after 1 hour.

A CRC catches accidental damage, not deliberate tampering. See [Architecture](docs/ARCHITECTURE.md#uploads).

### 3. Compare the code

The check starts in the background right after the upload. Only one check runs at a time, and the others wait their turn.

This is the static comparison. Nothing is executed. Turncoat looks for what the new version adds:

- permissions, including optional ones
- website access, from `host_permissions` and content scripts
- server addresses in the code
- risky code, using the [same checks](#code-checks) as a first-install check

A line of risky code that was changed in the update is reported as new. Optional permissions are reported but never scored, because Chrome asks the user before granting them. An optional permission that becomes required counts as new.

A new address found in the code is a lead, not proof. The "contacts a new server" category scores only when a server is actually contacted during a test run.

### 4. Prepare the test environment

Turncoat starts mitmproxy, the fake login website and the local collector. It then creates the decoy data: a fake password and a fake cookie.

Decoy data has no real value. Its only purpose is to be recognisable if an extension sends it somewhere.

### 5. Run the old version

Playwright opens a fresh Chromium profile with the old version loaded. It logs in to the fake site, browses and waits. mitmproxy records every outgoing request. It passes on only requests to the local test servers. Anything meant for the internet is recorded and answered with a stub, so no data can leave.

This run is the baseline: it shows what the extension did before the update.

### 6. Run the new version

The same actions are repeated with the new version in another fresh profile. Because the actions are identical and nothing carries over between profiles, a difference in traffic points to the update.

### 7. Compare the behaviour

Turncoat compares the two recordings and keeps only what the new version did, including:

- **New servers contacted:** a host or port that did not appear in the old run.
- **Decoy data sent:** the fake password or cookie, checked as plain text and Base64.

Logging in to the fake site sends the fake password to that site in both runs. This is part of the test, so it is not a finding.

### 8. Calculate the risk score

Each category counts once, and only if it is new in the new version. The maximum is 100. These are initial values and may be adjusted.

| Category | Points | Found in |
| --- | ---: | --- |
| New sensitive permission: `cookies`, `webRequest`, `scripting`, `tabs`, `history` or `clipboardRead` | 15 | Step 3 |
| New access to all websites: `<all_urls>` or any pattern whose host is exactly `*`, in permissions or content scripts | 15 | Step 3 |
| Contacts a new server: new host or port | 20 | Step 7 |
| Sends decoy data | 50 | Step 7 |

| Score | Level |
| --- | --- |
| 0–29 | Low |
| 30–59 | Medium |
| 60–100 | High |

Low means nothing suspicious was seen in this test, not that the extension is safe.

### 9. Show the report

The report shows:

- the score and level
- what changed between the versions
- the evidence: the address of each suspicious request, and whether it carried decoy data
- advice on what to do next

The recordings are then deleted. Only a summary of each request is kept: method, address without the query string, and whether decoy data was seen.

See the [sample report](README.md#sample-report) for an illustration.

## First-install check

There is only one ZIP and no old version, so the baseline is a clean browser.

1. **Upload, extract and check** the file exactly as in steps 1 and 2.
2. **Read the files** and flag:
   - broad permissions, or ones that the extension's [stated purpose](#stated-purpose) does not mention
   - `eval` or `new Function`
   - heavily obfuscated code
   - code loaded from a remote server
   - hard-coded server addresses
   - signs of delayed activation
3. **Run the clean browser**, with no extension, through the scripted actions.
4. **Repeat the same actions** with the extension loaded.
5. **Compare** the two recordings and keep what appears only with the extension.

The report shows two separate lists: **what it can do**, from the files, and **what it did**, from the test runs. There is no score. Compared with an empty browser everything looks new, so the update score would be misleading. Until test runs are built, the "what it did" list is missing rather than empty.

### Code checks

Each match is a lead, not proof.

| Check | What it looks for |
| --- | --- |
| Text run as code | `eval(` and `new Function(` |
| Obfuscated code | In one file: 20 or more generated names such as `_0x3fa2c1`, 50 or more ordinary letters or digits written as escapes such as `\x61`, or code written only with `[]()!+` |
| Code from a server | Scripts, imports and workers loaded from a web address |
| Server addresses | Every `http`, `https`, `ws` and `wss` address, shown as host and port |
| Delayed activation | Alarms, timers of 1 hour or more, and comparisons with a fixed date |

Every file is read as text, except pictures, fonts, sound, video and PDF files that hold binary data and that the manifest does not run. This is a search for known patterns, so a determined author can avoid it.

### Stated purpose

The stated purpose is the name and description in the manifest. Turncoat has a short list of English words for each sensitive permission and for access to all websites. If none of them appear, it warns that no reason is mentioned.

The author writes that text, so it can raise a warning but never lower one. A matching word is not reported and does not mean the access is safe or explained: the permission is listed either way. **An author can add keywords to avoid the warning.** An honest extension described in another language may get one.

## Full sequence

The update check again, showing which component talks to which.

```mermaid
sequenceDiagram
    actor User
    participant Flask
    participant Analyser
    participant Playwright
    participant Chromium
    participant mitmproxy
    participant Servers as Local test servers

    User->>Flask: Upload old and new ZIP files
    Flask->>Analyser: Save files and start analysis
    Analyser->>Analyser: Extract safely and check manifests

    alt A file is invalid
        Analyser-->>Flask: Reason for failure
        Flask-->>User: Show error
    else Both files are valid
        Analyser->>Analyser: Compare code without running it
        Analyser->>mitmproxy: Start recording proxy
        Analyser->>Servers: Start fake login site and collector
        Analyser->>Analyser: Create decoy password and cookie

        loop Old version, then new version
            Analyser->>Playwright: Run test with this version
            Playwright->>Chromium: Open fresh profile with extension
            Playwright->>Chromium: Log in, browse and wait
            Chromium->>mitmproxy: Send requests
            mitmproxy->>mitmproxy: Record all, stub outside requests
            mitmproxy->>Servers: Forward local requests
            Servers-->>mitmproxy: Responses
            mitmproxy-->>Chromium: Responses
            mitmproxy-->>Analyser: Recorded requests
        end

        Analyser->>Analyser: Compare behaviour and calculate score
        Analyser-->>Flask: Score, changes, evidence and advice
        Flask-->>User: Show report
    end
```

## Checks before trusting a result

Two conditions must be confirmed when the test environment is built. If either one fails, traffic could be missed and a dangerous update could look clean.

1. **Localhost traffic passes through mitmproxy.** Browsers can bypass a proxy for local addresses, and every Turncoat test server is local.
2. **The test browser trusts mitmproxy's certificate.** Without this, HTTPS traffic cannot be read. The certificate should be trusted only by the test browser and must never be committed.

Early findings on the first condition are in [Architecture](docs/ARCHITECTURE.md#traffic).

## Open decisions

Listed in one place, in [Architecture](docs/ARCHITECTURE.md#open-decisions).
