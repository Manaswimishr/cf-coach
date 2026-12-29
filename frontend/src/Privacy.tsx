/** What the app stores. If you change what is stored, change this page too. */
export function Privacy() {
  return (
    <section className="card privacy">
      <h2>Privacy</h2>
      <p>CF Coach stores as little as it can. There are no ads, no tracking and no cookies for them.</p>

      <h3>Without signing in</h3>
      <ul>
        <li>
          When somebody enters a Codeforces handle, we store a copy of its public history from
          Codeforces: submissions, verdicts and rating changes. If nobody opens it for 30 days, and
          its owner has no account here, we delete it.
        </li>
        <li>Your own browser remembers the last handle. "Forget" removes it.</li>
        <li>
          For about an hour, our server remembers your IP address in memory, to limit how often one visitor can
          run code or look up users. It is never saved.
        </li>
      </ul>

      <h3>The visualizer</h3>
      <ul>
        <li>
          Your code and its input are sent to our server, run once in a locked container and then
          deleted. They are never stored and never written to a log. Please do not put passwords in
          them.
        </li>
      </ul>

      <h3>With an account</h3>
      <ul>
        <li>
          We store your Google or GitHub user number and your name there, to recognise you. We never
          ask for your email address.
        </li>
        <li>One cookie keeps you signed in for up to 30 days. It is not used for anything else.</li>
        <li>
          We store your verified handle, the recommendations we showed you and your clicks in the
          revisit list. Only you can see them.
        </li>
      </ul>

      <h3>Deleting your data</h3>
      <ul>
        <li>
          "Delete account" at the top of the page deletes all of that at once. The copy of the
          public Codeforces history follows after 30 days.
        </li>
        <li>Backups are deleted after 7 days, so your data is gone from them a week later.</li>
      </ul>

      <h3>Who else is involved</h3>
      <ul>
        <li>
          Codeforces receives the handles that visitors look up. Google or GitHub know that you
          signed in here. Nobody else receives data from us.
        </li>
      </ul>
      <p className="muted">
        Questions or a request? Open an issue in the{" "}
        <a href="https://github.com/Manaswimishr/cf-coach/issues">project on GitHub</a>.
      </p>
    </section>
  );
}
