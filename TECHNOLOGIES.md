# Technologies

What each technology does in Turncoat, and why it was chosen.

> [!NOTE]
> **Status: In development.** Everything listed here is in use. Comparing behaviour, scoring and the report are not built yet. Each section describes the full planned role. Exact versions are in [`requirements.txt`](requirements.txt) and [`frontend/package.json`](frontend/package.json).

[Back to README](README.md) · [Workflow](WORKFLOW.md)

## At a glance

| Technology | Role | Port |
| --- | --- | ---: |
| [Python](#python) | Core analysis | – |
| [Flask](#flask) | Local web API | 5000 |
| [React, TypeScript and Vite](#react-typescript-and-vite) | Web interface | 5173 in development |
| [SQLite](#sqlite) | Storage | – |
| [Playwright](#playwright) | Browser automation | – |
| [Chromium](#chromium) | Test browser | – |
| [mitmproxy](#mitmproxy) | Traffic recording | 8080 |
| [Linux namespaces and pyroute2](#linux-namespaces-and-pyroute2) | No internet for the test browser | – |
| [JavaScript and HTML](#javascript-and-html) | Sample extensions and fake login page | – |
| [Local test servers](#local-test-servers) | Fake login site and collector | 5001, 5002 |
| [pytest](#pytest) | Automated tests | – |

## Python

**What it does here:** checks uploaded files, reads their manifest and code, and compares the two versions. Later it will also compare behaviour, calculate the score and prepare the report.

**Why it was chosen:** Flask, Playwright and mitmproxy can all be used from Python, so the whole analysis can stay in one language. Its standard library also reads ZIP and JSON files, which covers extension packages and their manifests.

**Version:** 3.12 or newer. Current mitmproxy releases need it, and the tool that handles hostile traffic should stay up to date.

## Flask

**What it does here:** provides the local API that the web interface calls. The endpoints are listed in [docs/API.md](docs/API.md).

**Why it was chosen:** Turncoat needs a few endpoints on one computer, not a large web framework. Flask is small and keeps the code easy to follow.

## React, TypeScript and Vite

**What they do here:** React builds the web interface, TypeScript checks its code for mistakes, and Vite runs it during development and builds the final files.

**Why they were chosen:** the report has many parts that depend on the mode and result, which suits React's components. TypeScript catches a mismatch between the interface and the data it expects. Vite needs very little configuration.

## SQLite

**What it does here:** stores runs, uploaded file hashes, findings and request summaries in one local file.

**Why it was chosen:** it comes with Python and needs no separate server. It can also enforce rules, such as never storing a score for a failed run.

## Playwright

**What it does here:** opens the test browser, logs in to the fake site, browses and waits. It then repeats the same actions for the run it is compared with.

**Why it was chosen:** the comparison is only fair if both runs get identical actions. Scripted automation provides that; manual clicking does not. Playwright also supports loading extensions into its own Chromium.

**Good to know:** Playwright switches Chromium's own sandbox off unless told otherwise. Turncoat turns it on, refuses to start Chromium with any option that turns it off, and checks the running browser as well.

## Chromium

**What it does here:** runs each extension version in its own fresh profile, so nothing carries over from one run to the next.

**Why it was chosen:** regular Chrome and Edge no longer allow extensions to be loaded this way. The Chromium build that belongs to Playwright does, and it is separate from the browser the user relies on every day.

## mitmproxy

**What it does here:** sits between the test browser and the local servers and records outgoing requests. Requests meant for the internet are answered with an empty reply. The recordings are deleted when the run ends. Only a summary of each request is kept, as evidence for the report.

**Why it was chosen:** it shows the address and content of each request, can inspect HTTPS, and can be scripted in Python.

**What it cannot do alone:** an extension can turn a proxy off. mitmproxy is therefore only the recorder. The private network below is what stops traffic from leaving.

## Linux namespaces and pyroute2

**What they do here:** Linux namespaces give each run its own private network, process list and view of the file system. The network has no connection to the outside. pyroute2 sets it up from Python, and anything that avoids the proxy ends in a dead end where Turncoat can see it.

**Why they were chosen:** they are part of Linux and need no administrator rights on most systems. The block does not depend on the browser or the extension behaving well.

**Limits:** only Linux has them, so running extensions needs Linux. Windows with WSL2 should work and has not been tested yet. pyroute2 is installed on Linux only.

## JavaScript and HTML

**What they do here:** JavaScript is used for both versions of the Notes sample extension. HTML is used for the fake login page.

**Why they were chosen:** browser extensions and web pages are built with them, so the test material works the way real extensions and pages do.

## Local test servers

**What they do here:** the fake login site on port 5001 gives the test browser somewhere to log in. The collector on port 5002 plays the part of an attacker's server that receives stolen data.

**Why they were chosen:** running both locally means the full attack can be demonstrated with fake data and no outside service. Separate ports let Turncoat tell the two apart, because a new port counts as a new server.

**Framework:** Flask, the same as for the API. They run inside the private network, so the rest of the computer cannot reach them.

## pytest

**What it does here:** runs the automated tests in `backend/tests/`.

**Why it was chosen:** tests stay short and readable, and one test can easily cover many bad inputs, which suits checking hostile files.

## Not used for now

| Technology | Reason |
| --- | --- |
| Docker | Not part of the current design. Linux namespaces give the isolation Turncoat needs without it |
