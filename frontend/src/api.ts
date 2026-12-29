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

export function fetchRecommendations(handle: string): Promise<Recommendations> {
  return getJson(`/api/users/${encodeURIComponent(handle)}/recommendations`);
}

/** The backend works out the schedule from the submissions and these clicks. It stores nothing. */
export function fetchRevisits(handle: string, reviews: Reviews): Promise<Revisits> {
  return getJson(`/api/users/${encodeURIComponent(handle)}/revisit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(reviews),
  });
}

/** Throws an ApiError whose message can be shown to the visitor. */
async function getJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options).catch(() => null);
  if (response?.ok) {
    return response.json();
  }
  // Our backend explains its errors as {code, message}. Anything else means it is not running
  // or it crashed.
  const body = await response?.json().catch(() => null);
  throw new ApiError(
    body?.message ?? "Something went wrong. Is the backend running?",
    body?.code ?? null,
  );
}
