# Explain an Alloy example

Why does [#59861](http://127.0.0.1:8791/#59861) allow an empty trash can?
The [exercise](using-aod.md#try-the-worked-example) requires a file in the
trash. The submitted rule counts files
*outside* the trash and allows up to one. The only file is outside, so the
rule lets this example through.

## Ask for a walkthrough or a hint

1. Choose **Explain example** for a summary, or **Explain question** for
   a hint about what to count, trace or compare. You can also revisit an
   answer in **Your evidence** or a counterexample in **Repairs**.
2. Select a [model](#choosing-a-model) and expand **Review what will be
   shared** to inspect the instructions and example. Anyone can preview.
3. Locally, AOD uses a [configured key](ai-setup.md) or asks for yours.
   On a public site, sign in or choose **Create account** and answer the
   registration question. The site supplies the key.
4. Choose **Send** to make one request to the named provider. It may cost
   money. Close the dialog to read the response beside the diagrams.

Check the explanation against the diagram before you decide. You still
choose **Accept** or **Reject**. Explanations never change a repair score.
Editing the instance clears the old explanation.

## Preview a match without scrolling

Hover over an underlined phrase to [highlight its object or arrow in
blue](screenshots/hover-trees.png). Hover over an object, arrow or label
to see the [matching words](screenshots/hover-question.png). If the other
side is out of view, a [small preview](screenshots/touch-preview.png)
appears beside your pointer or finger.

On a touch screen, hold still for half a second, then slide between
matches. In this hint, start on **teaches** and slide down to `Class$1`.
Both mentions of the class light up. Lift to dismiss without selecting
anything or answering the question. Start moving before the highlight
appears to scroll or draw an edge instead.

| Hold **teaches** | Slide to `Class$1` |
| --- | --- |
| ![The word teaches and the arrow from Person$0 to Class$1 light up together](screenshots/slide-start.png) | ![The class and both mentions light up at the same scroll position](screenshots/slide-end.png) |

## Find an object or arrow

Click or tap an underlined name to open its frame and center both trees.
For example, selecting [**teaches**](screenshots/explanation-links.png)
in [#6](http://127.0.0.1:8791/#6) locates the arrow from `Person$1` to
`Class$2`. A [dashed outline](screenshots/explanation-teaches.png) marks
where the edit removed it. Choose **↑ Explanation** to return to the words.

AOD checks links against the example. If a phrase refers to several arrows,
choose the exact connection below the sentence. Unmatched text stays plain.
A link confirms that the item exists. The model can still misinterpret it.

## Find a mention from the diagram

Select an object or arrow to scroll to its [matching words](screenshots/explanation-mentions.png).
The active mention is purple and others are gold. Use **‹** and **›** to
step through them and **↓ Back to diagram** to return to the selection.
For arrows, the relation, direction and all middle values must match.

Each [follow-up](screenshots/explanation-question-mention.png), past answer
or remaining counterexample links only to its own diagram and explanation.
Moving between matches preserves your answers and makes no AI requests.

## What leaves the computer

The preview sends the case ID and current instance to your AOD server.
Only **Send** contacts the provider. AOD includes teaching instructions,
the exercise prompt, set and relation definitions, bounds and a response format.

| Request | Example data the provider receives |
| --- | --- |
| Pair | Submitted rule, original instance, the original submission and reference labels, and your edited instance. Your label for the edit stays in the browser. |
| Question or remaining counterexample | Just that example. AOD excludes the submitted rule, reference formula, labels, predictions, previous answers, candidate list and file paths. |

Instances include set members and relation rows. For temporal models they
also include the frame sequence, loop target and observation time. For
relations over 48 rows, the provider gets exact totals, counts per source
and 12 sample rows. This affected 100 of 61,598 bundled pairs. A connection
can exist even if it is missing from the sample.

AOD keeps typed keys in tab memory until **Forget keys** or reload. It
forwards each key through the local server to the selected HTTPS API in
request headers. Configured keys stay on the server side. Credentials stay
out of model input. Saved dialogues omit credentials and explanations.
OpenAI requests use `store: false`. Provider retention policies still
apply, and closing the dialog cannot recall a request already sent.

## Choosing a model

Try **GPT-6.2 Sol** for a concise walkthrough. It is the default when
OpenAI is configured and Sol is enabled. **Gemini Helium** gave longer
answers and responded faster in our small pilot. Both explained why 17
initial states can count as one with four-bit integers in
[#26435](http://127.0.0.1:8791/#26435) and distinguished a shared
destination from an undirected path in [#24167](http://127.0.0.1:8791/#24167).

| Model and API page | Median seconds | Median words | USD per million text tokens, input / output |
| --- | ---: | ---: | ---: |
| [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) | 2.64 | 66.5 | $2 / $10 |
| [Gemini Helium](https://aistudio.google.com/docs/models/gemini-helium) | 1.65 | 83 | $1.50 / $7.50 |
| [GPT-6.1 Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra) | 2.78 | 52 | $1 / $5 |
| [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) | 1.01 | 62.5 | $0.30 / $2.50 |
| [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | 2.57 | 64 | $0.10 / $0.50 |

Prices reflect the December 22, 2026 pilot notes. Check current rates
before sending. Terra gave the shortest answers but omitted why the count
wrapped. Flash-Lite mixed up original and edited counts and invented a
student name. Luna sometimes used internal field names.

### What the pilot measured

The [30 measurements](explanation-pilot.csv) cover one call per model on
the supplied pairs for #59861, #24167, #6, #26435 and #58227, plus the
first follow-up for #59861. All calls returned structured text. Each
used the same teaching instructions and a 1,400-token output limit, with
low reasoning effort for OpenAI and minimal thinking for Gemini. Times
include parsing, with up to four models running concurrently. Word counts
use whitespace across the three response paragraphs.

Several models missed the earlier visit to frame 2 in
[#58227](http://127.0.0.1:8791/#58227). AOD now sends the sequence through
the observation time and checks names more strictly. Separate checks with
[Sol](screenshots/explanation.png) and Helium then explained the earlier
visit. The table excludes those checks. The pilot was too small to establish
a general ranking or measure learning outcomes.

For provider-reported limitations, see the model cards for
[Sol](https://deploymentsafety.openai.com/gpt-6-2-astra-sol/),
[Helium](https://deepmind.google/models/model-cards/gemini-helium/),
[Terra](https://deploymentsafety.openai.com/gpt-6-1-terra/),
[Flash-Lite](https://deepmind.google/models/model-cards/gemini-3-5-flash-lite/)
and [Luna](https://deploymentsafety.openai.com/gpt-6-luna-october-28-2026-addendum).
