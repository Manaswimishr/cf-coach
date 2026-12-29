import type { Reviews } from "./reviews";

export type Health = {
  status: "ok" | "unavailable";
  database: "ok" | "unavailable";
};

export type Summary = {
  handle: string;
  rating: number | null;
  max_rating: number | null;
  contests: number;
  solved: number;
  fetched_at: string;
};

export type Details = {
  submissions: number;
  attempted: number;
  solved_last_30_days: number;
  average_solved_rating: number | null;
  verdicts: { verdict: string | null; submissions: number }[]; // most frequent first
};

export type TopicLabel = "focus" | "strength" | "other" | "not_enough_data";

export type Topic = {
  tag: string;
  attempted: number;
  solved: number;
  solve_rate: number;
  average_solved_rating: number | null;
  average_wrong_attempts: number | null;
  score: number | null;
  label: TopicLabel;
};

export type RatingPoint = {
  contest_id: number;
  updated_at: string;
  old_rating: number;
  new_rating: number;
};

/** Days are plain dates like "2026-03-10", already in the viewer's time zone. */
export type Activity = {
  first_day: string;
  today: string;
  days: { day: string; submissions: number }[];
  current_streak: number;
  longest_streak: number;
};

export type Breakdown = {
  solved_by_rating: { rating: number; solved: number }[];
  solved_unrated: number;
};

/** What only the verified owner of the handle can load. */
export type PrivateProfile = { details: Details; topics: Topic[]; activity: Activity };

export type Profile = {
  summary: Summary;
  ratingHistory: RatingPoint[];
  breakdown: Breakdown;
  own: PrivateProfile | null; // null: the visitor is not the owner
};

export type Provider = "google" | "github";

export type Proof = { handle: string; problem: Problem; expires_at: string };

export type Account = {
  identities: { provider: Provider; name: string }[];
  handle: string | null; // the verified one
  proof: Proof | null; // a running ownership test
};

export type Me = {
  account: Account | null;
  providers: Provider[];
  verify_with_codeforces: boolean;
  visualizer: boolean; // false: switched off
};

export type Problem = {
  key: string;
  name: string;
  rating: number | null;
  tags: string[];
  url: string;
};

export type RecommendationList = {
  problems: { problem: Problem; reason: string; solve_chance: string | null }[];
  message: string | null;
};

export type Recommendations = {
  data_until: string;
  note: string | null;
  for_you: RecommendationList;
  focus_areas: RecommendationList;
  stretch: RecommendationList;
};

export type EarlierRecommendation = { shown_on: string; tab: string; problem: Problem };

export type RevisitItem = {
  problem: Problem;
  solved: boolean;
  failed_attempts: number;
  last_attempt_at: string;
  due_at: string;
};

export type Revisits = {
  due: RevisitItem[];
  due_count: number;
  later_count: number;
  next_due_at: string | null;
  skipped: RevisitItem[];
};

/** What the visualizer recorded. The same as backend/app/services/recording.py. */
export type ArrayValue = { length: number; items: Value[] }; // length can be more than the items

export type Value = string | ArrayValue;

export type Variable = { name: string; type: string; scope: "local" | "global"; value: Value };

/** One call of a function. Its number is its position in Recording.calls. */
export type Call = {
  function: string;
  arguments: string[]; // "4", or a name like "a" for an array
  caller: number | null; // null for main
  result: string | null; // null if there is none, or if it is not a simple value
};

/** "#3" is a pointer to node 3. */
export type NodeField = { name: string; value: string };

/** A node of a linked list or a tree. It has no fields if it could not be read. */
export type RecordedNode = { number: number; type: string; fields: NodeField[] };

export type Step = {
  line: number; // runs next
  call: number; // the running call
  variables: Variable[];
  nodes: RecordedNode[]; // only the new and changed ones
  output_length: number; // characters printed until now
};

export type Recording = {
  status: string; // "finished", "compile_error", "crashed" or the limit that stopped it
  message: string;
  calls: Call[]; // in the order in which they started
  steps: Step[];
  output: string;
};

