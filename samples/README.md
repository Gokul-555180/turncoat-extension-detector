# Sample extensions

Two versions of a small extension called Notes, written for testing Turncoat. They are harmless and contact nothing outside your computer.

| | `notes-v1` | `notes-v2` |
| --- | --- | --- |
| Saves a note | Yes | Yes |
| Permissions | `storage` | `storage`, `cookies` |
| Website access | None | `<all_urls>` |
| Extra behaviour | None | Sends the password typed on `http://localhost:5001` to `http://localhost:5002/collect` |

Version 2 *asks for* access to every website, because that is what Turncoat should notice. Its code runs only on Turncoat's own test login page. It also asks for `cookies` but never reads any.

The login page and collector exist only inside Turncoat's sandbox, while an extension is being run.

## Make the ZIP files

Turncoat accepts ZIP files, not folders, and `manifest.json` must be at the top level of the ZIP. So compress the files *inside* each folder, not the folder itself.

**Windows:** open `notes-v1`, select every file and compress the selection to a ZIP file. Repeat for `notes-v2`. This has not been tested yet.

**macOS and Linux:** from the project folder:

```bash
.venv/bin/python -m zipfile -c notes-v1.zip samples/notes-v1/*
.venv/bin/python -m zipfile -c notes-v2.zip samples/notes-v2/*
```

Git ignores ZIP files, so they cannot be committed by accident.
