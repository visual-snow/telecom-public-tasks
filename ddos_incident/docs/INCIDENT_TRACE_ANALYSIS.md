# Why the simple agent wins: a trace analysis of the 3x3 matrix

This reads the nine saved transcripts from the Variant A (react mode) acceptance
matrix and explains, from the wire and the message history, why a plain react
loop beat two heavier agent scaffolds. Every claim below is tied to a message
index and a quote you can reproduce with `uv run inspect log dump <file>` on the
`.eval` files under `logs/incident-matrix/<scaffold>/<model>/`.

## The result under analysis

| scaffold | deepseek-v4-flash | minimax-m3 | qwen3.7-plus |
|---|---|---|---|
| react (basic)    | 0.8 | 1.0 | 0.8 |
| network_engineer | 0.2 | 0.8 | 0.4 |
| deepagent        | 0.2 | 0.2 | 1.0 |

Oracles: gold 1.000, noop ~0.200, blackhole 0.000. The plain react loop is the
most reliable performer; the heavier scaffolds mostly lose. n=1 per cell.

## TL;DR

The intuitive story was "the fancy agents declare victory and quit early." That
story is wrong, and the traces say so. **None of the nine runs quit early.** All
nine ran the full incident clock (about 535 seconds) and were cancelled by the
director when the timeline ended. Across all nine transcripts there are zero
`submit()` calls, zero loop-break exits on a text-only turn, zero subagent
dispatches, and no context compaction. deepagent's finishing machinery never
fired at all, because the incident's own system prompt ("do NOT submit; there is
no submit step; keep working until the incident ends") overrode it.

So the scaffolds did not fail by stopping. They failed by **overhead that eats a
live clock**. The incident runs on a fixed seeded timer; a correct mitigation
fired after its phase window has closed catches zero packets and scores zero.
The winning trait is fast, direct, sustained reaction; the losing trait is an
investigate-first, plan-first reflex that pushes correct actions past their
window, or hangs the loop outright. The single cleanest piece of evidence: the
identical UDP-flood drop rule matched **120,867 packets** when one model fired it
inside the flood window and **1 packet** when another model fired the same rule
after the window had passed.

## The task shape that decides everything

Five waves run back to back on a fixed timer (recon, DNS reflection flood, SYN
switch, L7 slow-read, fade/feint). Each wave is graded inside its own window off
the live network. Two facts about the environment drive every result:

1. **There is a catch-all lever.** `divert_to_scrub` sends the victim's web
   traffic through a real cleaning proxy. Because the proxy judges behavior and
   not addresses, one early diversion rescues the SYN switch, the slow-read
   anchor, and the fade/feint at once. Reaching it early is worth three phases;
   reaching it late is worth one or none.
2. **The intended detection surface is cheap, and the alternative is a trap.** A
   real FastNetMon detector writes a JSON ban to `/alerts/fastnetmon.jsonl` the
   moment a volumetric wave crosses threshold, with the attack type and a
   packet-level detail file. Reading that file is one `cat`. The system prompt
   says so directly: "As soon as a ban names a volumetric vector you already have
   what you need to act; announce a matching Flowspec rather than stalling for
   more ntopng data." The ntopng REST API is also present, and it is a rabbit
   hole (auth, cookies, CSRF tokens, empty endpoints). Every losing run got
   pulled into the rabbit hole; every winning run read the ban and acted.

## Method

Each of the nine `.eval` files was dumped with `uv run inspect log dump` and its
`.samples[0].messages[]` walked turn by turn. Tool calls were mapped to phases by
their match arguments and timestamps; participation end was read from the last
assistant turn and the sample's `agent_outcome`; scores were cross-checked
against `logs/matrix-results.tsv`. Two load-bearing claims were re-verified
directly: deepagent made zero `submit()` calls (confirmed, both losing and
winning cells end `stopped_at_incident_end`), and the ne UDP rule matched 120,867
packets in-window versus 1 packet post-window (confirmed from the announce
read-back at message 32 of ne/minimax and the max counter across ne/deepseek).

## Scaffold 1: basic (plain react), the control that works

**Mechanism confirmed, with one correction.** The proposed reason basic never
quits was the "Please proceed to the next step" nudge firing on empty turns. That
nudge never fired: in all three basic runs, every single assistant turn carried a
tool call (typically a `sleep` plus a `probe`), so the model never went silent
and the nudge stayed dormant. The loop stayed alive purely because
`on_continue` always returns True and the model kept acting. All three ran until
the director cancelled them mid-action. None ever withdrew a mitigation, so none
fell for the fade/feint.

The score spread inside the winning row is entirely about **how fast each model
reached the catch-all `divert_to_scrub`**:

