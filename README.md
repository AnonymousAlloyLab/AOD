# AOD · Output-directed debugging for Alloy

Explore 61,598 paired Alloy submissions from ACGN v3.8. Edit an instance,
answer follow-up questions yourself, and see which formulas still fit your
examples. The app runs locally and includes the corpus, example pairs, and
Alloy runtime. All 42,820 incorrect submissions have a v3.8 source edit
target. The 18,778 correct controls stay unscored for edit recovery.

![An atom outlined in blue and its selected teaching relation in purple in both trees](docs/screenshots/compare.png)

In [submission 6](http://127.0.0.1:8791/#6), filter both trees to
`Person.Teaches`. Select the arrow to `Class$2`, then hover over
`Person$0` to see the two highlights together.
[See the phone and tablet examples](docs/visual-review.md).

## Start

Use **Windows, macOS or Linux** with a modern browser and Java 17+.
Install Python 3.13+ on Windows or Python 3.10+ on macOS and Linux.

| Platform | Start from the AOD folder |
| --- | --- |
| Windows | Double-click `run.cmd` or use `.\run.cmd` in PowerShell |
| macOS and Linux | `sh run.sh` |

The [portable ZIP](docs/portable.md) needs only a Java runtime.
Get the **AOD-portable** artifact from a successful
[portable build](https://github.com/AnonymousAlloyLab/AOD/actions/workflows/portable.yml)
and extract the enclosed `AOD.zip` to a new folder. The source checkout
requires a JDK with `javac`. Both launchers work from either distribution.
For [Windows IIS](docs/iis.md), run the public profile behind HTTPS
and use a dedicated IIS site root.

Open [AOD](http://127.0.0.1:8791/). To change the loopback port, use
the option `--port 8792`. Stop the server with Ctrl+C. The app needs no package
installation or access to the original study directories. The first evaluation
starts a Java worker and can take a few seconds.

## Explain an example in plain language

Open [the worked example](http://127.0.0.1:8791/#59861) and choose
**Explain example**. AOD shows a summary. Review the data and choose
**Send** to make one provider request, which may incur a charge.
Browsing, editing, answering questions, inspecting the preview and
running recovery are open to everyone. They make no AI requests.

- **Local use** needs no account. Enter a key in the dialog or set one
  in the private root file `aod.config.json`. The app uses a configured
  key automatically when you choose **Send**. GPT-6.2 Sol is the default
  when OpenAI is configured and Sol is enabled.
- **Public sites** require sign-in only for provider calls. Choose
  **Create account** in the explanation dialog and answer the site's
  registration question. The site supplies the API keys.

See [AI setup and public deployment](docs/ai-setup.md) and the
[example configuration](aod.config.example.json) for the enabled model
lists, OpenAI, Anthropic, Gemini, DeepSeek and other OpenAI-compatible gateways.

Try **GPT-6.2 Sol** for an explanation of the rule or **Gemini Helium**
for a faster walkthrough. **Explain question** asks for a hint and leaves
the decision to you. An explanation can be wrong. It never changes the
exercise, answers or repair scores.

Hover over an underlined name or phrase to highlight its object or arrow.
Hover over an object or arrow to highlight its mentions in the explanation.
If the match is out of view, a small preview appears beside the pointer.
Moving away clears the preview and leaves your selection in place.
On a touch screen, [hold the name, phrase, object or arrow](docs/explanations.md#preview-a-match-without-scrolling)
for about half a second. Slide between objects, arrows and underlined
words to preview each match without scrolling. Lift to dismiss or tap to jump.

Select an underlined name such as `Person$1` or a connection such as
**teaches** to center and highlight it in both trees. In a follow-up,
the link opens the matching spot in that question's diagram. Choose
**↑ Explanation** to return to the sentence. These jumps work locally.

You can also start in the diagram. Select an object or arrow to scroll
to its mentions in the explanation. Use **‹** and **›** to step through
matches, then **↓ Back to diagram** to resume where you were.

Keys entered in the local dialog stay in tab memory until **Forget keys**
or reload. The server keeps configured keys out of the browser.
Saved dialogues exclude credentials and AI explanations.
[See an example, model comparison and data-sharing details](docs/explanations.md).

## View instances and recovery

Select **Diagrams ↓** on any submission to jump to the original and editable
instances. Diagrams also appear in follow-up questions and answer history.
The [branching example](http://127.0.0.1:8791/#24167) has two children
under one node. [Shared children](http://127.0.0.1:8791/#24069) and
[cycles](http://127.0.0.1:8791/#22879) keep their directed links. Atom
labels show set membership. Arrows name relations and group tuples with the
same endpoints. Middle columns appear on the arrow. The complete tuples
remain in the editor.

The trees share one layout. Atoms with the same name occupy matching
positions, and shared arrows take the same route. If an atom is missing,
its position stays empty on that side. Editing or filtering can rearrange
both trees together.

Hover over an atom, arrow or arrow label to highlight its match in blue.
Click or tap to keep a purple outline. Select in the original to compare
without opening the editor. In the original, navigate with the arrow keys
and press Enter or Space to select. Escape or a click on empty space clears
the selection. On phones, **Your edit ↓** and **↑ Original** jump between
the two views. Arrows match by source, target and at least one common
visible relation, even if a middle value changed.

Select an atom to trace its visible connections in both trees. Blue
outlines mark incoming arrows and their sources. Pink outlines mark
outgoing arrows and their targets. An atom linked in both directions
has a split outline.

Click **in**, **out** or **loop** below either tree to filter both diagrams
and both change lists for that atom. Each count measures arrows in its
own tree. One arrow can bundle several changed tuples. Self-loops appear
only under **loop**. Use **Related** for memberships and tuples that
mention the atom in a middle column.

In [submission 26435](http://127.0.0.1:8791/#26435), select `State$0`.
**0/16 in** means the source filter hides all 16 incoming arrows.
Click that count to include every source while keeping each tree’s
relation filter. Inspect any row, switch directions, or click the
active count again to restore the previous source and list filters.
Escape clears the direction first, then the selection.

Use **+**, **−** or **Fit** on either tree to zoom both. Fit shows the full
layout. For large graphs, click the zoom percentage to return to 100% at
the selection or root. **Find atom** jumps to any displayed atom at 100%
when six or more atoms are shown. Scroll or drag the dotted background to pan.
Dragging an editable atom still draws an edge. The source and relation
filters work independently. Follow-up questions and history have their own
zoom and scroll positions.

Green **+** marks additions in **Your edit**.
Red **−** and dashed lines mark removals in the original. Amber **Δ** marks
an atom whose sets changed or an arrow whose underlying tuples changed.
Signed set names and middle values identify what changed. Expand the change
count above either tree and **select a change** to center its atom or
arrow label in both views at 100%. The list also supports ↑, ↓, Home,
End and Enter or Space. AOD adjusts filters that hide the target.
A dashed purple outline marks an empty position when an item exists on
only one side. The caption identifies the exact change, including middle
values on grouped arrows. Navigation preserves your edits and answers.

You can also start from either tree. Select a changed atom or arrow to
open both lists and scroll to the first match. Each atom matches its own
addition, removal and membership changes. An arrow matches every changed
tuple for its visible relations in that direction. **Previous** and
**Next** move both lists together. Selecting one row singles out that change.

Choose **Related** above either list to filter both lists to the selection.
For an atom, this includes incoming and outgoing edges and every changed
tuple containing it in a middle column, even outside the current diagram
filters. A self-loop appears once. For an arrow, the filter keeps its
direction and visible relations. Click any result to inspect it while
keeping the list filtered. Select another atom or arrow to follow it,
or choose **All changes** to restore the full lists.

For temporal models the trees compare the displayed frames. Choosing a frame
also selects it in the other trace when it exists. If the frame numbers
differ, both numbers appear above the diagrams. The total below the pair
covers the entire trace, including changes to its length and loop target.

Edit the tree under **Your edit**, inline or expanded. The comparison,
questions and answer history are read-only.

- Select **+ Atom** and choose a type. Select an atom to toggle its set
  memberships or remove it along with its dependent tuples.
- Drag from one atom to another, or use **Draw edge** and select the source
  and target. Choose the same atom twice for a loop. The dropdowns also
  reach atoms outside the current branch. Choose the relation or middle
  atom when prompted. Confirm **Replace edge** to change a single target.
- Select an arrow or its label, then choose the exact tuple to delete.
  For keyboard input, use Tab and Enter or Space. Escape clears a selection.
- **Undo** in the diagram restores up to 20 instance edits, including edits
  made in the tables and timeline. It resets when the editor reloads or
  you copy or restore an instance. Changing the instance clears the current
  dialogue, including any answers. Undo restores only instance data.

For a [dense example](http://127.0.0.1:8791/#26435), use the source and
relation filters, **Fit**, zoom or **Expand ↗**. Dense diagrams initially
focus on one source and show the displayed and total tuple counts. Choose
**All sources** to see every branch. Very wide graphs can scroll inside
the viewport. Edits and time-frame changes redraw the diagram.

Open [Recovery](http://127.0.0.1:8791/recovery) in the header to compare
the three repair menus. Select Q0–Q8 or click a point on any curve. The
[archive view](http://127.0.0.1:8791/recovery?cohort=archive) uses the
original operator target and availability gate. These charts show the saved
oracle experiments. Your interactive answers remain local to the exercise.

**Original AOD** stays selected by default. **Local mutations only** keeps
the original operator changes. **Expanded mutations** retains them and adds
source edits using [AlloyStudio's vocabulary](docs/studio.md). Both mutation
menus exclude peer formulas. Switching menus initially copies your contrast
and label. Returning restores the answers for that menu. Under **Repairs**,
expand the source edits for any added candidate to inspect the replacements.

## Try the worked example

1. Open [submission #59861](http://127.0.0.1:8791/#59861). It allows a file
   system with an empty Trash. The exercise requires at least one file in Trash.
2. Under **Your edit**, choose **Copy original**. Include `File$0` in
   `Trash`, select **Accept**, then **Start questions**.
3. Decide whether each output satisfies the exercise. Choosing **Accept** twice
   narrows five matching formulas to three, then two. **Undo answer** lets you
   explore another choice. **Compare my labels with the reference** gives
   feedback without changing your answers.
4. Select **Check in Alloy**. In this example the remaining formulas agree
   with the reference within bounds. They recover the archived edit count and
   locations while leaving two possible replacements.
5. Use **Save dialogue** to download the edited pair, answers, remaining
   candidate indices by round, and any checks as JSON. Each formula has an
   `.als` download that includes a check against the exercise reference.

Browse by model, task, label, or reclassification evidence. The number after
`#` in the URL is the one-based v3.8 source catalog row. Switching cases keeps
progress in the current tab. Reloading clears it. Editing the pair or changing
its label starts a new dialogue for that case.

The left instance is fixed evidence. The right instance starts as a suggested
contrast with the opposite reference label. It may differ by several changes.
Use **Copy original** to make a smaller edit or **Restore contrast** to start
over. Change atoms, set membership, and relation tuples. For temporal models,
edit individual frames and the loop target. Declaration checks and Alloy facts
must hold before the dialogue starts.

## Compare repairs on any incorrect submission

For an example outside the historical archive, open
[#52568](http://127.0.0.1:8791/#52568) and keep the supplied contrast. Choose
**Start questions**. Answer **Reject, Accept, Reject, Accept**, then choose
**Compare edits**. This sequence narrows 34 formulas to 16, 9, 7, and finally
one. The survivor recovers the primary v3.8 edit, reference #3732. This is
one reproducible dialogue. The overall recovery rate depends on the answers.

Try [#6](http://127.0.0.1:8791/#6). Choose **Start questions**, then open
**Repairs** after any number of answers. **Compare edits** scores the surviving
formulas. **Try your own repair** lets you write a predicate body and optional
helper declarations. You can also use a surviving formula as a draft.
The manual comparison checks normalized source tokens only. AOD does not run
user-supplied code or add the draft to the candidate menu.

This submission has 24 equally near references. **Explore all 24 references**
shows their source files and ordered edits. Select a reference to download
the reconstructed Alloy module. [#25030](http://127.0.0.1:8791/#25030)
illustrates a replacement that also introduces a function. The research
archive's [worked example](http://127.0.0.1:8791/#59861) has both kinds of
scores.

### Where the targets come from

AOD imports both sets of CanDis scores for 1,849,678 eligible comparisons
and cross-checks the minima against the study index. It retains all 1,106,192
minimum-distance pairs from 4,323 references. Of 42,820 queries, 5,466 have
one minimum and 37,354 have ties. Among ties the primary reference follows
the v3.8 producer's order by reference alias and source path, both sorted
lexicographically. Numeric IDs identify references within this release.

For 42,444 cases with a student reference as the primary target, the rebuilt module matches
the referenced file's SHA-256. The 376 primary oracle references select the
designated oracle body even if the enclosing file contains an incorrect
submission. AOD preserves the exercise declarations and grading commands.
In 484 cases the primary edit changes the support section after the predicate.
[Import report and input hashes](data/targets.json)

The v3.8 ranking supplies reference endpoints. AOD **derives** deterministic
edit scripts from those endpoints. They describe one route to the reference.
They do not establish an original sequence of actions by a learner or a
CanDis internal operation trace. Historical recovery stays separate. Only
206 of the 2,236 archived revised bodies match the primary v3.8 body under
token normalization, and 1,436 match a body among all nearest alternatives.

### How exact recovery is scored

1. Tokenize the body and support section separately using the study's
   whitespace, comment, operator alias, and arrow multiplicity normalization.
   Names, parentheses, and operand order matter.
2. Compute a minimum-cost alignment in each section with unit costs for
   insertion, deletion, and replacement. Walk left to right, preferring a
   copy, replacement, deletion, then insertion when costs tie. An insertion
   uses a gap in the original zero-based token sequence. Repeated insertions
   retain their order. CanDis distance and token edit count have different units.
3. Compare each surviving script with the primary script. Count requires the
   same number of edits. Locations require the same section and token or gap
   positions, including repetitions. Exact recovery requires the same ordered
   operations and replacement tokens. Each metric requires a nonempty pool
   and every survivor must agree. A unique match to a different tied reference
   is reported separately. Bounded semantic agreement is a separate result.

The scoring targets never supply proposals or select questions. Before
typechecking or filtering, the existing menu contains the primary target on
13,566 submissions and some minimum on 27,744. These are upper bounds on
menu coverage. A score is available even when the menu misses the target.
Use manual comparison to evaluate a different repair. Saving a version 2
dialogue includes the primary script, the tied IDs, per-round scores and any
manual comparison for the current round under `v38`. The existing `archive`
and `rounds[].recovery` fields retain their historical meanings.

## Oracle experiment on all 42,820 incorrect submissions

With the supplied instance pairs and oracle answers, bounded semantic
recovery rose from 0.89% at Q0 to 83.07% at Q8. Exact recovery of the
primary v3.8 edit reached 0.56%. Many different repairs agreed on all
outputs within the recorded bounds.

See the [Q0–Q8 report](results/oracle-v38/README.md) for all four metrics,
[recovery curves](results/oracle-v38/curves.svg), [counts and rates](results/oracle-v38/rates.csv),
and instructions for replaying the 95,152 follow-up answers.

The [full mutation-only rerun](results/mutations-v38/README.md) compares all
four recovery measures at Q0–Q8 for exactly the same 42,820 submissions.
Local mutations led on source recovery through Q2. By Q8, AOD recovered
240 exact primary edits and 35,571 bounded behaviors, compared with 133
and 4,358 for mutations only. [Paired gains and losses](results/mutations-v38/comparison.csv)

The [expanded mutation experiment](results/studio-v38/README.md) retains the
local menu and adds bounded source changes without peer proposals. It used
101,263 oracle answers. By Q8, exact recovery reached 280 cases (0.65%),
location 304 (0.71%), count 707 (1.65%) and bounded semantics 10,537 (24.61%).
The [paired analysis](results/studio-v38/comparison.csv) checks gains and losses
against the local menu. On the original archive target, exact recovery fell
from 64.71% to 53.18% as more equivalent alternatives survived.

The [matched comparison on 2,236 archived submissions](results/matched-2236/README.md)
replays the original and AOD predictions against both source targets. It
also reports two fresh runs that test how peer proposals affect recovery.
With the archived target fixed, excluding peer proposals raised Q8 exact
recovery from 0.63% to 63.77% while reducing bounded semantic recovery.

## What the labels mean

The 17 model families contain 181 exercises. ACGN v3.8 assigns these labels.

| Label | Submissions | Starting evidence |
| --- | ---: | --- |
| Underconstrained | 12,733 | An invalid instance the submission accepts |
| Overconstrained | 8,230 | A valid instance the submission rejects |
| Both directions | 21,857 | One concrete disagreement from a submission with both kinds of error |
| Correct | 18,778 | A control with one rejected and one accepted example |
| **Total** | **61,598** | **42,820 disagreements and 18,778 controls** |

The v3.8 checks use scope 3 and 4-bit integers by default, with 1–10 steps
for temporal models. The reclassification ledger covers 434 submissions.
Of these, 370 use wider scopes, 2 use a different integer width, 60 use a
later observation, and 2 have evidence at the original bounds. AOD uses the
recorded scope, width, and observation when replaying evidence and checking
formulas. The displayed time may step through the loop. Correct labels come
from v3.8. Replaying two control examples alone cannot establish correctness.

[Provenance](data/provenance.json) records the pinned ACGN and AlloyStudio
revisions and input hashes. The importer joins paths through the v3.8 move
ledger and checks every source hash. The study importer also verifies all
61,598 paths, labels, and hashes against the project's crosswalk. Historical
AlloyStudio AST hints can refer to a different nearest reference. They do
not determine the labels or guide question selection.

## How questions and repairs work

- The original AOD menu keeps the worked example’s 15 operator edits. For other cases it
  includes up to 36 one- or two-site mutations, the submitted body, frequent
  bodies from the same task, and simple cardinality constraints. The generator
  does not use peer labels or the archived target. Alloy typechecks the proposals.
- AOD keeps formulas consistent with the initial pair and your answers. It asks
  about the available output that divides the remaining formulas most evenly.
  If the sample cannot separate a group, Alloy can search for a new example.
  **Practice on another instance** also lets you label examples when the
  remaining formulas agree.
- **Bounded agreement** requires the solver to find no difference among
  survivors or with the reference at the displayed settings. A disagreement
  produces a concrete example. A timeout leaves the check unresolved. An empty
  menu means the proposals failed to fit the answers. A valid repair may still
  exist outside that menu.
- For 2,236 cases the original study recorded an operator repair. AOD compares
  all survivors with that target, scoring the number of changed operators,
  their token positions, and the exact normalized edit separately. A metric
  requires agreement from every survivor in a nonempty set. Other cases have
  the derived v3.8 score alone. The new interactive dialogues use your choices.

## Verification

Build the portable archive with `python tools/package.py` from the checkout.
This creates `dist/AOD.zip` and `dist/AOD.zip.sha256` using a new Java build,
the bundled libraries and an explicit list of runtime files. To test an
extracted copy, run `python tests/package_smoke.py PATH/TO/AOD`.
The [portable workflow](.github/workflows/portable.yml) tests the same
archive on each platform and provisions a temporary Windows Server IIS
site with ARR, HTTPS and no providers.

The [authentication proof](proof/README.md) checks all 34 HTTP routes.
Only public `POST /api/explain` needs a session. The proof follows the
SQLite transactions through concurrent registration, login, logout,
reservation, rollback and provider dispatch. Run
`python3 -I -B proof/check.py` with the pinned Lean toolchain to replay it
offline. The [live API results](results/ai-access/live.json) come from a
separate opt-in test with temporary settings. CI never uses provider keys.

Run the following from the repository root. In a separate terminal start
`./run.sh --config aod.config.example.json` for the smoke and browser tests.
The blank keys exercise local key entry independently of your private config.
The account test creates temporary local and public servers and replaces
the provider transport with a fixture. The diagram corpus check uses Node.js (tested on v26).
The browser tests use Playwright with Chromium. Set `CHROMIUM` to use
an existing browser executable. For a fresh test environment, run
`npm install --no-save --no-package-lock playwright@1.62.1` and
`npx playwright install chromium --only-shell`.

```sh
python3 -m unittest discover -s tests
python3 tools/smoke.py --port 8791
node tests/browser.cjs
node tests/account-browser.cjs
node tests/explanation-browser.cjs
node tests/explanation-hover-browser.cjs
node tests/explanation-touch-browser.cjs
node tests/explanation-links-browser.cjs
node tests/explanation-mentions-browser.cjs
node tests/studio-browser.cjs
node tests/layout-browser.cjs
node tests/diagram-edit-browser.cjs
node tests/diagram-touch-browser.cjs
node tests/diagram-diff-browser.cjs
node tests/diagram-align-browser.cjs
node tests/diagram-change-browser.cjs
node tests/diagram-selection-browser.cjs
node tests/diagram-related-browser.cjs
node tests/diagram-neighbors-browser.cjs
node tests/diagram-direction-browser.cjs
node tests/responsive-shell-browser.cjs
node tests/diagram-highlight-browser.cjs
node tests/diagram-responsive-browser.cjs
node tests/diagram-diff-corpus.mjs
node tests/recovery-browser.cjs
```

The [GitHub checks](https://github.com/AnonymousAlloyLab/AOD/actions/workflows/checks.yml)
run on pushes to `main` and on pull requests. The responsive test saves
screenshots in `.cache/visual-review/`. Each run uploads them as
`diagram-screenshots` for 14 days.

The corpus checks run independently of the server and update the replay reports.
The first two checks use five workers.

The published study manifests retain their original hashes. For historical
experiment reruns use the [pre-portability sources](https://github.com/AnonymousAlloyLab/AOD/tree/183a607f746b1a80dd3e6a26e3fc7dc8cd0dab9e)
on Linux. The offline experiment scripts and pinned Lean verifier retain
their Linux environment. The portable ZIP contains the interactive app,
solver, data and report exports.

```sh
./compile.sh
python3 tools/examples.py --check
python3 tools/check_questions.py
python3 tools/check_recovery.py
```

| Report | Verified coverage |
| --- | --- |
| [Example replay](data/replay.json) | 123,196 endpoints checked against the original submissions and references, zero errors |
| [Extra examples](data/questions.json) | One distinct, legal follow-up example evaluated per supplied pair, zero errors |
| [Live API](data/smoke.json) | 208 cases covering 181 tasks, 17 control families, and 10 revised settings. Of these, 201 had a split in the sample and Alloy separated 2 more |
| [Script replay](data/recovery.json) | 42,820 primary scripts reconstructed, including 119 empty bodies. Every positive and negative scoring fixture passed. |
| [Target verification](data/targets-replay.json) | All 85,640 primary endpoints agreed with the exercise. All 5,631 distinct combinations of patched module and settings typechecked. |

### Bounded checks of derived references

Alloy established bounded agreement for 42,813 primary targets. Seven cases
timed out at enlarged scopes (12099, 12213, 28254, 28284, 28378, 28421, 28445).
Across the primary and tied targets, 5,616 of 5,631 distinct checks completed.
The 15 timeouts affect 57 of 1,106,192 pairs. No check returned a counterexample.
The app flags unresolved checks separately from lexical recovery.

To rerun this optional check, use the commands below in sequence after
compilation. The verifier writes a report and exits with status 1 when
diagnostics remain. Each retry reads the preceding report and revisits
only timeouts. Solver timing can vary by machine.

```sh
python3 tools/verify_targets.py
python3 tools/verify_targets.py --retry glucose --timeout 60 --tie-timeout 9
python3 tools/verify_targets.py --retry minisat --timeout 40 --tie-timeout 10
```

The concrete replay does not exercise every possible
edit, question sequence, or candidate menu. The smoke test also covers four
bounded agreements and one remaining counterexample when the sample ran out
of distinguishing questions.

## Optional data rebuild

The committed data is ready to use. To rebuild from the original research
inputs in a fresh checkout, supply the trees listed in
[provenance.json](data/provenance.json) and the study's extracted `output`
directory. The AlloyStudio tree needs its benchmark payloads and AST responses.
The Java archives are the pinned ACGN copies, including its trimmed Alloy 6.2.0
distribution. [Dependency hashes](lib/dependencies.json) distinguish upstream
and bundled files. Source project notices are in `lib/`.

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

The seed builder caches solver results in `.cache/witnesses.jsonl`. For
reclassified cases the example builder reads the v3.8 directional evidence.
The example builder verifies the resulting pairs before updating the replay
report. Run the target verification above for updated bounded results.
Restart AOD to load rebuilt data, then run
`python3 tools/smoke.py --output data/smoke.json` to refresh the API report.
