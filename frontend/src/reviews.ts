/** Clicks on "Done" and "Skip" that this browser remembered before accounts existed (Phase 5).
 *  They are only read here, to move them into the account. */
export type Reviews = {
  done: Record<string, string[]>; // problem key -> times of the clicks
  skipped: string[]; // problem keys
};

const storageKey = (handle: string) => `cf-coach.reviews.${handle.toLowerCase()}`;

/** null when there is nothing to move. */
export function loadOldReviews(handle: string): Reviews | null {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(handle)) ?? "{}");
    const reviews = { done: saved.done ?? {}, skipped: saved.skipped ?? [] };
    return Object.keys(reviews.done).length + reviews.skipped.length > 0 ? reviews : null;
  } catch {
    return null; // storage is blocked or the text is damaged
  }
}

export function clearOldReviews(handle: string) {
  try {
    localStorage.removeItem(storageKey(handle));
  } catch {
    // Then there was nothing to remove either.
  }
}
