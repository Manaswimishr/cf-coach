export type Health = {
  status: "ok" | "unavailable";
  database: "ok" | "unavailable";
};

/** Throws if the backend itself cannot be reached. */
export async function fetchHealth(): Promise<Health> {
  const response = await fetch("/api/health");
  // 503 is a real answer from our backend: it is running, but the database is not.
  if (response.ok || response.status === 503) {
    return response.json();
  }
  throw new Error(`Backend did not answer (HTTP ${response.status})`);
}
