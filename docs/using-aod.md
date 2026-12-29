# Edit an example and find a repair

In AOD, an *instance* is one possible output of an Alloy model. You decide
which outputs the exercise should allow. AOD keeps the formulas that agree
with your choices and asks about examples that distinguish them.

Example links open [AOD on your computer](http://127.0.0.1:8791/).
On another site or port, search **Submissions** for the number after
`#`. You can filter by model, task, label or the evidence for a v3.8
reclassification. On a phone, tap **Browse** first.

## Try the worked example

1. Open [#59861](http://127.0.0.1:8791/#59861) or choose **Worked example**.
   Keep **Original AOD** as the repair menu. The exercise requires at least
   one file in `Trash`. The submitted rule allows it to be empty.
2. Under **Your edit**, choose **Copy original**. Select `File$0` in the
   diagram and choose **+ Trash**. Now the file is in the trash, so choose
   **Accept** and **Start questions**.
3. For each follow-up, ask whether the trash contains a file. Choosing
   **Accept** twice narrows five formulas to three, then two. **Compare my
   labels with the reference** gives feedback without changing your answers.
4. Choose **Check in Alloy**. Both formulas agree with the reference within
   the displayed bounds. They change the same number of operators at the
   same locations as the archived repair, but two replacements still fit.
5. Choose **Save dialogue** for a JSON record of the examples, answers,
   candidates by round and checks. You can also download each formula as
   an `.als` file with a check against the exercise reference. Try
   **Undo answer** to explore a different choice.

You can switch submissions in the same tab. **Save before reloading** or
changing your instance or its label. Reloading clears progress, and editing
starts a new dialogue for that case.

## Edit a diagram

Choose **Diagrams ↓**. The original stays fixed. **Your edit** starts with
a suggested alternative. **Restore contrast** brings it back. You can edit
in the diagram, in **Expand ↗** or in the tables below it.

| To change | In **Your edit** |
| --- | --- |
| An object (atom) | Choose **+ Atom**, pick a type and choose **Create atom**. Select an atom to toggle its sets or **Remove atom** and its connections. |
| A connection (edge) | Drag between atoms or choose **Draw edge** and select the source and target. Choose the same atom twice for a loop. Pick the relation and any middle values when prompted. **Replace edge** changes an existing single target. |
| One relation row (tuple) | Select an arrow or its label, then use **×** on the exact row to delete it. One arrow can represent several rows. |
| A sequence over time | Choose a frame, edit it or change the loop target. The trees compare the displayed frames. The total below counts changes across the entire sequence. |

**Undo** restores up to 20 edits, including table and timeline changes.
It cannot recover cleared answers. Copying or restoring an instance resets
the edit history. Before starting questions, make sure the instances differ
and resolve any errors with declarations or Alloy facts.

## Follow a change across both trees

In [#6](http://127.0.0.1:8791/#6), select `Person$0` in the original.
The `Tutors` arrow from `Person$1` reverses in the edit. Blue marks
incoming connections, pink marks outgoing ones and a split outline means
both directions. The selected atom stays purple in both trees.

![Person$0 has one incoming and one outgoing arrow in the original, then four outgoing arrows and a loop in the edit](screenshots/neighbors.png)

- Green **+** marks additions, red **−** marks removals and amber **Δ**
  marks changes to membership or relation rows. Open the change count and
  select a row to center both trees. A dashed purple outline marks an
  empty position. Select a changed item in either tree to find its rows,
  then use **Previous** and **Next** to move between matches.
- Choose **Related** for all changes involving the
  selected atom, even in a middle column, or the selected arrow’s visible
  relations and direction. **All changes** restores both lists.
- Choose **in**, **out** or **loop** to filter both trees and both lists.
  Each tree counts arrows separately. In [#26435](http://127.0.0.1:8791/#26435),
  select `State$0`. **0/16 in** means the source filter hides all 16 incoming
  arrows. Choose that count to include every source while keeping each
  relation filter. Choose it again or press Escape to restore the view.

Drag the dotted background to pan both trees. Use **+**, **−** or **Fit**
to zoom together. Click the percentage to return to 100% at the selection
or root. On larger diagrams, use **Find atom** or change the source filter.

Hover to preview, or hold for half a second on a touch screen and slide
between items. Lift to dismiss. Tap to select and use **Your edit ↓** or
**↑ Original** to switch views on a phone. With a keyboard, use arrow keys
in the original or change list, Tab in the editor and Enter or Space to
select. Escape clears the selection. See [more diagram examples](visual-review.md).

## Compare repairs

**Original AOD** can include formulas from other submissions. **Local
mutations only** changes operators in this submission. **Expanded mutations**
also tries structural edits from [AlloyStudio](studio.md). Switching menus
for the first time copies your edit and label. Each menu keeps its own answers.

- **Reproduce an exact match.** In [#52568](http://127.0.0.1:8791/#52568),
  keep **Original AOD** and the suggested contrast. Start questions, answer
  **Reject, Accept, Reject, Accept** and choose **Compare edits**. The
  candidate count falls from 34 to 16, 9, 7 and finally one. The survivor
  matches the primary CanDis v3.8.3 repair, reference #3732.
- **Write a repair.** In [#6](http://127.0.0.1:8791/#6), start questions
  and open **Repairs**. Under **Try your own repair**, enter a predicate body
  and optional helpers. **Compare my repair** compares normalized source
  tokens without running your draft. **Explore all 24 references** shows
  equally close alternatives and their edits. Download any as an Alloy module.
- **See the study results.** Open [Recovery](http://127.0.0.1:8791/recovery)
  or the [archive](http://127.0.0.1:8791/recovery?cohort=archive). Select
  Q0 for the starting pair or Q1–Q8 for follow-ups. The [charts](recovery.md)
  use saved answers from the reference predicate. Switch from v3.8.3 to the
  v3.8 study to compare scores on the same dialogues. Your answers stay separate.

## Get a hint

**Explain example** opens a summary. **Explain question** offers a hint
while you decide. Only **Send** calls an AI provider and may incur a charge.
On a public site, only that step requires sign-in. See [how to preview
the data and follow links in an explanation](explanations.md).
