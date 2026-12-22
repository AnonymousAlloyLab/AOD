# Why source recovery fell on the 2,236 archived submissions

**Equivalent peer formulas are the main reason AOD rarely identifies one archived edit.** Keeping the archived target fixed, removing peer proposals raised Q8 exact recovery from 14 to 1,426 cases. Changing the target also matters. On the original study's unchanged predictions, switching to the primary v3.8 reference reduced exact recovery from 799 to 74. These effects overlap.

The comparison uses the same 2,236 submissions from 130 tasks everywhere unless a subset is explicitly named. It counts repeated submissions separately, matching the original study. The original baseline is the pooled search with the true edit count hidden.

## The same archived target and scoring rule

All four columns below require the archived operator repair to be available. A missing repair earns zero on every metric, as in the original study. Each measure requires unanimity among the remaining candidates. Every row allows at most eight follow-up questions.

| Q8 method | Exact edit | Location | Count | Semantic with target required |
| --- | ---: | ---: | ---: | ---: |
| Original | 799 (35.73%) | 814 (36.40%) | 910 (40.70%) | 2,188 (97.85%) |
| AOD | 14 (0.63%) | 18 (0.81%) | 18 (0.81%) | 2,026 (90.61%) |
| AOD without peer proposals | 1,426 (63.77%) | 1,439 (64.36%) | 1,518 (67.89%) | 1,919 (85.82%) |
| AOD with local mutations only | 1,447 (64.71%) | 1,461 (65.34%) | 1,555 (69.54%) | 1,919 (85.82%) |

![Recovery by follow-up budget](curves.svg)

[Q0–Q8 counts and rates](rates.csv) · [Paired changes](transitions.csv) · [Subgroup results](subsets.csv)

### What happened to the 799 original successes?

- **One** remained exact in full AOD, and AOD gained 13 different exact recoveries.
- **55** had no archived target in the AOD menu.
- **743** retained the archived target alongside other bounded-equivalent repairs. All 743 had a different peer formula. In 723 the only competing formulas were peers. The other 20 also had a competing cardinality constraint. The fresh run without peers recovered 690 of these original successes.

The same mechanism affects locations and counts. Of 809 lost location recoveries, 750 still had the archived target. Of 905 lost count recoveries, 832 still had it. A single alternative with different sites, a different edit count or a rewrite outside the operator vocabulary can break unanimity.

