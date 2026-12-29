import { useEffect, useState } from "react";
import { fetchHealth } from "./api";

/** One small line at the bottom of the page that says whether everything is running. */
export function SystemStatus() {
  const [text, setText] = useState("Checking the backend…");

  useEffect(() => {
    fetchHealth()
      .then(({ database }) =>
        setText(
          database === "ok"
            ? "Backend: running · Database: connected"
            : "Backend: running · Database: not reachable. Is Docker running?",
        ),
      )
      .catch(() => setText("Backend: not reachable. Is it running on port 8000?"));
  }, []);

  return (
    <footer className="muted">
      <a href="#privacy">Privacy</a> ·{" "}
      <a href="https://github.com/Manaswimishr/cf-coach">Source code</a> · {text}
    </footer>
  );
}
