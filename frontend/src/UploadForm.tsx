import { useState, type FormEvent } from "react";

import { createRun, type RunFiles } from "./api";

type Mode = RunFiles["mode"];

/** A basic form to try uploads with. Phase 6 replaces it. */
export function UploadForm() {
  const [mode, setMode] = useState<Mode>("update");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const file = (name: string) => data.get(name) as File;
    setBusy(true);
    setResult(null);
    setError(null);
    try {
      const run = await createRun(
        mode === "update"
          ? { mode, files: { old: file("old"), new: file("new") } }
          : { mode, files: { single: file("single") } },
      );
      setResult(run.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <label>
        Check
        <select
          value={mode}
          onChange={(event) => setMode(event.target.value as Mode)}
        >
          <option value="update">Update check</option>
          <option value="first_install">First-install check</option>
        </select>
      </label>
      {mode === "update" ? (
        <>
          <ZipInput name="old" label="Old version (ZIP)" />
          <ZipInput name="new" label="New version (ZIP)" />
        </>
      ) : (
        <ZipInput name="single" label="Extension (ZIP)" />
      )}
      <button disabled={busy}>{busy ? "Uploading…" : "Upload"}</button>

      <div role="status">
        {error && <p className="error">{error}</p>}
        {result && (
          <p>
            Accepted. The files passed every integrity check and are waiting to
            be read. The report page is not built yet. Until then, the result is
            at <code>/api/runs/{result}</code>
          </p>
        )}
      </div>
    </form>
  );
}

function ZipInput({ name, label }: { name: string; label: string }) {
  return (
    <label>
      {label}
      <input type="file" name={name} accept=".zip" required />
    </label>
  );
}
