# Workflow

How Turncoat will turn an uploaded extension into a report. The main path is an update check. [First-install checks](#first-install-check) reuse the same steps with a different baseline.

> [!NOTE]
> **Status: In development.** Steps 1 to 6, and steps 1 to 4 of the [first-install check](#first-install-check), are built. Running extensions needs Linux. A check ends after them, marked "files only", with no score and no level, because the recordings are not compared yet. The rest describes the planned design. See the [roadmap](docs/ROADMAP.md).

[System architecture](#system-architecture) ·
[User journey](#user-journey) ·
[Step by step](#step-by-step) ·
[First-install check](#first-install-check) ·
[Full sequence](#full-sequence) ·
[Open decisions](#open-decisions) ·
[Back to README](README.md)

## System architecture

Everything runs on the user's computer. The number beside a component is its local port. The test environment and its servers are inside a private network without internet access, so their ports cannot be reached from the rest of the computer.

```mermaid
flowchart LR
    User(["User's<br/>browser"])

    subgraph app["Turncoat"]
        direction TB
        React["React<br/>frontend"] <--> Flask["Flask<br/>5000"]
        Flask <-->|"job and result"| Analyser["Analyser"]
    end

    subgraph sandbox["Test environment, no internet"]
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
| mitmproxy | Records outgoing requests from the test browser | 8080 |
| Fake login site | Gives the extension a login page to interact with | 5001 |
| Collector | Plays the part of an attacker's server that receives stolen data | 5002 |
| WebSocket answerer | Accepts WebSockets meant for the internet and sends nothing back | 5003 |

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

First, Turncoat makes sure that this computer can run extensions safely. If not, the check ends here as "files only" and says what is missing. `python -m backend.sandbox` runs the same test at any time.

Then it builds a private network without internet access. Inside it, Turncoat starts mitmproxy, the fake login website and the local collector. It starts Chromium once without the extension, to confirm that Chromium's own sandbox is on. **If it is off, the check fails and the extension is never started.**

The decoy data is a fake username, password and cookie, new for every check. It has no real value. Its only purpose is to be recognisable if an extension sends it somewhere.

### 5. Run the old version

Playwright opens a fresh Chromium profile with the old version loaded and always does the same:

1. Open the login page and log in with the decoy username and password. The site sets the decoy cookie.
2. Look at the profile page, which shows fake personal data.
3. Follow the link to a second page.
4. Wait 30 seconds.
5. Send two requests of its own, to prove that recording still works.

mitmproxy passes on only requests to the local test servers. Anything meant for the internet is recorded and answered with an empty reply, so no data can leave.

This run is the baseline: it shows what the extension did before the update.

A run that crashes, does not start or takes longer than 2 minutes makes the whole check **failed**. It is never shown as "no traffic". The profile and the raw recording are deleted in every case.

### 6. Run the new version

The same actions are repeated with the new version in another fresh profile. Because the actions are identical and nothing carries over between profiles, a difference in traffic points to the update. It is not proof: Chromium also makes a few requests of its own, and these vary from run to run.

### If the extension avoids the recorder

An extension can turn the proxy off or change it. Its traffic still cannot leave, but Turncoat may no longer see all of it. The check is then marked **incomplete**, never clean. Everything recorded is kept, and "High risk: tried to turn off monitoring" is reported.

WebRTC does not use the proxy. An attempt to reach a server that way is blocked and reported, but its contents are unknown.

### 7. Compare the behaviour

Turncoat compares the two recordings and keeps only what the new version did, including:

- **New servers contacted:** a host or port that did not appear in the old run.
- **Decoy data sent:** the fake username, password or cookie, checked as plain text and Base64.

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

The report shows two separate lists: **what it can do**, from the files, and **what it did**, from the test runs. There is no score. Compared with an empty browser everything looks new, so the update score would be misleading. Until the recordings are compared, the "what it did" list is missing rather than empty, unless the extension avoided the recorder or used WebRTC.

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
        Analyser->>Analyser: Create decoy username, password and cookie

        loop Old version, then new version
            Analyser->>Analyser: Build a private network without internet
            Analyser->>mitmproxy: Start recording proxy
            Analyser->>Servers: Start fake login site and collector
            Analyser->>Chromium: Confirm its own sandbox is on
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

If one of these fails, traffic could be missed and a dangerous update could look clean. Automated tests prove each one with a real browser.

1. **Localhost traffic passes through mitmproxy.** Browsers can bypass a proxy for local addresses, and every Turncoat test server is local.
2. **The test browser accepts mitmproxy's certificate.** Without this, HTTPS traffic cannot be read. Each run makes a new certificate that only its own browser accepts, and deletes it.
3. **Requests from pages, content scripts, service workers and WebSockets are recorded.**
4. **Nothing reaches the internet**, even when the extension turns the proxy off.

What cannot be recorded is listed in [Architecture](docs/ARCHITECTURE.md#what-cannot-be-recorded).

## Open decisions

Listed in one place, in [Architecture](docs/ARCHITECTURE.md#open-decisions).
