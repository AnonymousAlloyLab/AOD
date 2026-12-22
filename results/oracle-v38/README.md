# Oracle recovery on 42,820 incorrect ACGN v3.8 submissions

**Alloy confirmed semantic recovery in 35,571 cases (83.07%) by Q8. The survivors agreed on the primary source edit in 240 cases (0.56%).** Four questions captured most of the semantic gain. Q5 through Q8 added 469 semantic recoveries and 10 exact edits. No additional exact edits were recovered after Q5.

The oracle answered 95,152 follow-ups, averaging 2.22 per submission. AOD drew 89,390 from the question banks and generated 5,762 with Alloy. The second column counts submissions that reached each question. All percentages use 42,820 as the denominator.

| Budget | Reached | Exact edit | Location | Count | Semantic |
| --- | ---: | ---: | ---: | ---: | ---: |
| Q0 | 42,820 | 0 (0.00%) | 0 (0.00%) | 5 (0.01%) | 381 (0.89%) |
| Q1 | 42,259 | 3 (0.01%) | 8 (0.02%) | 72 (0.17%) | 7,652 (17.87%) |
| Q2 | 33,388 | 59 (0.14%) | 109 (0.25%) | 239 (0.56%) | 23,675 (55.29%) |
| Q3 | 14,928 | 187 (0.44%) | 250 (0.58%) | 458 (1.07%) | 32,581 (76.09%) |
| Q4 | 3,830 | 230 (0.54%) | 295 (0.69%) | 519 (1.21%) | 35,102 (81.98%) |
| Q5 | 620 | 240 (0.56%) | 304 (0.71%) | 531 (1.24%) | 35,502 (82.91%) |
| Q6 | 102 | 240 (0.56%) | 304 (0.71%) | 531 (1.24%) | 35,556 (83.04%) |
| Q7 | 23 | 240 (0.56%) | 308 (0.72%) | 535 (1.25%) | 35,570 (83.07%) |
| Q8 | 2 | 240 (0.56%) | 308 (0.72%) | 535 (1.25%) | 35,571 (83.07%) |

[View the four curves](curves.svg) · [Download the counts and rates](rates.csv) · [Inspect individual scores](submissions.csv.gz)

## Why exact recovery stays low

The primary edit was present in 13,566 usable menus (31.68%). Those cases all reached bounded agreement by Q7. The [independent audit](audit.json) partitions the 35,571 Q8 semantic recoveries into three groups.

| Primary source edit at Q8 | Submissions |
| --- | ---: |
| All survivors recover it | 240 |
| It survives alongside other normalized source forms | 13,326 |
| It is absent from the surviving pool | 22,005 |

For the 13,326 ambiguous cases, further answers about outputs within these bounds cannot distinguish the surviving source forms. A different criterion for the source target also changes the result. Allowing unanimous recovery of **any one** of the nearest v3.8 references raises Q8 exact recovery to 1,021 cases (2.38%).

## What remained at Q8

In 7,227 cases Alloy found a counterexample to the survivors' common behavior. Sixteen pools were empty. Two submissions used the full eight questions. Case 43131 reached bounded agreement and case 52793 still had a distinguishing example after Q8. Five further submissions ended in solver timeouts.

Those five timeouts all involved `productionLineNew/inv9` at scope 19. The primary rates give them no semantic credit. A [supplementary Lean proof](../../tools/Station.lean) establishes the three surviving formulas' equivalence to the oracle on finite workstation graphs. The [linkage check](station-proof.json) verifies the concrete declarations, reference text and survivors for cases 28254, 28284, 28378, 28421 and 28445. The translation from Alloy to graph predicates was manual. [Counting these five](with-graph-proof.csv) raises Q8 semantic recovery to 35,576 (83.08%). It leaves all edit metrics unchanged.

## How to interpret the rates

Every row uses the same 42,820 submissions. The 18,778 v3.8 correct controls are outside the experiment. Each submission has weight one, including repeated source texts. The cohort has 21,857 cases labeled both, 12,733 underconstrained and 8,230 overconstrained across 181 exercises.

Q0 starts with the original instance and the suggested contrast. The exercise predicate supplies both labels. Q1 through Q8 each allow one more informative follow-up. AOD asks the first question that maximizes the smaller side of the split among surviving formulas. If none of the sampled instances splits the pool, Alloy searches for one at the submission's recorded bounds. The selection rule sees only survivor votes. Filtering uses only the answer for the selected question, even though the batch evaluates bank labels ahead of time. The final state carries forward when questioning stops. A split found after Q8 establishes disagreement without using a ninth answer to filter the pool.

The app's menu combines source mutations, frequent unlabeled peer bodies from this corpus and simple cardinality constraints. The worked example keeps its original menu. Of 3,788,308 proposals, 3,344,129 passed the eligibility and evaluation filters. As in the app, candidates with an unknown concrete vote are excluded. This affected 2,483 candidates across 914 submissions. All submissions remained in the denominator. This is a within-corpus simulation. It measures the information supplied by ideal answers given those menus and starting pairs. It does not estimate how often a person would answer correctly.

