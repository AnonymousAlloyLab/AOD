# Verify AOD and reproduce the study

Run these checks at the root of a **source checkout** with JDK 17+
(`java` and `javac` on PATH). Examples use Linux and Python 3.10+.
On Windows, use `python` 3.13+ for package checks.

[Platform quick starts](standalone.md) · [IIS deployment](iis.md) · [Recovery measures](recovery.md)

## Running on a small server

Use this checkout or a package built from it. The published v1.1.0
downloads predate the flag. For a local run without provider credentials,
start AOD from its root directory.

```sh
sh run.sh --small-server --config aod.config.example.json
```

On Windows use `run.cmd` with the same arguments. For a public deployment,
keep the [private config and origin guard](iis.md) and add `--small-server`.

Both modes keep the corpus, example pairs and expanded-menu syntax trees in
compressed blocks. Starting the server and first opening the expanded menu
take extra CPU to pack these blocks. Browsing uses no JVM. Pages of the
same search reuse matching IDs for the last 16 filter combinations.

When users ask for the same analysis, review or bounded check at the same
time, AOD does the solver work once. Both modes keep up to 32 successful
analyses and 64 completed checks in memory. The repair menu, submission
and order of candidate indices matter. Failed jobs and timeouts are never
cached or automatically retried. Reviews are shared only while in flight.

| Resource | Standard | `--small-server` |
| --- | --- | --- |
| Alloy workers, started on demand | Separate evaluation and verification | One shared worker |
| Maximum Java heap | 800 MiB per worker | 256 MiB total |
| Logical processors reported to each JVM | 3 | 1 with serial garbage collection |
| Concurrent HTTP handlers | No application cap | 8 |
| Requests using or waiting for Alloy | No application cap | 4 across all menus |

The heap setting only limits Java heap memory. Leave room for Python,
native JVM allocations, the operating system and any proxy. On the small
profile a long check delays other Alloy work. A fifth solver request
gets HTTP 503 so browsing and reading results can continue. If no HTTP
handler frees up within 100 ms, AOD returns HTTP 503 on any route.
The shared worker also returns 503 if the wait exceeds the requested
operation's time limit. Execution
keeps its own deadline of 15 seconds for checks and 20 seconds for
evaluation. A timeout leaves the result unresolved. For larger Alloy
workloads or parallel checks, omit the flag.

### Sharing a four-core host

Start with one AOD process and `--small-server` on an always-on host.
This is equivalent to `--small-server=steady`. Java spends more CPU
compiling frequently executed code as the worker warms up, which can
reduce the cost per request during sustained use. For short sessions or
frequent restarts, `--small-server=burst` limits the JVM to first-tier
compilation. That reduces initial CPU demand but can make later checks
slower. Both settings use the same heap, concurrency limits and solver.

The JVM processor setting guides Java thread sizing. Python and Java can
still run concurrently. To give other applications more headroom, apply
the host's CPU policy to AOD and its child processes together.
For example, on Linux, if CPU 0 is available,
`taskset -c 0 sh run.sh --small-server --config aod.config.example.json`
restricts that local run to one logical CPU. Other applications can still
use that CPU.

### Reproduce the measurements on Linux

Choose an available CPU number for `taskset`. Run the commands separately
with the same JDK, Python and CPU. To compare an earlier checkout, first
compile it there and add `--root /path/to/checkout` to the standard run.

```sh
./compile.sh
taskset -c 0 python3 -B tools/benchmark_server.py --smoke
taskset -c 0 python3 -B tools/benchmark_server.py --small-server --smoke
taskset -c 0-3 python3 -B tools/benchmark_server.py --small-server --burst
taskset -c 0-3 python3 -B tools/benchmark_server.py --small-server=burst --burst
taskset -c 0-3 python3 -B tools/benchmark_server.py --small-server --smoke --repeat-smoke
taskset -c 0-3 python3 -B tools/benchmark_server.py --small-server=burst --smoke --repeat-smoke
```

The [benchmark](../tools/benchmark_server.py) starts a private server with
the blank template. It measures startup and eight queries over three pages,
separating first requests from repeat medians. Compare `search_sha256` across
runs. With `--smoke`, it checks the 208-case API report against
[`data/smoke.json`](../data/smoke.json), exercises all three repair menus
and counts remaining temporary Alloy files before shutdown. Add
`--repeat-smoke` to repeat that workload without restarting the server.

Run `--burst` separately to start with a cold JVM. Seven groups of four
concurrent requests cover repeated and distinct analyses and two rounds
of identical bounded checks. Compare `burst_sha256` to check responses.
CPU seconds include the Python server and its Java children, excluding
the client. Peak memory is the largest sampled sum of server and child
RSS at 50 ms intervals. It can double-count shared pages and miss short
peaks. The benchmark does not enforce a system memory limit.

