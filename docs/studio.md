# Expanded mutations in AOD

Select **Expanded mutations** at the top of an exercise. Edit the contrast, label it, and start questions. Each menu keeps its own answers. The first switch to another menu carries the edited contrast and label across. Returning to an earlier menu restores its own session. A saved dialogue includes the mode, surviving candidate indices, the grammar revision and the source edits for the added formulas.

On [#59861](http://127.0.0.1:8791/#59861), the learner writes `lone File - Trash`. Replacing `lone` with `some` and dropping the left side of the difference produces `some Trash`. AOD can now propose that repair even when peer formulas are disabled. Under **Repairs**, expand its two source edits to see what changed. The two operations are one possible way to generate the formula. The experiment separately aligns the final tokens with the primary v3.8 target.

## What comes from AlloyStudio

The [versioned vocabulary](../data/studio-grammar.json) comes from AlloyStudio v0.0.10-alpha at `e94c53f24bbf451bf976a62c677b2e203f37be9d`. It includes all 72 named operators and the 13 concrete categories in the canonical repair language. Its metadata pins both Python modules, the language specification, EBNF, operation guide and [license](../lib/AlloyStudio-LICENSE.txt).

AlloyStudio's deployed dictionary encodes feedback. Its ASRL/1 language addresses an immutable canonical learner snapshot and keeps target operands private. AOD implements its own executable **source-level subset**. It reads a learner syntax tree and materializes CREATE, UPDATE and DELETE operations at raw source occurrences. AOD does not execute ASRL/1 addresses, recover private operands, or import AlloyStudio rankings. The opaque feedback encoding and AOD's local, inspectable source changes have different purposes.

| Family | Examples of generated changes |
| --- | --- |
| CONTROL, COMPARISON | Add or remove negation, change a connective, flip membership or inequality, exchange conditional branches |
| MULTIPLICITY, BINDING | Change `one` to `lone`, express multiplicity with a cardinality comparison, change quantifier or domain, introduce or remove `disj` |
| VARIABLE_USE, REFERENCE, CONSTANT | Pick an in-scope variable by lexical slot and arity, substitute a schema name, change a value within the signed bitwidth |
| RELATION, OPERATOR | Insert or remove a join, transpose or closure, change product qualifications or restriction. The operator dictionary preserves ambiguity for `+`, `-` and `*` |
| TEMPORAL | Add or remove future and past modalities or prime, change a binary temporal operator in a temporal exercise |
| CALL, ARITHMETIC | Change paired ordering calls, exchange arguments, collapse a call, try integer operations where an arithmetic call exists |
| STRUCTURE | Drop a subexpression, rewrite a comparison or a conjunction, or introduce a formula in an empty body |

The vocabulary is larger than the set of legal edits for any predicate. For example, `exactly` belongs in command scopes. AOD keeps those scopes fixed. The corpus also has no two-argument calls to the arithmetic functions handled by the generator. The [program counts](../results/studio-v38/programs.csv) show what actually entered this experiment.

## Generation and replay

1. [Extract learner trees](../tools/build_studio_tree.py) with the bundled Alloy parser from the declaration prefix, submitted body and helper suffix. The grading predicate is excluded. The [inventory](../data/studio-trees.json) covers 61,598 submissions with 1,045,853 occurrences, 119 empty bodies and 139 opaque subexpressions. Synthetic terms without a source token have no token replacement site. Implicit operators can still support a rewrite of the enclosing expression.
2. Verify the ID and body hash. Compute lexical scopes and available declaration names. Generation reads the learner source, tree and schema only. Correctness labels, reference answers, edit distances, peer formulas and archived targets play no part in the search. An empty body permits a new multiplicity formula over a declared name.
3. Keep the local menu in its original order, up to 36 proposals. Rotate new single changes across nodes and categories. Reserve approximately one third of the remaining slots for combinations. A deterministic shuffle seeded with the body's SHA-256 mixes feasible lengths from two to five. Fill free slots with remaining single changes. Exclude repeated normalized token sequences among new proposals. The overall cap is **160 proposals before Alloy checks**. This is a sample, with neither exhaustive search nor an optimality guarantee.
4. Every new edit records the original node, subject, action, old and new text and a half-open character interval `[start,end)`. Indices start at zero in the **untrimmed** body. Changes in a program share one snapshot and have disjoint spans. Replay validates old text and concatenates the replacements in source order. An empty body uses node `-1` for its insertion gap. Typed AST context guides generation. Alloy parses the resulting source again, including its precedence and grouping.
5. Discard formulas that fail parsing, typing, temporal eligibility or concrete evaluation. Evaluate the supplied pair and ask follow-ups only when they separate remaining candidates. A larger menu can supply a missing repair or leave several different source edits with identical bounded behavior. The [experiment](../results/studio-v38/README.md) measures both effects.

## Extending the grammar

Add a learner-side rule to [studio_mutations.py](../studio_mutations.py). Bind each replacement to an existing node or a known insertion point. Keep independent source reads immutable, check any new operator against the pinned vocabulary, and include a regression in [test_studio.py](../tests/test_studio.py). Use a separate run directory and record new hashes when the generator changes. One new operation can change the sampled combinations and later questions.

The shipped vocabulary and trees are sufficient for the app and analysis. To regenerate them from a local AlloyStudio clone that contains the pinned commit, run from AOD with Python 3.10 and JDK 17.

```sh
python3 tools/import_studio_grammar.py /path/to/AlloyStudio
python3 tools/build_studio_tree.py --jobs 6
python3 -m unittest discover -s tests
```
