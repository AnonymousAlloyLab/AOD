# Explaining Alloy examples

In [submission 59861](http://127.0.0.1:8791/#59861), the trash must contain
a file. There is only one file, and it sits outside the trash. The submitted
rule counts files **outside** the trash and allows up to one. That is why
the rule lets this example through even though the trash is empty.

Choose **Explain example** above the diagrams for a summary. To get
a walkthrough like the one below, select a model. On a public site, sign
in or create an account to send a request. Local installations use a
[configured key](ai-setup.md) or ask for your key in the dialog.
Expand **Review what will be shared** to inspect the teaching
instructions and structured data. The send button names the provider.
Sending can cost money. Close the dialog to read the explanation
alongside the diagrams. Editing the instance clears the old explanation.

![An explanation of why visiting an empty frame again differs from starting there](screenshots/explanation.png)

On [submission 58227](http://127.0.0.1:8791/#58227), the files appear in
frame 2. The trace then loops to frame 1. The screenshot shows a response
from GPT-6.2 Sol after AOD supplied this sequence explicitly.

Choose **Explain question** for a hint on the current follow-up or open
an earlier question in **Your evidence**. The hint describes the objects
and asks what to count, trace or compare. You still choose **Accept** or
**Reject**. A remaining counterexample in **Repairs** has its own
explanation button.

## Preview a match without scrolling

Hover over an underlined name or phrase in an explanation. A blue outline
shows its object or arrow wherever it appears in the displayed diagrams.
Here, hovering over `Class$2` in [submission 6](http://127.0.0.1:8791/#6)
highlights the class in both trees.

![Class$2 outlined in blue in the explanation and both trees](screenshots/hover-trees.png)

Hover over an object, an arrow or its label to highlight the matching
words. When the explanation is out of view, a short excerpt appears
beside the pointer. In this follow-up, the arrow connects `Person$0`
to `Class$1`. The highlighted word **teaches** explains what it means.

![The teaching arrow beside the sentence that describes it](screenshots/hover-question.png)

If the diagram is out of view or a filter hides the object, hovering
over the text shows the object's sets or the connection's details.
Moving away clears the preview. Hovering leaves your selection, scroll
position, zoom, filters and frame in place. It makes no model request.

**On a touch screen**, hold an underlined phrase, object, arrow or arrow
label still for about half a second. Once the blue outline appears, slide
your finger to preview each item you pass over. You can move between the
diagram and any visible underlined words. Crossing a gap clears the
outline until you reach another item. Lift your finger to finish.

Try holding **teaches** in the explanation, then sliding down to
`Class$1` in the diagram. Both mentions of the class light up. Passing
over **Accept** or **Reject** leaves the question unanswered.

| Hold **teaches** | Slide to `Class$1` |
| --- | --- |
| ![The word teaches and its matching arrow are outlined](screenshots/slide-start.png) | ![The class and its two mentions are outlined at the same scroll position](screenshots/slide-end.png) |

Your selection, edits and scroll position stay in place. A quick tap
still jumps to the match. To scroll or draw an arrow, start moving your
finger before the preview appears. If the explanation is out of view,
the preview shows the matching sentence.

![The teaching arrow and both endpoints stay visible below the matching sentence on a phone](screenshots/touch-preview.png)

## Find an object or arrow

In this response for [submission 6](http://127.0.0.1:8791/#6), select
**Person$1** to find the person, **Class$2** to find the class, or
**teaches** to follow the arrow from that person to that class.
The links work in the dialog and in the explanation above the trees.

![The person, teaching relationship and class are separate links](screenshots/explanation-links.png)

AOD opens the relevant frame and centers both trees on the selection.
It clears a direction filter and reveals hidden connections as needed.
Here the edit removed the teaching arrow, so a dashed outline marks its
place on the right. If two arrows have the same endpoints but involve
different people, the captions show who appears on each side.

![The teaching arrow in the original and the empty slot in the edit](screenshots/explanation-teaches.png)

For a follow-up, an earlier answer or a remaining counterexample, links
stay in that example's own diagram. Use **↑ Explanation** to return to
the same words. Press **Escape** in the diagram to clear the selection.
These actions keep edits and answers intact and make no provider request.

AOD checks each proposed link against the objects and complete ordered
rows in the supplied frame. If several arrows share one phrase, choose
the exact connection below the sentence. AOD can also recognize object
names and direct arrows in plain text. Mentions it cannot match stay
plain text. A link confirms that the item exists in the example. You
still need to check what the explanation says about it.

## Find a mention from the diagram

Once you have an explanation, select an object or arrow in either tree.
AOD scrolls to the matching words. In the example below, selecting
`Person$1` finds two mentions. The current one is purple and the other
is gold. Use **‹** and **›** to step through them.

![Person$1 highlighted twice in the explanation with the first mention selected](screenshots/explanation-mentions.png)

If the same object or connection appears on both sides, AOD starts with
the passage about the side you selected. For an arrow, the relation,
direction and every value must match. For example, a different person
assigned to the same group in the same class counts as a different
assignment. Only mentions from the displayed frames qualify. If nothing
matches, you stay in the diagram.

The same controls work on a question, a previous answer or a remaining
counterexample. Each diagram searches only its own explanation. Here,
selecting the arrow from `Person$0` to `Class$1` finds **teaches**.

![A teaching arrow located in a follow-up hint on a phone](screenshots/explanation-question-mention.png)

Choose **↓ Back to diagram** to return to the selection, including an
open editor or expanded view. Press **Escape** in the highlighted note
to return and clear the selection. Looking up mentions never sends an
API request, edits the instance or answers a question.

## Choosing a model

Start with **GPT-6.2 Sol** for a concise explanation of why the submitted
rule and the exercise disagree. In the pilot it explained why 17 initial
states could count as one with four-bit integers in
[submission 26435](http://127.0.0.1:8791/#26435). It also distinguished
a shared destination from a path that ignores arrow directions in
[submission 24167](http://127.0.0.1:8791/#24167).

For Gemini users, **Gemini Helium** covered both distinctions and responded
faster in this sample. Its explanations tended to be longer.
**GPT-6.1 Terra** gave the shortest walkthroughs. It described the 17
initial states correctly but omitted the reason the count wrapped.

| Model and official API page | Standard USD per million text tokens, input / output | Median seconds | Median words |
| --- | ---: | ---: | ---: |
| [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) | $2 / $10 | 2.64 | 66.5 |
| [Gemini Helium](https://aistudio.google.com/docs/models/gemini-helium) | $1.50 / $7.50 | 1.65 | 83 |
| [GPT-6.1 Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra) | $1 / $5 | 2.78 | 52 |
| [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) | $0.30 / $2.50 | 1.01 | 62.5 |
| [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | $0.10 / $0.50 | 2.57 | 64 |

Prices checked on December 22, 2026. Check the provider's current prices,
billing tier and data terms before sending. Flash-Lite mixed up the original
and edited counts on #26435 and invented a student name in #6. Luna
sometimes printed internal field names. AOD now screens for these naming
errors. It cannot verify every claim or ensure that a hint never implies
the answer.

The providers describe the models and their limitations in the
[GPT-6.2 system card](https://deploymentsafety.openai.com/gpt-6-2-astra-sol/),
[Terra addendum](https://deploymentsafety.openai.com/gpt-6-1-terra/),
[Luna addendum](https://deploymentsafety.openai.com/gpt-6-luna-october-28-2026-addendum),
[Helium card](https://deepmind.google/models/model-cards/gemini-helium/)
and [Flash-Lite card](https://deepmind.google/models/model-cards/gemini-3-5-flash-lite/).
The recommendation above comes from trying the models on AOD examples.

### What the pilot measured

The [30 request measurements](explanation-pilot.csv) cover one run per
model on the bundled pairs for #59861, #24167, #6, #26435 and #58227,
plus the first follow-up for #59861. Each model saw the same examples and
teaching instructions. The adapters used low reasoning effort for OpenAI
and minimal thinking for Gemini, with a 1,400-token output limit.
Times cover one provider call through parsing, rounded to hundredths of
a second. Up to four models ran concurrently. Words are whitespace-separated
across the three output strings. All 30 calls returned structured text.

This small review looked at factual accuracy, plain language and whether
the follow-up left the decision open. It did not measure learning outcomes
or establish a general speed or quality ranking. Several models missed
the earlier visit to frame 2 on #58227. After the pilot, AOD added the
sequence of frames through the observation time and stricter output checks.
Separate live checks of Sol and Helium then explained the prior visit.
Those checks are excluded from the table.

## What leaves the computer

The browser requests a preview from the AOD server. AOD reconstructs
the evidence from the catalog and the single instance in view. A generation
request sends that snapshot to the selected provider with the instructions
and a schema for three paragraphs and a list of diagram links.
No provider request runs in the background when
you browse, edit, answer or open the preview.

- For a pair, the provider sees the prompt, submitted predicate body, original
  instance and known labels, and the current edit. Your label for the edit
  stays local.
- For a question or remaining counterexample, only the prompt, schema,
  bounds and that example are included. The provider receives no reference
  formula, labels, predictions, previous answers, candidate list or file paths.
- Instances include set members, typed relation rows, frame order, loop
  target and evaluation time. Relations with more than 48 rows have exact
  counts, counts per source and 12 sample rows marked incomplete. This
  affected 100 of the 61,598 bundled pairs. A missing sample row does not
  establish that a connection is absent.

On local installations the browser can hold a key per provider in
memory after sending. **Forget keys** clears them. AOD sends a typed key
to its loopback server in a request header and forwards it only to the
corresponding HTTPS API. Configured keys stay on the server. Provider
credentials, passwords and session tokens are excluded from model input
and saved dialogues. Only the server configuration can set a gateway
address. Provider retention policies still apply.
OpenAI requests use the [Responses API](https://developers.openai.com/api/docs/guides/structured-outputs)
with `store: false`. Gemini uses
[generateContent](https://aistudio.google.com/docs/structured-output?generate-content=true).
Closing the dialog cannot recall a request already sent.

Automated tests use mocked provider responses. They require no key and
make no paid requests. To repeat a live comparison manually, open the
same submission and contrast, preview its data and choose each model in
turn. Review the explanation against the facts in the diagrams.
