# API contract

The interface between the frontend and the backend.

> [!NOTE]
> **`GET /api/health` and `POST /api/runs` are built.** The other endpoints are the planned contract and may change as each phase is built. Until then `GET /api/runs` returns 405 and the two `/api/runs/{id}` addresses return 404.

Base address: `http://127.0.0.1:5000`. All responses are JSON, including errors. Times are ISO 8601 in UTC.

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| GET | `/api/health` | Check that the backend is running | Built |
| POST | `/api/runs` | Upload files and queue a check | Built. Checks start running in later phases |
| GET | `/api/runs` | List past checks | Phase 5 |
| GET | `/api/runs/{id}` | Status and result of one check | Phase 5 |
| GET | `/api/runs/{id}/requests` | Summary of the requests made during a check | Phase 5 |

## Who may call the API

Only pages on this computer. Every request is checked before anything else happens.

| HTTP | `code` | Rejected because |
| ---: | --- | --- |
| 403 | `forbidden_host` | The `Host` header is not `localhost` or `127.0.0.1` on the app's port |
| 403 | `forbidden_origin` | Another website sent the request. Only the app's own port and the development port 5173 are allowed |

A request with no `Origin` header is allowed, so tools such as curl work. An `Origin` of `null` is refused.

## GET /api/health

**200**

```json
{ "status": "ok", "name": "turncoat", "version": "0.1.0" }
```

## POST /api/runs

Request type: `multipart/form-data`.

| Field | Update check | First-install check |
| --- | --- | --- |
| `mode` | `update` | `first_install` |
| `old` | Old ZIP | – |
| `old_sha256` | Hash computed in the browser | – |
| `new` | New ZIP | – |
| `new_sha256` | Hash computed in the browser | – |
| `single` | – | The ZIP |
| `single_sha256` | – | Hash computed in the browser |

Hashes are 64 lowercase hexadecimal characters. Each ZIP can be at most 20 MB, so an update check can send two files of that size. `manifest.json` must be at the top level of the ZIP and at most 1 MB.

**202:** the files passed every integrity check and the run is queued. No analysis exists yet, so the run stays queued until the files are deleted after 1 hour. It is then marked `failed`.

```json
{ "id": "RUN_ID", "status": "queued" }
```

**Errors**

| HTTP | `code` | Meaning |
| ---: | --- | --- |
| 400 | `invalid_request` | A field is missing, unexpected or malformed |
| 400 | `hash_mismatch` | The file changed between the browser and the server |
| 400 | `damaged_archive` | Not a readable ZIP, an empty ZIP, or a CRC check failed |
| 400 | `unsafe_archive` | Path traversal, symlink, special file, encrypted or duplicate entry, a file name that is not allowed, unusual compression, data hidden outside the listed files, or a CRX file instead of a ZIP |
| 400 | `unsupported_extension` | No valid `manifest.json` at the top level, or not Manifest V3 |
| 413 | `too_large` | Over the upload, unpacked, file-count or `manifest.json` size limit |

A rejected upload leaves nothing behind: no file and no run.

## GET /api/runs

**200:** newest first.

```json
{
  "runs": [
    {
      "id": "RUN_ID",
      "mode": "update",
      "status": "completed",
      "created_at": "2026-01-01T12:00:00Z",
      "score": 100,
      "level": "high"
    }
  ]
}
```

## GET /api/runs/{id}

`status` is `queued`, `running`, `completed` or `failed`.

**200, completed update check**

```json
{
  "id": "RUN_ID",
  "mode": "update",
  "status": "completed",
  "created_at": "2026-01-01T12:00:00Z",
  "finished_at": "2026-01-01T12:01:00Z",
  "error": null,
  "files": [
    {
      "role": "old",
      "original_name": "notes-v1.zip",
      "sha256": "…",
      "extension_name": "Notes",
      "extension_version": "1.0.0"
    }
  ],
  "score": 100,
  "level": "high",
  "findings": [
    {
      "section": "did",
      "category": "new_server",
      "title": "Contacted a new server",
      "evidence": "localhost:5002",
      "file_path": null,
      "request_id": 12
    }
  ]
}
```

These values are examples, not real output. `original_name`, `extension_name` and `extension_version` are untrusted text chosen by whoever made the file.

A completed **first-install check** has no `score`, `level` or `findings`. It has two lists instead, whose items have the same shape as a finding:

```json
{ "can_do": [], "did": [] }
```

A **failed** run has a message in `error` and no result fields. It must never be shown as low risk.

**404:** `not_found`.

## GET /api/runs/{id}/requests

Returns a summary only. Headers, bodies and query strings are deleted when the run ends and are never stored.

**200**

```json
{
  "requests": [
    {
      "id": 12,
      "browser_run": "new",
      "method": "POST",
      "scheme": "http",
      "host": "localhost",
      "port": 5002,
      "path": "/collect",
      "decoy_seen": true
    }
  ]
}
```

| Field | Meaning |
| --- | --- |
| `browser_run` | `baseline` is the clean browser, `old` is the old version, and `new` is the new version or the extension in a first-install check |
| `path` | Without the query string |
| `decoy_seen` | Whether decoy data was found anywhere in the request |

If decoy data appears in the host or path, it is masked before it is stored.

Everything in this response comes from an untrusted extension. The frontend must show it as plain text, never as HTML or a clickable link.

## Error format

Used by every endpoint. Other possible codes are `not_found`, `method_not_allowed`, `internal_error`, and `request_failed` for any other HTTP error.

```json
{ "error": { "code": "damaged_archive", "message": "notes.zip: This file is incomplete or is not a ZIP file. Please download a fresh copy and try again." } }
```

## Not decided

- Whether checks can be deleted through the API.
