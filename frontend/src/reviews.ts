/** Clicks on "Done" and "Skip", kept in this browser until accounts exist (Phase 5.5). */
export type Reviews = {
  done: Record<string, string[]>; // problem key -> times of the clicks
  skipped: string[]; // problem keys
};

const storageKey = (handle: string) => `cf-coach.reviews.${handle.toLowerCase()}`;

export function loadReviews(handle: string): Reviews {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(handle)) ?? "{}");
    return { done: saved.done ?? {}, skipped: saved.skipped ?? [] };
  } catch {
    return { done: {}, skipped: [] }; // storage is blocked or the text is damaged
  }
}

export function saveReviews(handle: string, reviews: Reviews) {
  try {
    localStorage.setItem(storageKey(handle), JSON.stringify(reviews));
  } catch {
    // Without storage, the clicks count until the page is closed.
  }
}
