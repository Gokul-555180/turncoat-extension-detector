export interface Health {
  status: string;
  name: string;
  version: string;
}

export async function fetchHealth(signal: AbortSignal): Promise<Health> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`The backend did not answer (HTTP ${response.status}).`);
  }
  return response.json();
}
