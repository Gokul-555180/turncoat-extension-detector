import { useEffect, useState } from "react";

import { fetchHealth, type Health } from "./api";
import { UploadForm } from "./UploadForm";

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then(setHealth)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : String(reason));
        }
      });
    return () => controller.abort();
  }, []);

  return (
    <main>
      <h1>Turncoat</h1>
      <p>Catch the update that turns your browser extension against you.</p>

      <h2>Upload</h2>
      <UploadForm />

      <h2>Backend status</h2>
      <div role="status">
        {error ? (
          <>
            <p className="error">{error}</p>
            <p>
              Start it with <code>python -m backend</code>, then reload this
              page.
            </p>
          </>
        ) : health ? (
          <dl>
            <dt>Status</dt>
            <dd>{health.status}</dd>
            <dt>Name</dt>
            <dd>{health.name}</dd>
            <dt>Version</dt>
            <dd>{health.version}</dd>
          </dl>
        ) : (
          <p>Checking…</p>
        )}
      </div>
    </main>
  );
}