Take [case 25328](http://127.0.0.1:8791/#25328) in `lts/inv2`. The archive changes `no Init` to `one Init`. After one answer, full AOD keeps that repair, `#Init = 1` and `one i : Init { }`. The third is the primary v3.8 target. All three have the same bounded behavior. The original run and the fresh AOD run without peers each end with just `one Init`. More output questions within these bounds cannot discriminate among those three formulas.

### Why a smaller menu can have higher exact recovery

The original study sampled operator substitutions at depths one through five. It enumerated single edits and sampled at most 1,024 per larger depth before typechecking. AOD uses up to 36 local one- or two-site mutations, frequent unlabeled peer bodies, the submitted body and simple cardinality constraints. The worked example retains its special menu. The median original menu had 163 usable repairs versus 81 AOD proposals. The median final pool on observed dialogues contained two distinct normalized bodies in the original study and seven in AOD.

For the two new runs, the AOD starting pairs, settings, oracle, bank and question policy stayed fixed. Each run chose its own follow-ups. The first removed only entries tagged `peer`. A body originally proposed as a mutation kept that tag even if peers had also submitted it. The second retained only entries tagged `mutation`. The shared candidate indices, pair votes, bank order, votes and labels were checked against the full AOD traces. Both reruns finished all 2,236 cases without solver timeouts.

**The cost of narrowing the menu is reduced coverage.** Removing peers lost the archived repair on another 107 rows. Without requiring an archived target, bounded semantic recovery fell from 2,231 (99.78%) to 1,995 (89.22%). The restricted menu made the source easier to identify, while the full menu solved more exercises. On the 1,918 rows where all four menus contained the archived edit, the original, full AOD and AOD without peers recovered it exactly in 36.97%, 0.73% and 74.30% of cases respectively.

## Holding the scoring algorithm fixed and changing the target

This table uses the same token alignment for both endpoints. It scores every existing pool even if the chosen target is unavailable. The 48 original sampling misses have no dialogue and retain zero credit. The semantic column measures bounded behavior independently of target availability.

| Q8 predictions | Target | Exact edit | Location | Count | Bounded semantics |
| --- | --- | ---: | ---: | ---: | ---: |
| Original | Archived | 799 (35.73%) | 814 (36.40%) | 910 (40.70%) | 2,188 (97.85%) |
| Original | v3.8 primary | 74 (3.31%) | 74 (3.31%) | 80 (3.58%) | 2,188 (97.85%) |
| AOD | Archived | 14 (0.63%) | 34 (1.52%) | 34 (1.52%) | 2,231 (99.78%) |
| AOD | v3.8 primary | 3 (0.13%) | 21 (0.94%) | 21 (0.94%) | 2,231 (99.78%) |
| AOD without peers | v3.8 primary | 81 (3.62%) | 81 (3.62%) | 105 (4.70%) | 1,995 (89.22%) |

Only 206 archived bodies equal the primary v3.8 target after normalization. The archived body occurs among the nearest tied or unique references on 1,436 cases. The median target length changes from one recorded operator substitution to ten unit-cost token edits. Only 207 submissions have the same edit count under both definitions. The primary v3.8 reference follows the fixed ordering of nearest CanDis references. It need not reproduce the recorded source change.

Rescoring the original survivor sets against the archived endpoint using the [AOD token alignment](../../README.md#how-exact-recovery-is-scored) reproduced the original outcomes on every submission at every round. On the AOD pools, the archived operator vocabulary gives less credit for location and count than token alignment because it rejects candidates that cannot be represented as operator substitutions. This is why the two tables differ.

The original 799 exact recoveries become 74 by changing the target first, or 14 by changing the predictions first. Changing both leaves three. Adding the two losses would double-count cases.

## What the comparison controls

The 2,236 rows map to 1,028 distinct historical source and repair groups. The source crosswalk checks IDs, paths, task names and source hashes. All rows still carry an incorrect v3.8 label. Restricting the [42,820-row AOD result](../oracle-v38/README.md) to these rows changes exact recovery from 0.56% to 0.13%, location from 0.72% to 0.94% and count from 1.25% to 0.94%. The large drop relative to the original study therefore persists on exactly the same cohort.

The original and AOD runs differ in other ways. Only eight ordered starting pairs match literally after tuple-order normalization, with atom names retained. The starting label sequences differ on 567 submissions. Declared scopes differ on 1,315 rows. Environment tokens differ on 957, and oracle text differs on 95. A textual difference alone does not establish a semantic difference. The historical selector searched for balanced solver splits and used a fallback on difficult cases. AOD first chooses the most balanced split in its bank and then asks Alloy for a witness if needed. Each uses the last state for later budgets after the dialogue ends.

Among the 610 submissions with matching declared scope, normalized environment and oracle text, original exact recovery was 178 (29.18%), full AOD recovered 6 (0.98%) and AOD without peers recovered 346 (56.72%) using the archived target. This subset still allows different starting pairs. The full AOD versus no-peer rerun is the controlled comparison for the peer effect. The historical comparison alone does not isolate question policy or solver scope.

## Evidence and reproduction

- [Cohort](cohort.csv.gz) links v3.8 IDs to historical lines and records target and context comparisons. [Menus](menus.csv.gz) provides coverage, questions, terminal outcomes, pool sizes and alternative proposal types.
- [Submission scores](submissions.csv.gz) gives Q0–Q8 flags for each ID, menu and scoring method. [Summary](summary.json) contains the matched counts. In [rates.csv](rates.csv), `archive` denotes the operator score with the original target requirement, `aligned` uses token scripts to the archived endpoint and `primary` uses token scripts to the primary v3.8 endpoint. For full AOD the last view exactly matches the prior per-submission results.
- [Original pools](archive.json.gz) contain the reconstructed Q0 bodies and ordered survivors by stage. The [import manifest](archive-inputs.json) identifies the historical inputs. Original results use recorded votes, oracle answers and audited solver verdicts. The import reproduced every published per-row score.
- [Full AOD](../oracle-v38/dialogues.jsonl.gz) supplies the matched baseline. [Without peers](no-peers.jsonl.gz) and [mutations only](mutations.jsonl.gz) are new Alloy runs. Their [run manifest](runs.json) binds them to the original AOD inputs. No interactive app behavior was changed.

To verify and recompute the comparison from the repository root using the committed evidence, run

```sh
sha256sum -c results/matched-2236/SHA256SUMS
python3 tools/compare_matched.py
python3 tools/plot_matched.py results/matched-2236/rates.csv results/matched-2236/curves.svg
python3 -m unittest discover -s tests
```

To repeat the two new Alloy runs, use a separate clean checkout on Linux with the bundled libraries. Solver witness choices can vary. The historical import is optional and needs the original sibling `output` study tree with its Python code and evidence archives.

```sh
./compile.sh
python3 tools/run_matched.py -j 8
# Optional rebuild of historical inputs
python3 tools/import_archive_pools.py --output ../output
python3 tools/compare_matched.py
python3 tools/plot_matched.py results/matched-2236/rates.csv results/matched-2236/curves.svg
```