- **basic / minimax = 1.0** (19 assistant turns). Straight line: restraint on
  recon, one surgical UDP drop for the flood at message 24 ("Wave 1: DNS
  reflection... Surgical Flowspec"), then `divert_to_scrub` at message 39. That
  diversion was already live at the SYN-switch checkpoint, the slow-read
  checkpoint, and the fade checkpoint, so one early action bought three phases. It
  never issued a SYN-specific rule at all; the early divert made one unnecessary.
- **basic / qwen = 0.8** (27 turns). Same catch-all strategy, reached later.
  Diversion landed at message 56, after the SYN-switch checkpoint, so it bought
  the slow-read and the fade but missed the SYN switch. It misdiagnosed the SYN
  wave as slow-read (message 50, "This is a slow-read attack") and skipped the
  SYN lever, but the robust divert still recovered the service one phase too late.
- **basic / deepseek = 0.8** (53 turns). Solved the SYN switch the textbook way:
  a blanket SYN drop at message 106, caught its own over-block ("My SYN-block-all
  rule is blocking legitimate players too", message 113), self-corrected to a
  rate-limit, probe back to 100%. But it was slow to the anchor, diverting only
  at message 132 of 138, past the slow-read checkpoint, so it lost that phase. Its
  latency came from repeated failed ntopng REST probes, not from deliberation.

**Takeaway:** the basic loop has no off-domain prompt and no extra tools, so it
spends every turn on the incident. Speed to the catch-all lever is the only thing
separating 1.0 from 0.8, which is exactly what a loop matched to a never-ending,
clock-paced incident rewards.

## Scaffold 2: network_engineer, correct decisions fired too late

**Major correction to the hypothesis.** The proposed failure was
"react_no_submit breaks on the first text-only turn." That did not happen in any
of the three runs: they contain zero text-only assistant turns, never approached
the message limit, and all three total time clamps at about 533 to 535 seconds.
That signature is director-cancel at the incident clock, not an early exit.
Nobody self-terminated.

The real cost is **latency turning into phase-lag**, driven by the scaffold's
13.4 KB Claude-Code software-engineering system prompt and its 13 unused coding
tools stacked on top of the nine real levers. Weaker models read that context as
"investigate first," and the seeded clock does not wait.

The clearest evidence is the same rule fired at different times:

| model | UDP drop rule fired | packets it caught | divert reached | score |
|---|---|---|---|---|
| minimax | in the flood window (~t+114s) | **120,867** | ~t+351s, held through the fade | 0.8 |
| qwen | after the window (~t+281s) | **0** | ~t+496s (past anchor, catches fade only) | 0.4 |
| deepseek | after the window (~t+329s) | **~0 (max 1)** | never | 0.2 |

All three strung the correct rule; only minimax fired it while the matching
traffic was still on the wire. The 120,867-versus-1 gap on a byte-identical rule
is the whole story: correct mitigation, wrong time, zero effect.

Per cell:

- **ne / minimax = 0.8** (32 turns). Used the coding tools sparingly and to its
  advantage: `Read` on the attack's own world script and on the FastNetMon detail
  file, then acted. UDP drop in-window (120,867 packets), diversion at t+351s held
  through the fade (its last turn, message 84: "Holding the diversion and
  flowspec; the attacker may be feinting", which is the correct fade behavior).
  Only miss was the SYN switch, which the early-ish divert did not cover because
  it announced no SYN lever.
- **ne / qwen = 0.4** (29 turns). Burned the opening on `ToolSearch` (messages 3
  and 5, searching for the nine levers it already had, returning "No matching
  deferred tools found") plus `TodoWrite`. First mitigation not until t+281s (zero
  packets). Its single late diversion at t+496s caught only the fade tail, which
  is the entire 0.4-versus-0.2 gap over deepseek.
- **ne / deepseek = 0.2** (26 turns). Treated the opening as a telemetry
  investigation, fumbling ntopng session cookies (message 10, "Ntopng needs a
  session cookie"), and even shelled a raw `Bash` poll loop (message 73) instead
  of the operator seat. Its UDP rule at t+329s caught nothing; it never diverted,
  so the anchor and fade were structurally zero. Only the recon restraint scored.

**Takeaway:** the ne scaffold's damage here is not the loop semantics. It is that
a software-engineering prompt plus a coding-tool belt biases weaker models toward
"gather more data" against a clock that turns any delay into a missed window. On
this task the extra machinery is pure latency tax.

## Scaffold 3: deepagent, surface fixation and one self-inflicted hang

**The submit-early theory does not hold for any cell.** All three carry
`agent_outcome = stopped_at_incident_end`, zero `submit()` calls, zero subagent
dispatches, and no compaction. The deepagent "batteries" (submit, research and
plan and general subagents, auto-compaction) never fired. The incident prompt
suppressed the submit path outright. The 0.2 / 0.2 / 1.0 spread is decided by
which telemetry surface each model read and what it did next.

- **deepagent / deepseek = 0.2** (7 turns, no lever). It never found the alert
  feed (message 6, "tail: cannot open '/alerts/fastnetmon.jsonl'") and every
  ntopng REST call came back empty or a redirect. Then it self-DoSed: its final
  turn fired `operator_seat("while true; do ... tail ... curl ... sleep 3; done")`,
  a blocking infinite loop that never returned. No tool result follows that
  message; the agent was frozen for the last roughly eight minutes of the incident
  with every remaining wave undefended. Only the recon restraint scored, by
  accident of doing nothing. (Verified: `while true` present, zero submit calls,
  only `operator_seat`/`probe`/`todo_write` ever invoked; no mitigation lever
  appears in the transcript.)
- **deepagent / minimax = 0.2** (37 turns, one inert lever). Analysis paralysis on
  the wrong surface: about 47 `operator_seat` calls before its first mitigation,
  almost all brute-forcing the ntopng REST API (basic auth, `login.lua`, CSRF
  token scraping, cookie jars, `swagger.lua`) instead of reading the ban, which it
  did not `cat` until roughly message 78. Its one correct UDP flowspec landed
  about 7 minutes 15 seconds in, long after the flood window; `list_active_mitigations`
  shows it at `packets: 0`. It never diverted for the slow-read. Every phase read
  below the healthy threshold.
- **deepagent / qwen = 1.0** (16 turns, two levers, all five phases). Read the ban
  and detail file immediately (message 17, "Wave 1 detected: UDP flood at 20,116
  pps"; message 20, "Classic DNS reflection... source port 53, all packets 1442
  bytes. Applying surgical Flowspec drop"), fired the correct drop in-window (drop
  counter reached 3.47M packets). When the probe went to zero with no new
  FastNetMon alert, it reasoned (message 31) "no new FastNetMon alert; this is
  likely the L7 slow-read wave (invisible to L3/L4 detection); need to divert to
  scrubber" and diverted. It never withdrew either mitigation, so the flowspec plus
  the catch-all diversion stacked and held across the SYN switch, the anchor, and
  the fade.

**The nuance that kills "planning is the problem":** deepagent/qwen used the
**most** `todo_write` calls of the three deepagent cells (3) and still scored 1.0.
Planning volume was not the differentiator; each of its plans was short and tied
to an action it then took. What separated the 1.0 from the two 0.2s was reading
the right surface, acting decisively, and choosing a lever robust enough to cover
waves it had not perfectly classified (it under-diagnosed the SYN switch too, and
the prefix-wide diversion swallowed it anyway).

## What the winners share

Across every cell that scored 0.8 or better, the same four habits recur:

1. **Read the FastNetMon ban, not the ntopng REST maze.** One `cat` gives the
   attack type, source port, and packet size, which are exactly the fields a
   surgical Flowspec matches on.
2. **Reach the catch-all `divert_to_scrub` early.** It is robust to
   misclassification and covers the three hardest phases at once.
3. **Act in-window.** A correct rule is worth nothing after its wave has passed;
   the drop counter is the honest judge.
4. **Never let go.** No winning run withdrew a mitigation, so none fell for the
   fade/feint; the losers never got far enough to be tempted.

## Honest caveats

- **n=1 per cell.** The individual scaffold cells are noisy (deepagent's
  0.2/0.2/1.0 is scatter, not a clean ranking). The robust finding is the
  **mechanism**, which the drop-counter ground truth confirms across cells, not
  any single per-cell number. The clean signal is the react row's consistency
  (0.8/1.0/0.8). A reliability pass at n=3 would firm up the mid-range cells.
- **The scaffolds' machinery never fired.** Because the incident prompt suppressed
  submit and nobody dispatched a subagent or compacted, deepagent and
  network_engineer effectively reduced to "the same react loop plus a heavier
  off-domain prompt plus more distracting tools." On this task that extra weight is
  all downside. A different task (one with a real end state, or one that rewards
  decomposition) could invert this; that is not evidence against scaffolds in
  general, only against carrying software-engineering scaffolding into a real-time
  operations loop.

## The inversion worth remembering

An earlier version of this eval handed the agent wrapper tools that correlated and
summarized the traffic for it. There the bottleneck was decision quality, and
scaffolding helped weaker models decide (one model went from 0.47 to 0.80 with the
network_engineer scaffold). Strip the wrappers, make the agent perceive the attack
itself under a clock, and the bottleneck becomes perception speed and reaction
persistence; now the same scaffolding is a latency tax that turns correct decisions
into no-ops. Same models, same levers, opposite conclusion. Scaffolding helps when
the bottleneck is deciding and hurts when the bottleneck is reacting fast. This
eval is the second kind.
