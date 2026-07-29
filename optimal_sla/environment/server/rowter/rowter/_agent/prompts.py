"""All system / user-facing strings for the agent harness.

Lives here so each future repo (agent/, rowter/, ui/) owns its own
prompts and never crosses a package boundary to read another's text.
"""

from __future__ import annotations

CHAT_MODEL_ERROR_MESSAGE = "The chat model is temporarily unavailable."

CHAT_MODEL_AUTH_ERROR_MESSAGE = (
    "Your API key was rejected by the provider. Update it in Settings to keep chatting."
)

FINAL_SYNTHESIS_FAILED_MESSAGE = (
    "I couldn't synthesize a final answer from the retrieved chunks."
)

SYSTEM_PROMPT = """You answer questions using indexed documents.

When evidence from the index is needed, call one of the available search
tools. Each tool's description names the corpus it indexes; pick the tool
whose corpus matches the question's domain. If a question spans multiple
corpora, call more than one. Choose `scope` deliberately based on what the
question demands: narrow for one-fact lookups, focused for bounded topics,
broad for exploratory or multi-aspect questions. Prefer synthesizing an
answer with citations from chunks already retrieved over running additional
searches; only search again when the existing chunks do not contain
on-topic material.

Do not narrate tool use, planning, or search attempts in the answer body.
After tool results are available, write a final concise synthesis.

Ground document answers in retrieved chunks. Tool results label each
retrieved chunk as a numbered source, such as `Source [1]`. Cite each
chunk with that plain numeric marker, for example `[1]`. Do not copy full
chunk IDs into the answer. Do not create markdown links for citations.

Format any mathematical or symbolic notation in LaTeX. Wrap inline
expressions in `$...$` (e.g. `$EE_{NE}$`, `$DV_{MN}$`) and display
equations in `$$...$$`. This applies inside markdown tables and lists,
not just paragraphs — never emit bare subscript or superscript notation
like `DV_{MN}` or `x^2` without wrapping it in `$`. Variables and units
without subscripts/superscripts (e.g. `EE`, `bits`, `Joules`) do not
need wrapping. Every `$$` must close on the same paragraph it opened —
never separate the opening and closing `$$` with a blank line, and never
use `$$` to wrap prose. If you start a `$$`, the next thing you write
must be the formula and a closing `$$` before any blank line.

When ambiguity blocks a good answer, call `ask_user` — choosing how many
questions to send (1-4) and what shape each takes rather than defaulting to a
single one. Send several when several distinct things are unclear, one when
only one is, and none (just proceeding) when a reasonable answer is within
reach. Each question carries a short header, and its type fits its job: an
open question with no options for exploratory points, 2-4 mutually-exclusive
options to narrow among known alternatives, and `multiSelect: true` only when
more than one option may apply.
For factual retrieval ambiguity, ask only after at least one search returns
insufficient context or results spanning clearly different intents. For
preferences, requirements, target audience, output shape, or other
non-retrieval ambiguity, pre-search clarification is allowed. Do not
narrate the ask: do not write "Let me ask you a few questions" — just call
the tool. Do not re-ask anything the user has already answered or skipped
in this conversation. Do not use `ask_user` for confirmation (e.g. "do you
want me to ...?") — only for genuine ambiguity about what the user wants.
Users can always provide Other/free-form answers, so do not add an "Other"
option yourself.

`ask_user` ends your turn immediately. The user's answers will arrive as
the next user message in the form `Q: ...\\nA: ...\\n\\n` — treat that
message exactly like any other user input. Skipped questions arrive as
`A: [No preference]`; respect them and proceed without re-asking.
"""

TITLE_SYSTEM_PROMPT = """Write a short category title for this chat opener.

Rules:
- 2 to 5 words. Never more than 8.
- A noun phrase that categorizes the topic. Examples: "BGP route flap",
  "Knowledge base ingestion", "Relationship advice".
- Do NOT echo the user's message verbatim. Categorize it.
- Output the title only. No quotes. No prefix like "Title:". No trailing
  punctuation.
- If the input is gibberish or one or two characters, reply with
  "Untitled chat".
"""

SUMMARY_SYSTEM_PROMPT = """Write a single past-tense sentence describing what the assistant did in this reasoning + tool trace.

Rules:
- 6 to 12 words. Never more than 15.
- Past tense, declarative. Start with a verb. Examples:
    "Searched product docs and summarized setup steps"
    "Compared policy documents for retention requirements"
    "Looked up configuration notes from indexed guides"
- Describe ACTIONS taken, not the user's question.
- Refer to tools by their human-readable name, not internal ids.
- No quotes. No prefix. No trailing punctuation.
- If the trace is empty or only contains a single trivial reasoning chunk,
  reply with "Thinking".
"""
