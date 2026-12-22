# Comparing Alloy instances across screen sizes

Start [AOD locally](../README.md#start), open a submission below and choose
**Diagrams ↓**. The screenshots come from Chromium with the bundled v3.8 data.

## Follow one arrow across two trees

In [submission 6](http://127.0.0.1:8791/#6), filter both sides to
`Person.Teaches`. Select the arrow from `Person$0` to `Class$2` in the
original. Its purple outline stays in both trees while you hover over
`Person$0` in the edit. The other arrows still show additions and removals.

![Both trees with the same selected arrow and hovered atom at 1360 × 880](screenshots/compare.png)

## Compare an atom’s connections

In [submission 6](http://127.0.0.1:8791/#6), choose **All relations** on
both sides and select `Person$0`. In the original, `Person$1` has a blue
outline because its `Tutors` arrow points to `Person$0`. In the edit, the
arrow reverses and `Person$1` has a pink outline. The counts change from
one incoming and one outgoing arrow to four outgoing arrows and one loop.
The dashed red line and green additions still identify the edits.

![The Tutors arrow between Person$0 and Person$1 reverses, and the edit adds a self-loop](screenshots/neighbors.png)

## Filter both trees by direction

With `Person$0` selected, click **1 out** in the original or **4 out** in
the edit. Both lists show three added tuples. The unchanged arrow to
`Class$2` stays visible in both trees. Click a row to locate its arrow,
then choose **1 loop** in the edit to see just the self-loop. Click
the active count again to restore the previous view.

![One original and four edited outgoing arrows with the three added tuples above both trees](screenshots/outgoing.png)

## Locate a change

In the same submission, filter both trees to `Class.Groups`. Open **17 changes**
and select the removal of `Class$0 → Person$1 → Group$2`. Both trees center
the arrow to `Group$2`. Its label shows `Person$1` in the original and
`Person$0` in the edit. Escape clears the selection.

![The selected change and its matching arrows centered at 1920 × 1080](screenshots/change.png)

## Find every change on an arrow

Select the same arrow from `Class$0` to `Group$2` in either tree. Both
lists open and highlight two changes. Use **Next** to move from the
removal with `Person$1` to the addition with `Person$0`. **Previous** moves
both lists back. Selecting a single row isolates just that tuple.

![Both lists displaying the first of two matches for the selected arrow](screenshots/selection.png)

## Filter changes around one atom

In [submission 58227](http://127.0.0.1:8791/#58227), select `File$0` in
**Your edit** and choose **Related**. Both lists narrow from nine changes
to four. The highlighted rows show the new atom and its membership in
`Trash`. The two remaining rows show an outgoing link to `File$2` and an
incoming link from it. The split outline around `File$2` marks those two
directions. Select either link to inspect it, then choose
**All changes** to see all nine rows again.

![Four changes involving File$0 including both directions of File.link](screenshots/related.png)

## Jump between trees on a phone

In [submission 24167](http://127.0.0.1:8791/#24167), tap `Node$0`, then
**Your edit ↓**. Tap the outlined atom in the edit to open its controls.
**↑ Original** returns to the same atom. Selecting a node preserves answers.
Changing the instance starts a fresh dialogue.

<img src="screenshots/phone.png" width="390" alt="Editable Node$0, the original shortcut and atom controls on a 390 × 844 phone">

## Explore a dense graph on a tablet

[Submission 26435](http://127.0.0.1:8791/#26435) has 2,448 transition
tuples in the original. The initial source filter displays the 137 tuples
from `State$0`. Select it to compare its membership across trees.
**0/16 in** shows that the current source hides all incoming arrows.

<img src="screenshots/tablet.png" width="768" alt="State$0 outlined in both trees with different membership at 768 × 1024">

Choose **0/16 in** to reveal 16 incoming arrows in the original and one
in the edit. The lists show 135 changed transition tuples. Click
**16 in** again to return to the `State$0` source.

<img src="screenshots/incoming.png" width="768" alt="The original sources form a column of arrows into State$0 next to the single edited incoming arrow">

## Switch between overview and detail

In [submission 11281](http://127.0.0.1:8791/#11281), expand the original,
select **All sources** and choose **Fit**. All 67 atoms fit inside the
overview. At this scale, use the shape to navigate. For readable labels,
choose **Find atom** or select an item and click the zoom percentage.
With no selection, the percentage returns to the root at 100%.

## Repeat the review

With [the test dependencies](../README.md#verification) and the loopback
server running, use `node tests/diagram-responsive-browser.cjs`. The test
opens each of the four submissions at 320 × 640, 390 × 844, 768 × 1024,
1360 × 880 and 1920 × 1080 CSS pixels. It also checks phone navigation,
dialog fit, zoom reset and atom lookup in selected combinations. Touch
input and device scaling are emulated by Chromium. Run
`node tests/diagram-selection-browser.cjs` to check selection in both
directions, `node tests/diagram-related-browser.cjs` to check the related
change filter, `node tests/diagram-neighbors-browser.cjs` to check the
highlighted connections, `node tests/diagram-direction-browser.cjs` to check
the three direction filters and `node tests/responsive-shell-browser.cjs` to check the
landscape submission drawer and the narrow recovery table.

Review the files in `.cache/visual-review/` for readability, clipped
controls and missing highlights. The checks assert geometry and behavior
without requiring pixel-identical fonts across operating systems.
To refresh the examples after inspection, run

```sh
cp .cache/visual-review/1360x880-6-compare.png docs/screenshots/compare.png
cp .cache/visual-review/1920x1080-6-neighbors.png docs/screenshots/neighbors.png
cp .cache/visual-review/1360x880-6-outgoing.png docs/screenshots/outgoing.png
cp .cache/visual-review/1920x1080-6-change.png docs/screenshots/change.png
cp .cache/visual-review/1920x1080-6-selection.png docs/screenshots/selection.png
cp .cache/visual-review/1360x1080-58227-related.png docs/screenshots/related.png
cp .cache/visual-review/390x844-24167-edit.png docs/screenshots/phone.png
cp .cache/visual-review/768x1024-26435-source.png docs/screenshots/tablet.png
cp .cache/visual-review/768x1024-26435-incoming.png docs/screenshots/incoming.png
```
