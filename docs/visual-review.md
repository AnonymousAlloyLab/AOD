# Visual walkthrough

[Start AOD](standalone.md), open an example below and choose **Diagrams ↓**.
The [editing guide](using-aod.md) explains the controls. These examples
use Chromium and the bundled v3.8 data.

## Compare two trees on a desktop

In [submission 6](http://127.0.0.1:8791/#6), filter both trees to
`Person.Teaches`. Select the arrow from `Person$0` to `Class$2` in the
original. Its purple outline stays in both trees while you hover over
`Person$0` in the edit.

![Selected arrow and matching atom in both trees](screenshots/compare.png)

| Try this | What to look for |
| --- | --- |
| Choose **All relations** and select `Person$0`. | [The Tutors arrow reverses](screenshots/neighbors.png). The outline on `Person$1` changes from blue to pink. |
| Click **1 out** or **4 out**. | [Three additions](screenshots/outgoing.png) appear in both lists. Choose **1 loop** to isolate the loop. Click again to restore the view. |
| Filter to `Class.Groups`. Under **17 changes**, select the removal of `Class$0 → Person$1 → Group$2`. | [Both trees center the arrow](screenshots/change.png). Its label changes from `Person$1` to `Person$0`. |
| Select the arrow to `Group$2` and choose **Next**. | [Two matching rows](screenshots/selection.png) show the removal and addition. Press Escape to clear the selection. |
| In [submission 58227](http://127.0.0.1:8791/#58227), select `File$0` in the edit and choose **Related**. | [Four of nine changes remain](screenshots/related.png). The split outline on `File$2` indicates both an incoming and an outgoing link. |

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

[See the incoming arrows in both trees](screenshots/incoming.png).

## Switch between overview and detail

In [submission 11281](http://127.0.0.1:8791/#11281), expand the original,
select **All sources** and choose **Fit**. All 67 atoms fit inside the
overview. At this scale, use the shape to navigate. For readable labels,
choose **Find atom** or select an item and click the zoom percentage.
With no selection, the percentage returns to the root at 100%.

<details>
<summary>Reproduce the screenshots and interaction checks</summary>

Follow the [browser test setup](verification.md#browser-tests).
Run `node tests/diagram-responsive-browser.cjs` with the server running.
Chromium emulates touch and device scaling. The review covers 320 × 640,
390 × 844, 768 × 1024, 1360 × 880 and 1920 × 1080 CSS pixels.

Inspect `.cache/visual-review/` for readability, clipped controls and
missing highlights. The tests check layout and behavior, allowing for
different system fonts. To refresh the examples after inspection, run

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

</details>
