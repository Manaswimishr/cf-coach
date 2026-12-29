export type Health = {
  status: "ok" | "unavailable";
  database: "ok" | "unavailable";
};

export type Summary = {
  handle: string;
  rating: number | null;
  max_rating: number | null;
  contests: number;
  submissions: number;
  attempted: number;
  solved: number;
  solved_last_30_days: number;
  average_solved_rating: number | null;
  fetched_at: string;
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
  verdicts: { verdict: string | null; submissions: number }[];
};

export type Profile = {
  summary: Summary;
  topics: Topic[];
  ratingHistory: RatingPoint[];
  activity: Activity;
  breakdown: Breakdown;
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

export async function fetchProfile(handle: string): Promise<Profile> {
  const base = `/api/users/${encodeURIComponent(handle)}`;
  // The first request makes the backend fetch a new user from Codeforces, which takes a few
  // seconds. After that, the others are answered from the database.
  const summary = await getJson<Summary>(`${base}/summary`);
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const [topics, ratingHistory, activity, breakdown] = await Promise.all([
    getJson<Topic[]>(`${base}/topics`),
    getJson<RatingPoint[]>(`${base}/rating-history`),
    getJson<Activity>(`${base}/activity?timezone=${encodeURIComponent(timezone)}`),
    getJson<Breakdown>(`${base}/breakdown`),
  ]);
  return { summary, topics, ratingHistory, activity, breakdown };
}

/** Throws an Error whose message can be shown to the visitor. */
async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url).catch(() => null);
  if (response?.ok) {
    return response.json();
  }
  // Our backend explains its errors as {code, message}. Anything else means it is not running
  // or it crashed.
  const body = await response?.json().catch(() => null);
  throw new Error(body?.message ?? "Something went wrong. Is the backend running?");
}
