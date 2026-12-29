# How AOD measures repair recovery

By Q8, the original AOD menu recovered the required behavior within bounds
for **83.07%** of incorrect submissions. It identified the exact primary
CanDis v3.8.3 edit for **0.56%**. Different formulas can give the same answers to
every question within the chosen bounds.

[Try a dialogue](using-aod.md) · [Open the local charts](http://127.0.0.1:8791/recovery) · [Verify the data](verification.md#corpus-replay)

## Results for 42,820 incorrect submissions

Q0 starts with the supplied pair. Q1–Q8 each allow one more question.
The exercise predicate supplies the answers. If questioning stops early,
the final state carries forward. Every rate uses all 42,820 incorrect
submissions, including repeated source texts.

The default charts use **CanDis v3.8.3**. The [rescore](../results/rescored-v383/summary.json)
keeps the questions, votes and bounded outcomes from all three menus fixed.
It checks all 128,460 dialogue records and recomputes edit scores for the
318 submissions per menu whose nearest references changed. The
[original v3.8 results](http://127.0.0.1:8791/recovery?cohort=full) remain
available in the chart selector.

| Q8 repair menu | Exact edit | Location | Count | Bounded semantics | Follow-up answers |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Original AOD](../results/rescored-v383/original.csv) | 240 (0.56%) | 308 (0.72%) | 534 (1.25%) | 35,571 (83.07%) | 95,152 |
| [Local mutations only](../results/rescored-v383/local.csv) | 133 (0.31%) | 155 (0.36%) | 284 (0.66%) | 4,358 (10.18%) | 49,032 |
| [Expanded mutations](../results/rescored-v383/expanded.csv) | 280 (0.65%) | 304 (0.71%) | 706 (1.65%) | 10,537 (24.61%) | 101,263 |

Original AOD rose from 0.89% bounded semantic recovery at Q0 to 81.98%
by Q4. Local mutations led on all three source measures through Q2.
The expanded menu recovered 202 exact edits missed by local mutations
and lost 55 when additional equivalent repairs survived.

[Expanded vs local, Q0–Q8](../results/rescored-v383/comparison.csv) · [Published v3.8 study](../results/oracle-v38/README.md)

### Why exact recovery stays low

Of the 35,571 original AOD dialogues that recovered the required behavior,
240 identified the primary edit, 13,331 retained it alongside other source
forms and 22,000 ended without it. In those 13,331 ambiguous cases, more
questions at the same bounds cannot separate the formulas. Crediting
unanimous agreement on **any one** nearest reference raises exact recovery
to 1,013 cases (2.37%). See the [dialogue audit](../results/rescored-v383/original-audit.json).

### The 2,236 archived repairs

The [archive charts](http://127.0.0.1:8791/recovery?cohort=archive) score
the original operator repair. If it is missing, every measure earns zero,
including semantics. Only 206 normalized archived bodies match the primary
v3.8.3 body and 1,437 match at least one nearest body.

Here, removing peer proposals raised Q8 exact recovery from 0.63% to
63.77% and reduced bounded semantic recovery from 90.61% to 85.82%.
Local mutations alone recovered 64.71% of edits. Expanded mutations
recovered 53.18%.

[Matched comparison with the original study](../results/matched-2236/README.md) · [Archive results by menu](../results/studio-v38/archive-comparison.csv)

## What the labels mean

ACGN v3.8.3 covers 181 exercises across 17 model families. The 18,778
controls are available for practice and excluded from the recovery rates.

| Label | Submissions | Starting evidence |
| --- | ---: | --- |
| Underconstrained | 12,733 | The submission accepts an invalid instance |
| Overconstrained | 8,230 | The submission rejects a valid instance |
| Both directions | 21,857 | One disagreement from a submission with both errors |
| Correct | 18,778 | One accepted and one rejected instance |
| **Total** | **61,598** | **42,820 disagreements and 18,778 controls** |

The default settings are scope 3, 4-bit integers and 1–10 steps for temporal
models. Of 434 reclassified cases, 370 use wider scopes, two a different
integer width, 60 a later observation and two the original bounds. AOD
replays each case at its recorded settings. Observation time can follow a
temporal loop. Two control examples alone cannot establish correctness.

[Provenance](../data/provenance.json) records the ACGN and AlloyStudio
revisions and input hashes. The importers check the v3.8 move ledger,
source hashes and all 61,598 paths and labels against the study crosswalk.
Historical AlloyStudio hints can point to other references and have no
role in classification or question selection.

## How questions work

Original AOD proposes up to 36 one- or two-site mutations, the submitted
body, frequent unlabeled bodies from the same task and simple cardinality
constraints. The worked example retains its 15 operator edits. Both mutation
menus exclude peer formulas. The [expanded grammar](studio.md) adds source
edits to the local menu.

Alloy typechecks proposals. AOD keeps the formulas consistent with the
starting pair and each answer, then asks about the instance that splits
the remaining formulas most evenly. If no sample separates them, Alloy
can search for a distinguishing instance. **Practice on another instance**
lets you keep labeling examples after the formulas agree. These simulations
measure what ideal answers reveal. Your own choices can produce other results.

## Where the targets come from

AOD checks the Fast and Certified scores from the
[CanDis v3.8.3 study](https://github.com/AlexandervonWu/ACGN/tree/v3.8.3/docs/experimental-results/v3.8.3)
for all 1,849,678 eligible comparisons. It retains 1,106,735 nearest pairs
from 4,323 references. For 5,481 submissions the minimum is unique. For
the 37,339 ties, AOD chooses the first reference by alias then source
path, both sorted lexicographically.

Compared with v3.8, the minimum distance changed for 1,157 submissions,
the set of nearest references changed for 318, and the primary reference
changed for 206. For example, [#337](http://127.0.0.1:8791/#337) previously
had only reference #263 at distance 11. It now has #253, #262 and #263 at
distance 12, with #253 first. Submission IDs and reference IDs are stable
across these two releases.

The [target import](../data/targets.json) supplies endpoints for scoring
only. Before typechecking and filtering, the original menu contains the
primary target for 13,571 submissions and some minimum for 27,730.
These are upper bounds on coverage. AOD can still score a dialogue when
the target is missing.

<details>
<summary>How AOD reconstructs a reference module</summary>

In 42,444 cases the primary reference comes from a student. Each rebuilt
module matches the source file's SHA-256. For the 376 oracle targets,
AOD selects the designated oracle body even when the file contains an
incorrect submission. It preserves exercise declarations and grading
commands. In 484 cases the primary edit also changes the support section
after the predicate. See the [bounded checks](verification.md#bounded-reference-checks).

</details>

## How exact recovery is scored

AOD [derives scripts](../recovery.py) from source endpoints. Each describes
one route to a reference. It cannot establish a learner’s actions or
CanDis operations. Scores require **every survivor in a nonempty pool** to
agree. A repair can exist outside the menu.

| Measure | What every survivor must recover |
| --- | --- |
| Count | The number of unit-cost token edits in the primary script |
| Location | The same sections and ordered token or insertion-gap positions, including repetitions |
| Exact edit | The full ordered script, including operations and replacement tokens |
| Bounded semantics | The exercise's behavior under its facts, scope, bitwidth and observation time. A counterexample disproves agreement. A timeout earns no credit. |

<details>
<summary>Token alignment and dialogue exports</summary>

AOD [normalizes](../study.py) whitespace, comments, operator aliases and
arrow multiplicities separately in the predicate body and support section.
Names, parentheses and operand order matter. Each section uses a minimum-cost
alignment with unit costs for insertion, deletion and replacement. Walking
left to right, ties favor copying, replacing, deleting, then inserting.
Insertions use gaps in the original zero-based token sequence and retain
their order. CanDis distance and token edit count use different units.

**Try your own repair** compares a draft against the target without changing
the menu. A version 2 dialogue stores the primary script, tied IDs, scores
by round and any current manual comparison under the existing `v38` key.
The `acgnRelease` field and the scored result’s `v38.release` identify the
actual release. The `archive` and `rounds[].recovery` fields preserve the
archived operator scores.

</details>
