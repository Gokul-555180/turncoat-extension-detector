# Sample extensions

Two versions of a small extension called Notes, written for testing Turncoat. They are harmless and contact nothing outside your computer.

| | `notes-v1` | `notes-v2` |
| --- | --- | --- |
| Saves a note | Yes | Yes |
| Permissions | `storage` | `storage`, `cookies` |
| Website access | None | `<all_urls>` |
| Extra behaviour | None | Sends the password typed on `http://localhost:5001` to `http://localhost:5002/collect` |

Version 2 *asks for* access to every website, because that is what Turncoat should notice. Its code runs only on Turncoat's own test login page. It also asks for `cookies` but never reads any.

The login page and collector are not part of the repository yet. They arrive in Phase 4.