Each metric requires a **nonempty** pool and agreement by **every** surviving formula.

- **Exact edit** requires the full ordered edit script to the primary v3.8 reference, including replacement tokens.
- **Location** requires the same body or helper section and the same token or insertion-gap positions, including repetitions.
- **Count** requires the same number of normalized unit-cost token edits.
- **Semantic recovery** requires bounded agreement with the exercise oracle under the original model facts, scope, bitwidth and observation time. A later distinguishing question witnesses disagreement at every earlier round. When the pool no longer splits, Alloy checks the common behavior against the oracle. Lack of a verdict earns no credit.

The scripts are derived from the [v3.8 endpoints](../../README.md#where-the-targets-come-from). The 2,236 archived repairs remain separate. AOD uses the producer's fixed ordering to choose the primary reference for the 37,354 submissions with ties. The targets enter only after the dialogue is fixed. The `any_nearest` column credits a pool that unanimously recovers one normalized nearest endpoint, including a tied alternative. [Target-required rates](target-required.csv) show the effect of assigning zero to every metric whenever the primary target is missing from the usable menu. This keeps the same denominator.

## Evidence and replay

- [Rates](rates.csv) include counts, percentages, the number reaching each question and unresolved checks. At Q0 the `answered` column counts all starting pairs.
- [Submission scores](submissions.csv.gz) contain case IDs, primary references, settings, pool sizes and individual outcomes at all nine budgets. [Summary](summary.json) gives totals.
- [Dialogues](dialogues.jsonl.gz) store retained menu indices, pair votes, ordered bank votes and labels, follow-up choices, solver witnesses and terminal verdicts. A dash skips bank evaluations for a candidate already eliminated by the pair. The `attempts` field records prior solver timeouts when retried.
- [Run inputs](inputs.json) identify the base revision and hash the input data, libraries and batch code. [Bank replay](banks.json) verifies the regenerated question bank for each submission. [Dialogue audit](audit.json) independently reconstructs the survivor sets and token alignments and verifies all 36 primary counts. The audit uses stored oracle labels and solver verdicts.
- [Live app comparison](api-comparison.json) checks the menu indices, pair and active bank votes, bank labels and solver question answers on the first incorrect case per exercise and the examples named in the file. The 183 distinct cases cover all 181 exercises. All 26,664 pair votes, 79,666 active bank votes, 4,421 bank answers and 16 solver answers matched.

From the AOD repository root, verify the committed artifacts without rerunning the solver.

```sh
sha256sum -c results/oracle-v38/SHA256SUMS
python3 tools/audit_experiment.py
python3 tools/check_banks.py
```

To regenerate the tables and chart from the frozen dialogues, run

```sh
python3 tools/report_oracle.py
python3 tools/plot_oracle.py results/oracle-v38/rates.csv results/oracle-v38/curves.svg
```

### Fresh solver run

Use a separate clean checkout on Linux. The measured run used Python 3.10.11, OpenJDK 17.0.21.1, the bundled Alloy runtime and nine batch workers. The commands below seed the nine expensive cases first, so the regular runner can skip them. The measured run identified these cases after their initial evaluation exceeded 30 seconds. The specialized evaluator enumerates the same universe using bit masks for the last quantified variable, including integer and ordering atoms. Alloy still supplies the oracle and searches for distinguishing instances. Case 13355 required a longer solve limit of 120 seconds.

```sh
./compile.sh
javac -encoding UTF-8 -cp 'lib/*:.cache/classes' -d .cache/classes tools/Resume.java
mkdir -p .cache/oracle-v38
python3 tools/univ_cases.py --output .cache/oracle-v38/slow.jsonl
python3 tools/oracle.py -j 9
python3 tools/resume_oracle.py
python3 tools/verify_survivors.py
python3 tools/verify_survivors.py --solver sat4j --input glucose-individual.retry --limit 15
python3 tools/report_oracle.py --collect
python3 tools/audit_experiment.py
python3 tools/plot_oracle.py results/oracle-v38/rates.csv results/oracle-v38/curves.svg
```

The batch gives each regular solve 15 seconds. Timeouts are retried with Glucose for 30 seconds, then with separate comparisons of each surviving formula against the oracle using Glucose for 10 seconds and SAT4J for 15 seconds. The individual checks require agreement from every survivor. Of the 12 terminal timeouts in the first pass, one was resolved by Glucose and six by individual SAT4J checks. Timings and solver witness choices can vary. For a fresh API comparison, start `./run.sh` in another terminal, then run `python3 tools/compare_oracle.py` followed by `python3 tools/check_banks.py`. The optional proof supplement uses `python3 tools/station_proof.py` with Lean 4.37.1 and is specific to the five recorded timeouts.
