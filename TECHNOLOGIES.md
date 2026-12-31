# Technologies

What each technology will do in Turncoat, and why it was chosen.

> [!NOTE]
> **Status: In development.** These are the planned choices. Version numbers: Not decided.

[Back to README](README.md) · [Workflow](WORKFLOW.md)

## At a glance

| Technology | Role | Planned port |
| --- | --- | ---: |
| [Python](#python) | Core analysis | – |
| [Flask](#flask) | Web interface | 5000 |
| [Playwright](#playwright) | Browser automation | – |
| [Chromium](#chromium) | Test browser | – |
| [mitmproxy](#mitmproxy) | Traffic recording | 8080 |
| [JavaScript and HTML](#javascript-and-html) | Test extensions and fake login page | – |
| [Local test servers](#local-test-servers) | Fake login site and attacker server | 5001, 5002 |

## Python

**What it does here:** extracts the uploaded files, compares the two versions, calculates the score and prepares the report.

**Why it was chosen:** Flask, Playwright and mitmproxy can all be used from Python, so the whole analysis can stay in one language. Its standard library also reads ZIP and JSON files, which covers extension packages and their manifests.

## Flask

**What it does here:** provides the local web interface through three routes.

| Route | Purpose |
| --- | --- |
| `/` | Upload the two versions |
| `/analyse` | Run the test |
| `/report` | Show the result |

**Why it was chosen:** Turncoat needs a few pages on one computer, not a large web framework. Flask is small and keeps the interface code easy to follow.

## Playwright

**What it does here:** opens the test browser with one extension version loaded, logs in to the fake site, browses and waits. It then repeats the same actions with the other version.

**Why it was chosen:** the comparison is only fair if both versions get identical actions. Scripted automation provides that; manual clicking does not. Playwright also supports loading extensions into its bundled Chromium.

## Chromium

**What it does here:** runs each extension version in its own fresh profile, so nothing carries over from one run to the next.

**Why it was chosen:** regular Chrome and Edge no longer allow extensions to be loaded this way. The Chromium build bundled with Playwright does, and it is separate from the browser the user relies on every day.

## mitmproxy

**What it does here:** sits between the test browser and the local servers and records every outgoing request. These recordings provide the evidence in the report.

**Why it was chosen:** it shows the address, time and content of each request, can inspect HTTPS, and can be scripted in Python.

**What must be confirmed:**

- Localhost traffic passes through the proxy. Browsers can bypass a proxy for local addresses.
- The test browser trusts mitmproxy's certificate, so that HTTPS traffic can be read.

## JavaScript and HTML

**What they do here:** JavaScript is used for both versions of the Notes test extension. HTML is used for the fake login page.

**Why they were chosen:** browser extensions and web pages are built with them, so the test material works the way real extensions and pages do.

## Local test servers

**What they do here:** the fake login site on port 5001 gives the test browser somewhere to log in. The attacker server on port 5002 plays the part of a server that receives stolen data.

**Why they were chosen:** running both locally means the full attack can be demonstrated with fake data and no outside service. Separate ports let Turncoat tell the two apart, because a new port counts as a new server.

**Framework:** Not decided.

## Not used for now

| Technology | Reason |
| --- | --- |
| Docker | Not part of the current design |
