# Who can request an AI explanation?

Anyone can preview the example and question, edit an instance and use the
rest of AOD. Local users can also request explanations without signing in.
On a public site, AOD checks the session when a request arrives and checks
again when it reserves one use of the account's daily allowance.

**The reservation decides whether the call may proceed.** If logout wins
the race, the request fails. If the reservation commits first, the request
can finish after logout. A failed provider call still consumes that slot.

## What Lean proves

The main theorem [`AOD.publicSendIff`](Enforcement.lean) characterizes the
public authorization decision for every finite account history starting
from an empty store. It permits generation exactly when all these hold.

1. The presented session exists and came from a successful registration
   or login. Registration required an accepted answer and an unused name.
   Login required a password matching that account's registration.
2. Nobody has logged out that session since it was issued. The reservation
   clock is strictly before its 12-hour deadline.
3. The account has a slot left for the current UTC day.

[AuthTrace.lean](AuthTrace.lean) proves that logout and expiry permanently
retire that session identifier. It also proves that the access check permits
previews and local use without a session. [Quota.lean](Quota.lean) proves
the daily bound for any sequence of serialized requests for one account on
one UTC day, across any number of sessions, with a fixed positive limit.
Other checks such as input validation and provider availability can still
prevent a response.

## Connection to the running server

[extract.py](extract.py) translates the six pure decisions and the session
lifetime from [auth_policy.py](../auth_policy.py) into Lean. It checks the
structure and arguments of the corresponding guards in
[accounts.py](../accounts.py) and [server.py](../server.py), including the
final guard before dispatch. The [report](verification.json) records the
generated definitions, source locations, 29 public theorems, two structural
checks and four concrete examples among those theorems.

The [scope and assumptions](claims.json) include correct password and answer
comparisons, fresh session identifiers, correct cookie and account lookups,
a clock that never moves backwards and serialized database commits. The
translator, verifier, Lean toolchain and host are trusted. The proof does
not establish the correctness of Python, SQLite, TLS, password hashing or
randomness. Answering the registration question does not prove someone is
human. [HTTP tests](../tests/test_auth_boundary.py) exercise logout and
expiry around the reservation using SQLite and a simulated provider.

## Reproduce the proof offline

Use Python 3.10 or later on Linux x86-64 and the official Lean release in
[lean-toolchain](lean-toolchain). From the repository root, install the
toolchain once if needed, then run the verifier.

```sh
elan toolchain install leanprover/lean4:v4.37.1
python3 -I -B proof/check.py
```

For a standalone installation, pass `--bin /path/to/lean/bin`. The check
requires no web server or API credentials. It verifies the frozen
[input hashes](manifest.json), replays each module with `leanchecker`,
checks theorem dependencies and compares the results of two clean rebuilds
with the initial build. The report goes to `.cache/auth/verification.json`.
CI uploads its own report as `authentication-proof`.

If an input changes, review the claims and proofs, assign a new
`closure_id` in `proof/claims.json`, run `python3 -I -B proof/check.py --freeze`
and regenerate the report with `--report proof/verification.json`.
Freezing only records the inputs. Verification must pass independently.

## Live provider check

The [recorded run](../results/ai-access/live.json) used the edited instance
of bundled submission 6. Each mode sent it once to GPT-6.2 Sol and once to
Gemini Helium. Public mode used certificate-verified HTTPS on loopback with
a temporary account database. The test registered a user, sent the OpenAI
request, logged out, signed back in and sent the Gemini request. It also
checked the guest preview, denied requests and the two-call test limit.

To repeat this **billable** check, use a machine with OpenSSL and two
external files containing the test keys. The following command sends up
to four real requests and prints a report without keys or response text.

```sh
python3 -B tools/live_ai.py --openai-file /path/to/openai.key \
  --gemini-file /path/to/gemini.key --send
```

The harness uses temporary configuration files and checks that the
installed and example configurations have identical hashes before and
after the run. It removes the temporary files when the servers stop.