## Build a self-contained package

First build the shared app ZIP. Then choose a target from
`linux-x64`, `windows-x64`, `macos-arm64` or `macos-x64`.

```sh
python3 -B tools/package.py
python3 -B tools/bundle.py --target linux-x64
```

The [bundle builder](../tools/bundle.py) checks the Python and Java downloads
against the [pinned versions and hashes](../tools/runtimes.json).
Use the [quick start](standalone.md) for your target to check and extract
the archive from `dist/`. On the target platform, test the extraction with
`python3 -B tests/package_smoke.py --bundled /path/to/extracted/AOD`.

## Build and test the shared ZIP

Use a fresh extraction directory so the test can detect unexpected files.

```sh
python3 tools/package.py
python3 -m zipfile -e dist/AOD.zip dist/check
python3 tests/package_smoke.py dist/check/AOD
```

The [packager](../tools/package.py) rebuilds Java, checks libraries and
the blank config, and writes `dist/AOD.zip` and `dist/AOD.zip.sha256`.
Run `python3 tests/package_smoke.py PATH/TO/AOD` on any fresh extraction
to test all three menus with Alloy.

The [portable workflow](../.github/workflows/portable.yml) tests one Linux-built
ZIP on Ubuntu, Windows Server, Intel Macs and Apple silicon. The Mac jobs
check the host, Python and Java architectures. The Windows job provisions
a temporary IIS site with ARR and HTTPS, with all AI providers disabled.
To repeat one Mac check, select **Run workflow** and choose the image.

For Finder apps and disk images, see [Rehearse a Mac release](macos-release.md).

## Source checks

```sh
./compile.sh
python3 -m unittest discover -s tests
node tests/diagram-diff-corpus.mjs
```

