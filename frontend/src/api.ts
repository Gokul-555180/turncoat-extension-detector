export interface Health {
  status: string;
  name: string;
  version: string;
}

export interface QueuedRun {
  id: string;
  status: "queued";
}

/** The ZIP files of one check, by the field names in docs/API.md. */
export type RunFiles =
  | { mode: "update"; files: { old: File; new: File } }
  | { mode: "first_install"; files: { single: File } };

export async function fetchHealth(signal: AbortSignal): Promise<Health> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`The backend did not answer (HTTP ${response.status}).`);
  }
  return response.json();
}

export async function sha256(file: File): Promise<string> {
  const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(hash), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

export async function createRun({ mode, files }: RunFiles): Promise<QueuedRun> {
  const form = new FormData();
  form.append("mode", mode);
  for (const [role, file] of Object.entries(files)) {
    form.append(`${role}_sha256`, await sha256(file));
    form.append(role, file);
  }
  const response = await fetch("/api/runs", { method: "POST", body: form });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      body?.error?.message ??
        `The backend did not answer (HTTP ${response.status}).`,
    );
  }
  return body;
}
