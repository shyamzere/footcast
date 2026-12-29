# Security

There is no server, database, login, cookie or API key, so there is very little to attack.

| Risk | What stops it |
|---|---|
| Bad data from a source running as code | The site only ever writes text, and its Content-Security-Policy blocks anything but its own files |
| A hijacked GitHub Action | Every action is pinned to an exact commit |
| A workflow doing more than it should | No permissions by default; the build can only commit, the deploy can only publish |
| Vulnerable or swapped packages | Every package, including the ones ours depend on, is locked to an exact version and fingerprint. Dependabot raises updates |
| A bad package stealing the key that can commit | The key is handed only to the step that saves predictions, after everything else has run |
| A strange reply from the line-up feed | Only names are read, they are shown as text, and a sheet we can't recognise is ignored |
| A broken or tampered data file | Size limits, and tests must pass before anything is published |

What is left: someone getting into the GitHub account. Turn on two-factor sign-in, and protect the `main` branch from force pushes.

Found a problem? Open a private report under the repo's Security tab.