The diagram check runs offline. [CI](https://github.com/AnonymousAlloyLab/AOD/actions/workflows/checks.yml)
uses Node.js 24 on pushes to `main` and pull requests.

## Browser tests

Install Playwright once. To use an existing Chromium executable, set
`CHROMIUM` to its path and skip the second command.

```sh
npm install --no-save --no-package-lock playwright@1.62.1
npx playwright install chromium --only-shell
```

Start AOD with blank keys in one terminal.

```sh
./run.sh --config aod.config.example.json
```

In a second terminal, run the API smoke test and browser suite.

```sh
(
  set -e
  python3 tools/smoke.py --port 8791
  for script in tests/*browser.cjs; do
    node "$script"
  done
)
```

Repeat individual checks with commands like `node tests/diagram-align-browser.cjs`.
The [account test](../tests/account-browser.cjs) starts temporary local and
public servers with a simulated provider. CI keeps [screenshots](visual-review.md)
from `.cache/visual-review/` as `diagram-screenshots` for 14 days.

## Authentication proof

Only public `POST /api/explain` requires an existing session. The
[proof and assumptions](../proof/README.md) cover 34 HTTP routes and
model SQLite registration, login, logout, quota reservation, rollback and
provider dispatch under concurrency. Replay offline on Linux x86-64 with
[Lean 4.37.1](../proof/lean-toolchain) installed.

```sh
python3 -I -B proof/check.py
```

CI uses no provider credentials. The [live provider results](../results/ai-access/live.json)
come from a separate [opt-in, billable test](../proof/README.md#live-provider-check)
with temporary settings.

## Study reproducibility

Check all four published manifests on Linux without running Alloy.

```sh
sha256sum -c --quiet results/*/SHA256SUMS
```

For historical experiment reruns, use a separate Linux checkout of the
[pre-portability revision](https://github.com/AnonymousAlloyLab/AOD/tree/183a607f746b1a80dd3e6a26e3fc7dc8cd0dab9e).
The published manifests retain their original input hashes. Each report
has its own replay commands.

- [Original AOD with 95,152 oracle answers](../results/oracle-v38/README.md)
- [Matched comparison on 2,236 archived repairs](../results/matched-2236/README.md)
- [Local mutations only](../results/mutations-v38/README.md)
- [Expanded mutations](../results/studio-v38/README.md)

### Rescore the original dialogues with CanDis v3.8.3

AOD imports the published CanDis rankings offline. Candidate generation,
Alloy evaluation and question selection are independent of the imported
targets. The [rescore](../tools/rescore.py) verifies the frozen files and
all 42,820 rows per menu, including settings and terminal verdicts. It
replays both rankings for every changed nearest-reference list and checks
the original rates before writing [new results](../results/rescored-v383/summary.json).
A change in distance alone leaves the token edits unchanged.

Run the following in a full Git checkout. In a shallow checkout, pass
`--baseline /path/to/v3.8/targets.json.gz` to the first command using
`data/targets.json.gz` from AOD revision `183a607f`. The separate audit
reconstructs every original-menu survivor set from the recorded votes
and checks all Q0–Q8 totals with an independent alignment algorithm.

```sh
python3 -B tools/rescore.py
mkdir -p .cache/rescored-v383
cp results/oracle-v38/dialogues.jsonl.gz .cache/rescored-v383/
cp results/rescored-v383/original.csv .cache/rescored-v383/rates.csv
python3 -B tools/audit_experiment.py .cache/rescored-v383
cmp .cache/rescored-v383/audit.json results/rescored-v383/original-audit.json
```

## Corpus replay

These Linux checks run without a server and update the replay reports.
The first two Python scripts use five workers each.

```sh
./compile.sh
python3 tools/examples.py --check
python3 tools/check_questions.py
python3 tools/check_recovery.py
```

| Committed report | What passed |
| --- | --- |
| [Starting pairs](../data/replay.json) | 123,196 endpoints checked against submissions and references |
| [Extra examples](../data/questions.json) | One distinct legal follow-up evaluated for each of 61,598 pairs |
| [Source edits](../data/recovery.json) | 42,820 primary scripts reconstructed, including 119 empty bodies. All positive and negative scoring fixtures passed. |
| [API smoke test](../data/smoke.json) | 208 cases covering 181 exercises, 17 control families and 10 revised settings |
| [Target checks](../data/targets-replay.json) | 85,640 primary endpoints agreed with the exercise. All 5,702 distinct patched modules and settings typechecked. |

The API sample split the pool in 201 cases. Alloy found two more splits,
four bounded agreements and one counterexample to the common behavior.
This samples only some possible dialogues.

### Bounded reference checks

Alloy confirmed bounded agreement for 42,813 primary targets. Seven timed
out at enlarged scopes (12099, 12213, 28254, 28284, 28378, 28421, 28445).
Across primary and tied targets, 5,683 of 5,702 checks completed. The 19
timeouts affect 61 of 1,106,735 pairs. No check returned a counterexample.
AOD flags unresolved checks separately from source recovery.

After compilation, run the commands separately. The first checks the
endpoints and uses SAT4J, then retries timeouts with Glucose and MiniSat.
The final two commands retry only timeouts. Each gives primary references
60 seconds and tied alternatives 35 seconds. Each command writes the report
and exits with status 1 if any diagnostics remain. Inspect the statuses
before retrying. Timing can vary by machine. The checksum-pinned
`tools/verify_targets.py` CLI belongs to the historical v3.8 study.

```sh
python3 tools/replay_targets.py -j 8
python3 tools/replay_targets.py -j 8 --retry glucose
python3 tools/replay_targets.py -j 12 --retry sat4j
```

## Optional data rebuild

<details>
<summary>Rebuild the committed data from the original research inputs</summary>

Use a fresh Linux checkout. Check out ACGN tag
[`v3.8.3`](https://github.com/AlexandervonWu/ACGN/tree/v3.8.3) at
`0c0347d5884d7441ea826b8cc4c85345d6b01478`. Its measured producer
is `4806008e6eebc2dea9cad349f6bde258850dd7e6`. The tag contains
the v3.8 source catalog that defines submission IDs and the new paired
comparisons and rankings under `docs/experimental-results/v3.8.3/headline`.
The importer checks the old study index against the v3.8 score file
separately. [Provenance](../data/provenance.json) and the
[target manifest](../data/targets.json) record the hashes, producer JAR
identity and run ID. The CanDis experiment JAR is not needed at runtime.

Supply the AlloyStudio checkout and benchmark archives identified in
provenance, plus the original study’s extracted `output` directory.
The [dependency hashes](../lib/dependencies.json) distinguish
upstream archives from bundled ACGN copies, including the trimmed Alloy
6.2.0 distribution. Source notices are in [lib](../lib/).

```sh
python3 tools/build_data.py --acgn /path/to/ACGN --studio /path/to/Live_Programming
python3 tools/study.py /path/to/Output-Debugging/output
python3 tools/import_targets.py /path/to/ACGN --evidence /path/to/Output-Debugging/output/evidence/data
./compile.sh
python3 tools/seed.py -j 5
python3 tools/examples.py
python3 tools/check_questions.py
python3 tools/check_recovery.py
```

The seed builder caches results in `.cache/witnesses.jsonl`. The example
builder reads v3.8 directional evidence for reclassified cases and verifies
pairs before updating the report. Rerun the [bounded reference checks](#bounded-reference-checks)
and [rescore the study](#rescore-the-original-dialogues-with-candis-v383)
to refresh their results. Restart AOD with the blank example config to
load the rebuilt data, then update the API report in another terminal.

```sh
python3 tools/smoke.py --output data/smoke.json
```

</details>
