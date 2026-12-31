# Workflow

How Turncoat will take two versions of an extension and turn them into a risk report.

> [!NOTE]
> **Status: In development.** This document describes the planned design. Nothing here is built yet.

[System architecture](#system-architecture) ·
[User journey](#user-journey) ·
[Step by step](#step-by-step) ·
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
        Flask["Flask<br/>5000"] <-->|"job and result"| Analyser["Analyser"]
    end

    subgraph sandbox["Test environment"]
        direction TB
        Playwright["Playwright"] -->|"scripted actions"| Chromium["Chromium"]
        Chromium -->|"all requests"| Proxy["mitmproxy<br/>8080"]
    end

    subgraph servers["Local test servers"]
        direction TB
        Login["Fake login site<br/>5001"] ~~~ Attacker["Attacker server<br/>5002"]
    end

    User <-->|"files, report"| app
    app -->|"start run"| sandbox
    sandbox -.->|"recordings"| app
    sandbox -->|"via mitmproxy"| servers
```

| Component | Responsibility | Port |
| --- | --- | ---: |
| Flask | Upload page, starting the analysis, showing the report | 5000 |
| Analyser | Extraction, comparison, scoring and report data | – |
| Playwright | Opens Chromium and performs the scripted actions | – |
| Chromium | Runs one extension version at a time in a fresh profile | – |
| mitmproxy | Records every outgoing request from the test browser | 8080 |
| Fake login site | Gives the extension a login page to interact with | 5001 |
| Attacker server | Plays the part of a server that receives stolen data | 5002 |

## User journey

The user uploads two files and reads one report. Everything between is automatic.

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

| Route | Purpose |
| --- | --- |
| `/` | Upload the two versions |
| `/analyse` | Run the test |
| `/report` | Show the result |

## Step by step

### 1. Upload

The user selects two ZIP files, the old version and the new version, and clicks **Analyse**. Both versions must use Manifest V3.

### 2. Extract and check

Flask saves the files and Python extracts them safely. Uploaded archives are untrusted, so extraction blocks:

- **Path traversal:** files that try to write outside their own folder.
- **Oversized archives:** files that would unpack to an unreasonable size.

Each version must contain a valid `manifest.json`. If either check fails, the user sees an error and the analysis stops.

### 3. Compare the code

This is the static comparison. Nothing is executed. Turncoat looks for what the new version adds:

- permissions
- website access
- server addresses in the code

A new address found in the code is a lead, not proof. The "contacts a new server" category scores only when a server is actually contacted during a test run.

### 4. Prepare the test environment

Turncoat starts mitmproxy, the fake login website and the local attacker server. It then creates the decoy data: a fake password and a fake cookie.

Decoy data has no real value. Its only purpose is to be recognisable if an extension sends it somewhere.

### 5. Run the old version

Playwright opens a fresh Chromium profile with the old version loaded. It logs in to the fake site, browses and waits. mitmproxy records every outgoing request.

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
| New access to all websites: `<all_urls>` or `*://*/*` | 15 | Step 3 |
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
- the evidence: address, time and data sent
- advice on what to do next

See the [sample report](README.md#sample-report) for an illustration.

## Full sequence

The same process, showing which component talks to which.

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
        Analyser->>Servers: Start fake login site and attacker server
        Analyser->>Analyser: Create decoy password and cookie

        loop Old version, then new version
            Analyser->>Playwright: Run test with this version
            Playwright->>Chromium: Open fresh profile with extension
            Playwright->>Chromium: Log in, browse and wait
            Chromium->>mitmproxy: Send requests
            mitmproxy->>Servers: Forward requests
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

## Open decisions

| Topic | Status |
| --- | --- |
| Maximum archive size | Not decided |
| Pages visited and waiting time in each run | Not decided |
| How requests to non-local addresses are blocked | Not decided |
| How long uploads, profiles and recordings are kept | Not decided |
