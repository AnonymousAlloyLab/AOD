# Who can request an AI explanation?

**Only public `POST /api/explain` requires an existing session.** Local
users can request explanations without signing in. Anyone can preview an
example, edit it, answer questions, run the solver and download results.

| Request | Public site | Local app |
| --- | --- | --- |
| All 24 GET routes, including static files and reports | Open | Open |
| POST analyze, review, recovery, target and check | Open | Open |
| POST /api/explain/preview | Open | Open |
| POST /api/auth/register, login and logout | No prior session required | Unavailable |
| POST /api/explain | Session and quota required | No account required |

“Open” describes the login check. Invalid inputs can still fail. Login
checks a password and registration checks the configured answer. A wrong
password can return 401 even though attempting login needs no session.

**The reservation decides whether the call may proceed.** If logout wins
the race, the request fails. If the reservation commits first, the request
can finish after logout. A failed provider call still consumes that slot.

## What Lean proves

[`AOD.Http.guestIff`](Routes.lean) covers every parsed HTTP method and
URL path, including unknown strings. The session gate rejects a guest
exactly for public `POST /api/explain`. The companion theorems show that
no other method and path can select the provider branch and the login
gate never rejects local use.

[`AOD.Concurrent.publicDispatchIff`](Concurrent.lean) connects this
route to the SQL reservation and the [session history](AuthTrace.lean).
Subject to ordinary validation, a public request can dispatch exactly
when it selects the generation route, passes the initial session check,
commits its reservation and meets the following conditions.

1. The presented session exists and came from a successful registration
   or login. Registration required an accepted answer and an unused name.
   Login required a password matching that account's registration.
2. Nobody has logged out that session since it was issued. The reservation
   clock is strictly before its 12-hour deadline.
3. The account has a slot left for the current UTC day.

[Transactions.lean](Transactions.lean) proves that cleaning up expired
session rows preserves the live lookup result. It also handles the gap
between reading a password and issuing a session. The login lookup
can observe an earlier committed state because subsequent writes preserve
an existing account's password. The quota update uses the owner read
from the live session in the same write transaction.

### Concurrent requests

[Concurrent.lean](Concurrent.lean) covers arbitrary finite schedules in
`Reach`, starting empty. A writer acquires the lock, stages its changes
and commits or aborts. Earlier HTTP requests can dispatch during any
of those phases and in any order. The initial session result can be stale.
The model omits work that has no effect on access, including waiting for a
lock and requests rejected before reservation.

- `serializable` constructs a sequential history with the same committed
  database and the same reservations, including requests awaiting dispatch.
- `rollbackSafe` shows that aborting a staged transaction preserves the
  database and the lists of outstanding and dispatched requests.
- `dispatchSafe` proves that every dispatched request was authorized
  for its own account at reservation time.
- `concurrentBound` and `exactAccounting` bound outstanding plus dispatched
  requests for every account and UTC reservation day. Today's total equals
  the stored usage, even across sessions and midnight. A request that
  reserves at 23:59 and sends at 00:01 uses the earlier day's allowance.

## Connection to the running server

The [verification report](verification.json) records 51 public Lean
theorems, including seven examples with no axioms, four source checks
and one SQLite execution check. Its `generated` field contains the Lean
definitions extracted from the frozen source files.

| Source check | What the verifier follows |
| --- | --- |
| [Policy and guard sites](extract.py) | Typed decisions in [auth_policy.py](../auth_policy.py) and their arguments and denial branches |
| [HTTP routes](routes.py) | The method and path branches in [server.py](../server.py), both session checks, the preview return and the call through [explanations.py](../explanations.py) |
| [SQLite programs](sql_extract.py) | Schema, SQL text, parameter bindings, transaction contexts and control flow for registration, login, logout, lookup and reservation in [accounts.py](../accounts.py) |

The verifier also executes all 13 SQL call sites on an in-memory database.
Separate [HTTP tests](../tests/test_ai_http.py) and
[concurrency tests](../tests/test_auth_boundary.py) use the actual server,
SQLite and a simulated provider. They exercise session-free access, competing
registrations and claims, logout during login, expiration, midnight and
deferred constraint failures at commit.

### Trust boundary

The [declared assumptions](claims.json) include the restricted source
translators, stable bindings, correct request parsing, credential checks,
fresh session identifiers, a nondecreasing clock and one database with the
specified schema. Omitted payload and validation helpers must be free of
login gates and AI calls. The proof trusts the Lean toolchain, host,
[SQLite isolation](https://www.sqlite.org/isolation.html),
[`BEGIN IMMEDIATE`](https://www.sqlite.org/lang_transaction.html) and
[Python's connection context](https://docs.python.org/3/library/sqlite3.html#how-to-use-the-connection-context-manager)
for atomic commit and rollback. It does not verify their implementations,
OS scheduling, crash recovery, TLS, randomness or resistance to stolen
credentials. Answering a registration question cannot establish that a user
is human.

The portable launcher and account file helper are pinned in the manifest.
Their platform-specific behavior, including Windows access control lists,
is trusted. The proof starts at the parsed request. The
[IIS acceptance test](../tests/native-iis.ps1) checks HTTPS proxy behavior
separately on Windows. Replay the formal proof on Linux.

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
