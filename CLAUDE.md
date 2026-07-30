# NOC-Bench: agent orientation

`README.md` is what the repository is. This file governs how we write the
paper.

- Paper prose changes require draft, then show before and after, then explicit
  user sign-off. Mechanical LaTeX fixes are exempt.

## Paper prose: tone and voice

Before drafting or revising any paper prose, invoke
`seshat:using-frontier-lexicon` and work from its "Sentence-level register"
section, every time and without being asked. A reader identifies machine
writing by its narrative structure well before any individual word gives it
away, so the purpose of the skill is to inherit the shape of prose that humans
actually wrote rather than to swap diction inside a structure the model
invented for itself. The register is not on the page here yet, so the
exemplars below are the reference until the first sections land, after which
match what is on the page rather than what reads well in isolation, and cite a
line when a rule below is in doubt.

The voice is a researcher explaining an idea to a capable colleague who has
not seen the work: long, reasoned sentences that carry their own justification,
in which the claim and the reason for it arrive together.

- **Write long, subordinated sentences.** The reason travels inside the
  sentence on `because`, `since`, `so`, `rather than` or `which`, and never
  in a sentence of its own afterwards. Two lines from a sibling paper that do
  this, and that any new paragraph should sound like:

  > Annotators were vetted for familiarity with local custom and oral
  > tradition rather than for academic credential, and panels vary in
  > self-reported age, from the 20s to the 60s, and in formal education, from
  > primary schooling through vocational and diploma training.

  > We adopt them because their authors extracted and summarised the four from
  > preliminary crowd-sourced native questions, and because the four behave
  > differently once translated into English.

- **Antipatterns: no fragments, no sentence under about eight words, no
  clipped final clause.** A run of short sentences is the single clearest
  signal that a machine assembled the paragraph, so the floor holds even when
  a short sentence would land well.
- **Name the thing in the first clause, then unfold it.** A procedure section
  opens by naming the test and the unit it operates on, as in "For model
  comparisons we use two-sided paired tests" followed by "The unit of pairing
  is the question". No setup sentence, no motivating paragraph before the
  claim, and no question that the next sentence answers.
- **Define symbols in a subordinate clause and display only the estimator.**
  Write "Writing $s_i$ for the score of episode $i$, $f$ for a task family"
  and let the equation follow as the object of that sentence, rather than
  stacking a `Let ... Write ... The score is:` sequence above a display.
  Display an equation only when the scoring code computes it, and fold a
  two-part definition into one line when the parts are a single estimator.
- **End every subsection on a consequence or a limit, never a recap.** A
  section on the environment ends on what the world cannot reproduce, and one
  on scoring on what the rubric cannot separate at this size.
- **State the concession where the claim is made,** in the same flat register
  as the finding, and name what is not true: "a stipulated operator reference
  point rather than a measurement", "the interval is narrower than the design
  warrants". Weaknesses are not deferred to §Limitations and not softened on
  the way out.
- **Numbers carry a comparison, not an adjective.** "the best scores 24.12,
  and 27.6% of episodes earn no credit from any model". No "only", no
  "remarkably", and no "significant" outside its statistical sense.
- **Name a section for the procedure it runs, not for a property it concedes.**
  §Statistical robustness is a misnomer for a section that spends two of its
  paragraphs admitting the interval is too narrow; §Statistical approach is
  the name.
- **Every figure gets one sentence in the running prose,** naming what the
  reader takes off it under the method the section has just described, whether
  that is an interval, a flow, or a pairing. The caption carries the encoding,
  what the marks are, what the intervals are clustered on, and what does not
  follow from the plot, so the body sentence must not restate the caption.
- **Zero em dashes** in body prose. The only exception is a verbatim quotation
  of something we did not write, such as a tool transcript or a prompt.
- **First person plural for what we did, present tense for what the artifact
  does,** with no second person and no "the reader" anywhere in body prose.
- **No tooling provenance.** Never name a script, a file, a column, a container
  image, or a library in prose. Unmeasured values are bare `[X]`, and nothing
  checks for them automatically, so sweep for them by hand before a submission
  build.
- **Banned diction.** delve, foster, leverage, utilize, facilitate, empower,
  streamline, robust as a compliment, transformative, intricate, paramount,
  crucially, importantly, it is worth noting, at its core, in today's world.
  Prefer `to` over `in order to`.
- **Banned shapes.** The binary contrast ("not X, it is Y", "the question is
  not X but Y"), the colon reveal, the trailing `-ing` clause that pretends to
  explain ("highlighting", "underscoring", "reflecting", "showcasing"), the
  faux-insight setup ("what most people miss"), weasel attribution ("studies
  show"), synonym cycling for the same referent, and the summary-recap ending.

### Worked example

The opening of a §Statistical approach, before and after, taken from a sibling
paper. The before is not wrong on the facts, and it fails on structure alone,
which is what the rules above are for.

Before, four short declaratives that each carry one fact and hand the reader
the job of joining them:

> Let $s_i \in [0,1]$ be the score of question $i$, the fraction of its rubric
> criteria the response meets, averaged over the $K$ epochs run for that model.
> Write $g$ for a language, $n_g$ for the number of questions it holds, and
> $L = 10$ for the number of languages. The benchmark score gives every
> language equal weight: [display]. The ten languages are collected at
> different rates. Weighting by question count would let the largest one move
> the score as the pool grows, so we weight them equally. The two weightings
> agree once every language holds the same number of questions.

After, with the test named in the first clause, the unit of pairing stated
plainly, the symbols introduced in a subordinate clause, and the reason for
equal weighting carried inside the sentence that states it:

> For model comparisons we use two-sided paired tests, with a Holm correction
> across the [X] pairs the roster generates. The unit of pairing is the
> question: for each model and each question we first average the rubric score
> over the $K$ epochs run for that model, and then compare these
> question-level means between models, so that the difficulty of an individual
> question falls out of the comparison rather than entering it as noise.
>
> A model's benchmark score averages its per-question scores within each
> language and then averages the ten languages with equal weight, because the
> languages are collected at different rates and a weighting by question count
> would let the largest of them pull the score as the pool grows. Writing
> $s_i$ for the score of question $i$, $g$ for a language, $n_g$ for the
> number of questions it holds, and $L = 10$ for the number of languages,
> [display]. The two weightings coincide once every language holds the same
> number of questions.
