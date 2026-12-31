# API contract

The interface between the frontend and the backend.

> [!NOTE]
> **Only `GET /api/health` is built.** The other endpoints are the planned contract and may change as each phase is built. Until then they return 404.

Base address: `http://127.0.0.1:5000`. All responses are JSON unless stated otherwise. Times are ISO 8601 in UTC.

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| GET | `/api/health` | Check that the backend is running | Built |
| POST | `/api/runs` | Upload files and start a check | Uploads in Phase 2 |
| GET | `/api/runs` | List past checks | Phase 5 |
| GET | `/api/runs/{id}` | Status and result of one check | Phase 5 |
| GET | `/api/runs/{id}/requests` | Requests recorded during a check | Phase 5 |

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

Hashes are 64 lowercase hexadecimal characters.

**202:** the files passed every integrity check and the run is queued.

```json
{ "id": "RUN_ID", "status": "queued" }
```

**Errors**

| HTTP | `code` | Meaning |
| ---: | --- | --- |
| 400 | `invalid_request` | A field is missing, unexpected or malformed |
| 400 | `hash_mismatch` | The file changed between the browser and the server |
| 400 | `damaged_archive` | Not a readable ZIP, or a CRC check failed |
| 400 | `unsafe_archive` | Path traversal, symlink, encrypted or duplicate entry |
| 400 | `unsupported_extension` | No valid `manifest.json`, or not Manifest V3 |
| 413 | `too_large` | Over the upload, unpacked or file-count limit |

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
      "size_bytes": 1200,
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

These values are examples, not real output.

A completed **first-install check** has no `score`, `level` or `findings`. It has two lists instead, whose items have the same shape as a finding:

```json
{ "can_do": [], "did": [] }
```

A **failed** run has a message in `error` and no result fields. It must never be shown as low risk.

**404:** `not_found`.

## GET /api/runs/{id}/requests

**200**

```json
{
  "requests": [
    {
      "id": 12,
      "browser_run": "new",
      "sequence": 7,
      "observed_at": "2026-01-01T12:00:30Z",
      "method": "POST",
      "url": "http://localhost:5002/collect",
      "host": "localhost",
      "port": 5002,
      "body_base64": "…",
      "stubbed": false
    }
  ]
}
```

`browser_run` is `clean`, `old`, `new` or `single`. `stubbed` is true when the proxy answered an outside request itself.

Everything in this response comes from an untrusted extension. The frontend must show it as plain text, never as HTML or a clickable link.

## Error format

Planned for every endpoint. In Phase 1, Flask's default HTML error pages are still used.

```json
{ "error": { "code": "damaged_archive", "message": "This file is damaged. Download a fresh copy and try again." } }
```

## Not decided

- Whether checks can be deleted through the API.