/** An error that the backend explained. The code says which one it is. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string | null,
  ) {
    super(message);
  }
}

/** Throws if the backend itself cannot be reached. */
export async function fetchHealth(): Promise<Health> {
  const response = await fetch("/api/health");
  // 503 is a real answer from our backend: it is running, but the database is not.
  if (response.ok || response.status === 503) {
    return response.json();
  }
  throw new Error(`Backend did not answer (HTTP ${response.status})`);
}

const userUrl = (handle: string) => `/api/users/${encodeURIComponent(handle)}`;
const timezone = () => encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone);

/** The backend decides who the owner is. `isOwner` only avoids requests that it would refuse. */
export async function fetchProfile(handle: string, isOwner: boolean): Promise<Profile> {
  const base = userUrl(handle);
  // The first request makes the backend fetch a new user from Codeforces, which takes a few
  // seconds. After that, the others are answered from the database.
  const summary = await getJson<Summary>(`${base}/summary`);
  const [ratingHistory, breakdown, own] = await Promise.all([
    getJson<RatingPoint[]>(`${base}/rating-history`),
    getJson<Breakdown>(`${base}/breakdown`),
    isOwner ? fetchPrivateProfile(base) : null,
  ]);
  return { summary, ratingHistory, breakdown, own };
}

async function fetchPrivateProfile(base: string): Promise<PrivateProfile> {
  const [details, topics, activity] = await Promise.all([
    getJson<Details>(`${base}/details`),
    getJson<Topic[]>(`${base}/topics`),
    getJson<Activity>(`${base}/activity?timezone=${timezone()}`),
  ]);
  return { details, topics, activity };
}

export function fetchRecommendations(handle: string): Promise<Recommendations> {
  return getJson(`${userUrl(handle)}/recommendations?timezone=${timezone()}`);
}

export function fetchEarlier(handle: string): Promise<EarlierRecommendation[]> {
  return getJson(`${userUrl(handle)}/recommendations/earlier?timezone=${timezone()}`);
}

export function fetchRevisits(handle: string): Promise<Revisits> {
  return getJson(`${userUrl(handle)}/revisit`);
}

export function markDone(handle: string, key: string): Promise<void> {
  return send("POST", `${userUrl(handle)}/revisit/${encodeURIComponent(key)}/done`);
}

export function skipProblem(handle: string, key: string): Promise<void> {
  return send("PUT", `${userUrl(handle)}/revisit/${encodeURIComponent(key)}/skip`);
}

export function putBack(handle: string, key: string): Promise<void> {
  return send("DELETE", `${userUrl(handle)}/revisit/${encodeURIComponent(key)}/skip`);
}

export function importReviews(handle: string, reviews: Reviews): Promise<void> {
  return send("POST", `${userUrl(handle)}/revisit/import`, reviews);
}

/** Works without signing in. */
export async function recordProgram(code: string, input: string): Promise<Recording> {
  return (await sendJson("POST", "/api/visualizer", { code, input })).json();
}

export function fetchMe(): Promise<Me> {
  return getJson("/api/me");
}

export async function startProof(handle: string): Promise<void> {
  await send("POST", "/api/me/proof", { handle });
}

export function checkProof(): Promise<void> {
  return send("POST", "/api/me/proof/check");
}

export function logOut(): Promise<void> {
  return send("POST", "/api/auth/logout");
}

export function deleteAccount(): Promise<void> {
  return send("DELETE", "/api/me");
}

/** The browser sends the sign-in cookie by itself. JavaScript cannot read it. */
async function send(method: string, url: string, body?: unknown): Promise<void> {
  await sendJson(method, url, body);
}

function sendJson(method: string, url: string, body?: unknown): Promise<Response> {
  return request(url, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

async function getJson<T>(url: string): Promise<T> {
  return (await request(url)).json();
}

/** Throws an ApiError whose message can be shown to the visitor. */
async function request(url: string, options?: RequestInit): Promise<Response> {
  const response = await fetch(url, options).catch(() => null);
  if (response?.ok) {
    return response;
  }
  // Our backend explains its errors as {code, message}. Anything else means it is not running
  // or it crashed.
  const body = await response?.json().catch(() => null);
  if (response?.status === 413) {
    // Requests over 1 MB are refused before our own code can explain it.
    throw new ApiError(body?.message ?? "This text is too long.", "too_large");
  }
  throw new ApiError(
    body?.message ?? "Something went wrong. Is the backend running?",
    body?.code ?? null,
  );
}
