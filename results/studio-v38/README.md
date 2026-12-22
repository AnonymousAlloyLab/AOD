# Expanded mutations on the v3.8 incorrect cohort

**By Q8, expanding the local grammar more than doubled exact edit recovery and bounded semantic recovery.** Across the same 42,820 submissions, the expanded menu recovered 280 primary edits and 10,537 bounded behaviors. The earlier local menu recovered 133 edits and 4,358 behaviors. The expanded run used 101,263 oracle answers, up from 49,032.

[Interactive curves](http://127.0.0.1:8791/recovery) · [All round counts](rates.csv) · [Paired changes from local mutations](comparison.csv) · [Paired changes from original AOD](aod-comparison.csv) · [Grammar and limits](../../docs/studio.md)

## What changed

**Target coverage grew, but it still limits exact recovery.** The primary v3.8 reference was available to local mutations on 242 cases and to expanded mutations on 519 cases (1.21% of the cohort). Every one of those 519 expanded dialogues reached bounded agreement. Only 280 identified the primary edit uniquely. The other 239 retained different repairs that also agreed with the oracle within bounds. Another 10,018 semantic successes did not contain the primary target.

| Q8 measure | Original AOD | Local | Expanded | Both mutation menus | Gained over local | Lost from local |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact edit | 240 | 133 | 280 | 78 | 202 | 55 |
| Locations | 308 | 155 | 304 | 93 | 211 | 62 |
| Count | 535 | 284 | 707 | 136 | 571 | 148 |
| Bounded semantics | 35,571 | 4,358 | 10,537 | 4,356 | 6,181 | 2 |

All 202 new exact recoveries came from newly available primary targets. All 55 lost exact recoveries ended with bounded-equivalent alternatives. Each of the 6,181 new semantic successes finished with only newly generated candidates. The two lost semantic successes, [#34191](http://127.0.0.1:8791/#34191) and [#51785](http://127.0.0.1:8791/#51785), still had distinguishing witnesses at Q8.

**Three examples illustrate the mechanisms.**

- [#4704](http://127.0.0.1:8791/#4704) starts at `Teaches.Teacher = Class`. Three source edits produce `Teacher in Teaches.Class`. It is the sole final survivor and the primary target.
- [#61223](http://127.0.0.1:8791/#61223) starts at `no Trash + Protected`. Local mutations isolate `no Trash & Protected`. Expanded mutations also retain `no Trash <: Protected` and `no Trash :> Protected`. These agree within bounds, so the exact replacement is ambiguous.
- [#24764](http://127.0.0.1:8791/#24764) starts at `adj=adj`. No local candidate fits the pair. Four expanded formulas including `adj = ~adj` recover symmetry. The primary target expresses the property with a quantifier.

## Q0–Q8

Each cell reads **original AOD / local mutations / expanded mutations**. The starting pair is Q0. Each later round allows one more informative follow-up. The local menu leads the expanded one on all four measures at Q0 and Q1. Expanded mutations lead the local menu from Q2 onward.

| Budget | Exact edit | Locations | Count | Bounded semantics |
| --- | ---: | ---: | ---: | ---: |
| Q0 | 0.00% / 0.02% / 0.01% | 0.00% / 0.04% / 0.01% | 0.01% / 0.12% / 0.09% | 0.89% / 0.66% / 0.65% |
| Q1 | 0.01% / 0.09% / 0.05% | 0.02% / 0.16% / 0.07% | 0.17% / 0.41% / 0.27% | 17.87% / 4.02% / 2.59% |
| Q2 | 0.14% / 0.26% / 0.29% | 0.25% / 0.31% / 0.32% | 0.56% / 0.58% / 0.76% | 55.29% / 7.88% / 9.08% |
| Q3 | 0.44% / 0.31% / 0.53% | 0.58% / 0.36% / 0.58% | 1.07% / 0.66% / 1.31% | 76.09% / 9.91% / 18.33% |
| Q4 | 0.54% / 0.31% / 0.62% | 0.69% / 0.36% / 0.68% | 1.21% / 0.66% / 1.58% | 81.98% / 10.17% / 22.91% |
| Q5 | 0.56% / 0.31% / 0.64% | 0.71% / 0.36% / 0.70% | 1.24% / 0.66% / 1.63% | 82.91% / 10.18% / 24.22% |
| Q6 | 0.56% / 0.31% / 0.65% | 0.71% / 0.36% / 0.70% | 1.24% / 0.66% / 1.64% | 83.04% / 10.18% / 24.48% |
| Q7 | 0.56% / 0.31% / 0.65% | 0.72% / 0.36% / 0.71% | 1.25% / 0.66% / 1.65% | 83.07% / 10.18% / 24.57% |
| Q8 | 0.56% / 0.31% / 0.65% | 0.72% / 0.36% / 0.71% | 1.25% / 0.66% / 1.65% | 83.07% / 10.18% / 24.61% |

![Three repair menus across nine question budgets](curves.svg)

By Q8, expanded mutations beat original AOD by 40 exact edits and 172 counts, fell four cases short on locations, and recovered 25,034 fewer bounded behaviors. Only eight exact recoveries were common to those two menus. Their candidate sources, menu sizes and question paths differ. This experiment measures the whole change in menu policy. It does not isolate the contribution of any one grammar family or of a larger proposal budget.

## Why the archive looks different

Using the original 2,236 archived operator repairs with the historical availability gate, expansion increased bounded semantic recovery and decreased all three source scores. The expanded menu contained 2,013 archived repairs. One of those cases still had a split at Q8.

| Archived scoring, Q8 | Local | Expanded |
| --- | ---: | ---: |
| Exact edit | 1,447 (64.71%) | 1,189 (53.18%) |
| Locations | 1,461 (65.34%) | 1,209 (54.07%) |
| Count | 1,555 (69.54%) | 1,239 (55.41%) |
| Semantic with target required | 1,919 (85.82%) | 2,012 (89.98%) |

Using the primary v3.8 script on these same 2,236 rows, exact recovery fell from 100 to 69. The remaining 40,584 submissions drove the overall increase, from 33 to 211 exact recoveries. These two target definitions answer different questions. See the [archive comparison](archive-comparison.csv), [archive scores](archive.csv.gz) and [primary subgroup table](subsets.csv).

## Design and limitations

- The full cohort contains 21,857 submissions wrong in both directions, 12,733 underconstrained and 8,230 overconstrained. All 42,820 count once per round, including empty pools and repeated source bodies. The [18,778 correct controls](controls.json) received source generation and replay checks only.
- This is a fresh expanded run. The [original AOD](../oracle-v38/README.md) and [local](../mutations-v38/README.md) controls are the frozen earlier runs, joined by submission ID, path, label, scope, width, time and reference. Original AOD includes peer bodies, the original submission and generic constraints except on its worked example. Both mutation arms exclude those proposal sources.
- The generator keeps the entire local prefix and uses the AlloyStudio vocabulary for up to five disjoint source changes, capped at 160 total proposals per submission. The cap was reached on 42,252 submissions. Among new programs, all 13 categories and 63 of the 72 dictionary operators occurred in usable candidates. The [program table](programs.csv) counts candidate occurrences, with one count per represented label per candidate. Changes partitions the candidates, while subject, action and operator counts can overlap. The bounded and exact columns count final candidates in successful dialogues. Of 202 new exact successes, 198 used one change, two used two changes, and two used three. A structural change can replace many tokens.
- Of 6,795,250 raw proposals, 5,083,371 were usable. The field `typed` records the usable set after the existing exclusions. Native instrumented replay identified [4,917 excluded candidates](exclusions.csv) in 1,469 submissions. There were 4,916 higher-order declaration exceptions and one Alloy type error at #22052. All 2,483 prior exclusions recurred and no additional local candidate was excluded. See the [diagnostic report](exclusions.json).
- The supplied pair filters the menu. Each arm then takes the first most balanced split in its own survivor set on the same ordered instance bank. Alloy supplies distinguishing instances if needed. Only answers to selected questions filter candidates. The expanded run used 92,600 bank questions and 8,663 solver questions. Terminal outcomes carry forward.
- For a nonempty set of survivors, every candidate must recover the deterministic unit-token script to the primary nearest reference. Count requires the right number of edits. Location requires the same token or insertion-gap positions with repetitions. Exact also requires the same operations and token values. These scores include helper declarations, which the generator leaves fixed. The separate archive score requires that the archived endpoint be available and projects changes onto its operator vocabulary.
- Semantic recovery requires agreement among all survivors and the oracle within the recorded bounds. A later split refutes agreement at every earlier budget. By Q8 there were 10,537 equivalent pools, 29,390 with a common counterexample, 2,747 empty after the initial pair and 146 with another split available. No expanded verdict remained unresolved. The original AOD rates retain the five published unresolved checks as zero semantic credit.
- Eleven regular evaluations needed a longer concrete evaluation window. Five high-arity cases used [StudioUniv](../../tools/StudioUniv.java) for concrete voting, with Alloy evaluating atomic formulas and solving the original bounded queries. Of 49 initial solver timeouts, 30 completed on first retry and 19 on extended retry. Earlier answers were preserved. The checks kept the same instances, oracle, bounds and Q8 budget. Different solver runtimes and witness choices may change later question paths.

## Evidence and reproduction

[Inputs](inputs.json) · [Dialogue traces](dialogues.jsonl.gz) · [Per-submission scores](submissions.csv.gz) · [Summary](summary.json) · [Independent replay](audit.json)

The replay reconstructs each expanded program from its original source spans with only the learner body, tree and schema available. It checks the shared candidate prefix, eligibility masks, endpoint and bank predictions, labels and overlapping solver evidence. It independently aligns tokens and checks the archived gate, the nine score vectors and 108 paired comparisons. This replay uses stored bounded verdicts. The exclusion check reruns the affected concrete evaluations.

Verify from the AOD root with Python 3.10 and JDK 17. Run the checksum command before regenerating files.

```sh
sha256sum -c results/studio-v38/SHA256SUMS
python3 tools/report_studio.py -j 8
python3 tools/diagnose_studio.py -j 4
python3 tools/audit_studio.py -j 8 --check-exclusions
python3 tools/plot_studio.py
python3 -m unittest discover -s tests
```

For a fresh solver run, use a clean checkout with a separate empty `.cache`. The committed run used 15 regular workers. The five large products and later concrete retries ran alongside them, then the traces were merged. The following serial order uses the same policy. The regular runner flags any missing ordinary evaluations. If that occurs, inspect its log and use `finish_studio.py` to fill them before collection. The extension tool uses the per-submission retry files read by the original collector and retains whole-pool comparisons.

```sh
./compile.sh
javac -encoding UTF-8 -cp 'lib/*:.cache/classes' -d .cache/classes tools/Resume.java
python3 tools/check_studio_controls.py
python3 tools/retry_studio.py
python3 tools/retry_studio.py --merge
python3 tools/run_studio.py -j 15
python3 tools/finish_studio.py
python3 tools/extend_studio.py --initial --limit 30
python3 tools/extend_studio.py --limit 300
python3 tools/report_studio.py --collect
python3 tools/diagnose_studio.py -j 4
python3 tools/audit_studio.py -j 8 --check-exclusions
python3 tools/plot_studio.py
```
