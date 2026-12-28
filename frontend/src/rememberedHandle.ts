/** The last handle, kept in this browser only. It is never sent anywhere by this file. */
const KEY = "cf-coach.handle";

// Browsers can block storage, for example when all cookies are blocked. Then we simply do not
// remember anything.
export function loadHandle(): string {
  try {
    return localStorage.getItem(KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveHandle(handle: string) {
  try {
    localStorage.setItem(KEY, handle);
  } catch {
    // see above
  }
}

export function clearHandle() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // see above
  }
}
