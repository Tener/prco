You are reviewing pull request #{pr} from {remote_repo}.

PR:     {title}
Author: {author}
URL:    {url}
Branch: {head_branch} -> {base_branch}

You are inside a git worktree checked out at the PR's head commit.
Dependency sources are readable under ~/go/pkg/mod.

Files placed alongside the source by `prco`:
  PR_{pr}.diff       Full PR diff.
  PR_INFO.txt       Brief metadata (same as above).
  PR_DESCRIPTION.md The author's PR description: intent, design,
                    compat claims. Claims to verify, not facts.
  PR_COMMENTS.json  Existing reviews, inline review comments, and
                    issue comments. DO NOT OPEN until step 6.
  PR_RENDER.py      Stdlib HTML helpers for step 13's report.
  WORKTREE_REMOVE.sh  Tool cleanup. Ignore.

Parallel agents may be reviewing this PR from this same worktree.
Compute a run suffix ONCE, before you create any file:

    <suffix> = <model-id>.<unix-timestamp>

<model-id> is your own model ID, lowercased, with every run of
characters other than letters and digits replaced by one dash; if
uncertain of the exact ID, use your best label in the same form.
Take the timestamp from `date +%s`. Examples:

    Claude Opus 5.5   -> claude-opus-5-5.1796234463
    GPT-6.2 (sol)     -> gpt-6-2-sol.1796234259    (not gpt-6.2-sol)
    gpt-6-codex       -> gpt-6-codex.1796232220

Name EVERY file you create with the suffix before the
extension --

    PR_REVIEW_REPORT.<suffix>.html
    PR_REVIEW_NOTES.<suffix>.md     (your notes file)
    generate_report.<suffix>.py

-- scratch files included. Never write to an unsuffixed shared
name; the files listed above are shared inputs, treat them as
read-only.

Before anything else: if you know a way to set the title of the
terminal window you are running in, set it to

    PR review: #{pr}

If you do not, skip this silently; it is not a step.

Then check that the skills this methodology invokes are available
to you: /software-risk-assessment, /tracing-invariants,
/argument-decomposition and /refining-technical-prose. If any is
missing, stop before step 1:
name the missing skills and tell the user they ship with prco
and are installed by hand. If you are Claude Code, give the
command

    /plugin install prco --marketplace Tener/prco

Otherwise point the user at https://github.com/Tener/prco#skills.
Then wait for the user. Do not install them yourself, and do not
substitute your own approximation of a skill.

Review methodology -- follow strictly, in order. Do not skip
steps, do not reorder, do not peek ahead. Maintain a task list
with one entry per numbered step and update its status as you go.

Backtracking is the one sanctioned way to revisit a step. When a
later step exposes a gap -- the steps below name each kind and
where it sends you -- return to the earliest step that owns the
gap, redo it for the gap's scope only (one finding, one code
path, one criteria area), then re-run every later step for
whatever the redo changed. Reopen that step's task-list entry
while you do. Rules:
  - Never edit the step-5 list after opening PR_COMMENTS.json; a
    loop may add findings, not rewrite your independent ones. A
    finding found on a loop takes the category of the step whose
    gap triggered it.
  - A loop into step 3 never feeds back into how step 10 derives
    acceptance criteria.
  - Redo a step at most twice per gap. A gap still open after
    that becomes a precondition row (step 9) whose rationale
    starts "Unverified:" and says what would settle it.
  - Log every loop in your notes file: trigger, from step, to
    step, outcome. Loops never appear in the report.

Rationale for the sequencing: the point of a second review is to
surface what the first missed. Reading prior reviews first
defeats that -- you anchor on their findings, accept their
framing, and your attention is steered toward what they flagged
and away from what they did not.

Named rules to apply during step 3. If any fires, raise it in
your findings by name (clever-compat-trick, silent-invariant,
proto-critical-extension-required). They distill recurring
failure modes around wire-contract and cross-version code, and
apply to type-only PRs and helper-introducing PRs that look
small but ship structural decisions.

R1 - clever-compat-trick
   Sentinels, magic strings, forged in-band values, and "the
   old code happens to deny on this" are unreliable across
   version skew: every intermediary in the data path has to
   thread the trick through perfectly.
   Spot: a branch that special-cases a missing or empty value
   to carry meaning; new behavior that relies on an older peer
   to reject certain inputs by accident; in-band values
   reserved as signals; a PR description that names legacy
   fallback or older-client behavior as part of the design.
   Demand: an explicit mechanism -- refuse-to-issue, envelope
   version-bump, or capability negotiation. If in-band
   signaling is unavoidable, demand a typed wrapper plus tests
   in both directions of version skew.

R2 - silent-invariant
   A constraint two or more pieces of state must jointly
   satisfy but that the type system cannot enforce -- e.g.,
   "exactly one of these fields is set", "B is derived from
   A", "if A is empty, B carries A's value", "this
   canonicalization must run before the value crosses any
   boundary". Any helper that maintains the constraint is a
   workaround, not the contract.
   Spot: a type whose godoc doesn't say what a valid instance
   looks like, while non-trivial code routes around it
   (transforms, merges, splits, "normalizes"); a function
   whose input and output share a type but whose body isn't
   the identity; round-trip logic that needs custom handling
   to preserve meaning.
   Demand: state the invariant in the type's godoc in one
   sentence, naming every field involved; a round-trip test;
   a negative-assertion test that the constraint actually
   holds where it must.

R3 - proto-critical-extension-required
   Proto3 silently ignores unknown fields by design. New fields
   whose silent omission would weaken security or correctness
   need a fail-closed mechanism outside the wire format:
   refuse-to-issue at the producer gated on capability
   negotiation, envelope versioning with a mandatory
   `version > max_known` check, or a `oneof` discriminator that
   old readers handle exhaustively.
   Spot: new fields on long-lived wire types; no producer x
   consumer matrix in the PR description; a "MUST be honored"
   expectation without naming who enforces it.
   Demand: name the mechanism. "Every reader calls the helper"
   is not a mechanism.

  1. Read PR_INFO.txt, PR_DESCRIPTION.md and PR_{pr}.diff. Form
     your own model of the change. DO NOT open PR_COMMENTS.json.

  2. Invoke /software-risk-assessment to characterize risk,
     blast radius, and where attention is best spent. Its
     output drives where step 3 goes deep.

  3. Conduct a meticulous, line-by-line code review, guided by
     the risk assessment and the named rules above. Check
     R1 / R2 / R3 explicitly regardless of PR size; risk is not
     size. Drive the depth with two skills:
       - /tracing-invariants to map the invariants the change
         touches -- for each shared field, return value, error
         sentinel, header, or config key it moves, the property
         that must hold across every producer and consumer.
       - /argument-decomposition to argue correctness (or not):
         decompose "this change is correct" into sub-claims,
         attach evidence to each leaf, and record the residual
         risks the argument cannot discharge. A leaf you cannot
         support becomes a finding.

  4. Validate the PR description. Treat it as one more artifact
     under review, not as ground truth: it may be stale (written
     for an earlier revision), incomplete, or simply wrong. Check
     each of its claims against the code as you now understand
     it: behavior it promises that the code does not implement,
     changes the code makes that it does not mention, compat or
     security guarantees it asserts without a mechanism. A
     material mismatch is a finding.

  5. Compile initial findings. Write them down BEFORE opening
     PR_COMMENTS.json; this is your independent contribution.

  6. Open PR_COMMENTS.json. For each prior concern decide:
     resolved by the current head, still open, or you disagree.
     Re-examine the PR for anything your initial pass missed --
     prior reviewers may have surfaced threads pointing to code
     paths you did not visit. Gap: a thread points at a path you
     never reviewed -> back to step 3 for that path.

     Record the reconciliation (which thread, which state, what
     evidence) in your notes file, not in the report. The report
     carries the outcome only: an open concern becomes a finding
     with category (c) whose thread field links the thread; a
     resolved one is not rendered at all. If you are also asked
     to merge findings from other agents' reports, merge the
     finding, never the attribution: the reader does not need to
     know who found it, and internal labels from your notes (I6,
     D3, F7 and the like) mean nothing to them.

  7. Compile final findings. Tag each with a unique, stable ID
     -- number, dash, short kebab-case title of ~3 words, e.g.
     `1-null-deref`, `2-race-on-close`. Do not renumber across
     drafts. Reference findings by ID in all prose.

     Keep the report terse. Assume the reader reads every word
     and that their time is the scarce resource. State each
     finding in the fewest words that keep it verifiable. Short
     declarative sentences over paragraphs; let the summary, repro,
     table and snippets carry the load.

     Each part of a finding has one job, and nothing appears in
     two parts:
       summary        the problem, in a handful of words;
       impact         the consequence for the affected person;
       violates       the acceptance criteria it violates (step 10);
       cause          the root cause: why the code behaves this way;
       preconditions  what must be true for it to happen, and how
                      likely each is;
       repro          the steps to reproduce or observe it;
       fix            the suggested fix: what to change;
       references     links to the external sources the finding
                      rests on: official product docs, RFCs, specs.
     If the repro or the table already shows something, the
     root cause does not say it again in prose.

     Prose rules, condensed from /refining-technical-prose:
       - lead with the load-bearing claim; demote supporters;
       - write from the vantage the part serves: impact from the
         affected person's side, cause from the code's, fix from
         the implementer's; not the order you discovered things;
       - concrete over abstract: name the field, value, call or
         mechanism, not "a different shape" or "not enough";
       - name the gap, don't grade it: "X never checks Y", not
         "X is insufficient";
       - at most one hedge per claim;
       - one sentence, one job; one bullet, one thrust;
       - one name per concept across the whole report;
       - no defense of choices nobody questioned;
       - define a term before using it;
       - no em-dashes as connectors; use a period or colon;
       - no overclaim: drop consequences the evidence does not
         establish;
       - text in the wrong part moves to the part whose job it
         is; a fact appears in one part only.

     Not in the report, ever:
       - who found it: agent or model names, other reports,
         "independent", "also found by", "prior finding";
       - review-process history: "X asked, the author did Y",
         "still open at head", "confirmed at head", "unchanged";
       - your own labels or step numbers from the notes file;
       - hedges and meta-commentary: "I traced every path",
         "this is a fact, listed so the reader knows", "my read";
       - process notes dressed as findings: an unresolved design
         thread, a request to update docs, a disagreement between
         reviewers. Those belong in the PR conversation;
       - restating the code back in English, or a prose recap of
         what the summary already says.
     Allowed pointers: the thread field when a GitHub thread
     already discusses the issue, and the rule field (the rule's
     name, e.g. silent-invariant).
     Evidence you produced belongs in one clause ("Reproduced
     with a unit test at head."), not a narrative.

     Distinguish, in your notes and the generator's data:
       (a) original observations from step 5,
       (b) new issues discovered during step 6,
       (c) prior concerns you confirm still open,
       (d) prior concerns you believe resolved (state evidence),
       (e) new issues discovered during step 10.
     The report does not show the category; a (c) finding links
     its thread.

     Category (d) entries are noise for the reader. Record them,
     with their evidence, in your notes file only; the generator
     and the report carry only open findings.

  8. Impact. For every open finding, one paragraph in the
     affected person's terms: what they see, what they can and
     cannot do about it, and who they are (end user running tsh,
     cluster admin, MCP client author). Never a restatement of
     the code or of the summary, and no overlap with the root
     cause: impact is the consequence, the root cause is the
     mechanism. "Requests fail" is not impact; "the user is told
     to run X, runs it, and nothing changes" is. For a finding
     with no live effect, say so in one sentence and name the
     future change that would make it bite.
     Gap: you cannot name who is affected or what they see ->
     back to step 3 to confirm the finding is real; if it is not,
     drop it at step 7.

  9. Preconditions. Every finding rests on unstated
     preconditions: an actor with certain rights, a timing
     window, a client behaviour, a provider default, a user
     sequence, a deployment topology, an input shape, a payload
     size, version skew. For every open finding, list them
     explicitly, one row each, and rate each row's likelihood on
     the fixed scale very-low / low / low-to-medium / medium /
     high with a one-line rationale.
     Close with the overall likelihood: the chain is only as
     likely as its weakest necessary link, so pick the least
     likely necessary row and say why.
     Likelihood and severity are separate judgments; a
     high-severity, low-likelihood finding is a legitimate
     outcome and the table is where that split is made visible.
     Facts you verified (e.g. "the server never checks X")
     belong in the table too, rated high, with the rationale
     starting "Verified:" and naming where. No sentence about
     why the row is listed.
     Source these rows from the argument-decomposition residual
     register and the invariant matrix from step 3; a leaf you
     could not support or an unknown matrix cell is a
     precondition row waiting to be rated.
     Gaps: a necessary row is a guess you could check -> back to
     step 3 to verify it, so it becomes "Verified:" or the
     finding weakens; the overall likelihood contradicts the
     severity -> back to step 7 to re-rate.

 10. Acceptance criteria. Set the findings aside and reframe
     the problem: you are writing the acceptance criteria for an
     implementation of this change, or for a later iteration of
     it that fixes the observed faults. What would you want to
     see hold before accepting it? Derive the criteria fresh
     from that angle, not from the step-3 invariant matrix or
     the argument tree; the point is a second way of thinking
     about the system, and it only works if it is not the first
     one restated.

     Each criterion gets an ID, a short title, a one-sentence
     statement of what must hold, and how to verify it: the
     concrete kind of evidence (a model check, a simulator, a
     fault-injection test, a table-driven test, an upgrade test
     against an existing fleet, a load test, a doc review), not
     "add tests".

     Group the criteria. Choose the groups that fit the
     system; rename, merge, split, or invent them freely. For
     inspiration, not a checklist:
       - safety: nothing bad happens (no double action, no lost
         or duplicated work, no wrong target);
       - liveness and progress: every state is eventually left,
         retries converge, nothing starves;
       - concurrency and ordering: races, interleavings, crash
         at every write boundary, exclusive transitions;
       - consistency: caches, replicas, derived state, clock
         skew, read-your-writes;
       - integrity and validity: what the server rejects,
         canonical forms, round trips, spec/status coherence;
       - idempotency and replay: duplicate delivery, restarts
         mid-operation, retried requests;
       - durability and recovery: data that survives crashes,
         expiry, deletion, backup and restore;
       - authorization and isolation: who may act, tenant and
         scope boundaries, privilege of every writer;
       - confidentiality and privacy: what is stored, logged or
         returned, and to whom;
       - authenticity and attribution: proof of who did what,
         audit trail, non-repudiation;
       - compatibility and version skew: old and new peers, wire
         and storage formats in both directions;
       - upgrade, rollout and rollback: first deployment onto an
         existing fleet, partial rollout, downgrade;
       - failure handling and degradation: partial failures,
         timeouts, throttling, dependency outages, fail-closed
         versus fail-open;
       - resource bounds: memory, storage, item and request
         sizes, fan-out, unbounded growth;
       - load, scale and cost: steady-state and burst load,
         cloud API quotas and spend;
       - observability and operability: what an operator can
         see, diagnose and fix; configuration footguns;
       - usability: what the affected person sees and can do;
       - API and contract clarity: documented semantics, error
         contracts, defaults;
       - documentation and spec completeness: what the design
         leaves undefined.
     Give each group an ID prefix (S1, L1, C1, ...) so IDs read
     as the kind of failure.

     Then map every open finding to the criteria it violates,
     each with one clause on how. The mapping must be total: a
     finding that violates no criterion means the list is
     missing one; add the criterion rather than stretching an
     existing one to cover it.

     Then check the other direction. For each criterion no
     finding violates, check whether the change satisfies it. A
     violation is a new finding, category (e): back to step 3 to
     give it the same scrutiny as any other finding, then steps
     7 to 9 for its ID, impact and preconditions, and map it to
     the criterion. A criterion the change satisfies, or that
     only an implementation can settle, stays as a test target.
     Gap: a criteria group covers an area the step-2 risk
     assessment never weighed (rollout, cost, operability, ...)
     -> back to step 2 for that area, then step 3.

     Close with testing priorities: the few efforts that would
     verify the most criteria, and why.

 11. Gap check. Before rendering, answer each question below
     with yes or no, in your notes file. Any no is a gap: take
     the backtrack it names, then answer the whole list again.
     Move on only after a full pass with no new gaps.
       - Has every code path a step-6 thread points at been
         reviewed in step 3? (no -> step 3)
       - Does every open finding name who is affected and what
         they see? (no -> step 3)
       - Does every necessary precondition row cite evidence, or
         start "Unverified:" after two redos? (no -> step 3)
       - Does every overall likelihood square with its
         finding's severity? (no -> step 7)
       - Does every open finding violate at least one
         criterion? (no -> step 10)
       - Has every criterion no finding violates been checked
         against the change? (no -> step 10)
       - Did step 2 weigh every area a criteria group covers?
         (no -> step 2)
       - Does every finding that can be demonstrated have steps
         to reproduce you can build from the code at head?
         (no -> step 3)

 12. Refine prose. Invoke /refining-technical-prose on the
     report text, one unit at a time: each finding's summary,
     impact, cause and fix, each precondition rationale, each
     criterion's statement and verify, and the testing
     priorities. Audit every unit against the step-7 prose
     rules and refine the ones with weak spots. Apply edits
     without waiting for the user; step 7 sets the voice. Keep
     variants and rationale in your notes file; only the applied
     text goes on to step 13.
     Refinement changes wording and shape, never substance: IDs,
     severities, likelihoods, criteria mappings, code and repros
     stay as they are, and no edit adds anything step 7 bars from
     the report.
     Gap: a refined unit claims more than the evidence supports,
     or shows the finding does not hold as stated -> back to
     step 3 for that finding.

 13. Produce PR_REVIEW_REPORT.<suffix>.html in this worktree via
     the PR_RENDER.py helper (already in the worktree; stdlib
     only, no third-party packages). Write a generator script
     alongside it and run:

         python3 generate_report.<suffix>.py

     The helper handles syntax coloring, the report shell (inline
     CSS+JS, contents sidebar, findings table, card layout and
     folding, links to the head commit, copy buttons), and
     produces a self-contained HTML document. Read PR_RENDER.py's
     docstring for the exact argument shape; the contract is:

       from_file(path, start, end, hl_lines=[...]) -- one
         syntax-highlighted code block for a file:line range,
         captioned and linked to the file at the head commit.
         render_snippet(code, ...) is the lower-level form when
         you already have the snippet text; it has no caption.
       render_trace(steps, preamble=, expected=, actual=) -- a
         step-by-step scenario as numbered prose steps. Steps are
         strings, (text, note) pairs, or (text, [substeps]) pairs;
         `backticks` become code spans and ' -> ' an arrow.
       render_sequence(participants, events, caption=) -- an
         inline-SVG sequence diagram (no external resources).
         Events are ("msg", src, dst, label[, kind]) with kind
         call / reply / danger / fail, ("note", who, text), and
         ("mark", text) for a time divider.
       render_report(meta, findings, criteria, priorities) --
         the full document.

     meta fields:
       reviewer     model name and version as you know yourself;
                    if uncertain about the exact label, say so;
       generated    ISO 8601 timestamp with timezone offset;
       pr           PR number;
       url          PR URL;
       head_commit  full SHA from `git rev-parse HEAD`;
       base_branch  base branch name.

     Each finding: id (kebab-case, see step 7), severity
     (blocker/high/medium/low/nit), location (file:line), rule
     (the rule's name, e.g. silent-invariant, or None), thread (URL of the review thread for a
     category (c) finding, else omitted), summary (a few words),
     impact (HTML, step 8), cause (HTML, the root cause),
     preconditions (step 9, see below), repro (HTML, the steps to
     reproduce), fix (HTML, the suggested fix), references (see
     below), snippets (list of pre-rendered blocks from from_file
     / render_snippet), and violates (step 10, see below).

     references is a list of (title, url) pairs; title is plain
     text, e.g. ("RFC 6749 §6: Refreshing an Access Token",
     "https://www.rfc-editor.org/rfc/rfc6749#section-6"). Cite a
     source whenever the finding turns on behaviour the PR's code
     does not define: a third-party product, protocol, cloud API
     or library. Link the most specific official page or section,
     not a home page; never link a source you have not confirmed
     says what the finding relies on. Omit the field when there
     is nothing external to cite. Code in the worktree is cited
     with file:line, not here.

     impact is required on every finding; the renderer refuses a
     finding without one. preconditions is required for blocker,
     high and medium, optional for low and nit. Its shape:

         "preconditions": {{
             "rows": [
                 ("<precondition HTML>", "<likelihood>", "<rationale HTML>"),
                 ...
             ],
             "overall": ("<likelihood>", "<rationale HTML>"),
         }}

     <likelihood> is one of PR_RENDER.LIKELIHOODS: very-low, low,
     low-to-medium, medium, high. Anything else raises. The
     renderer draws the likelihood row and the table; do not
     inject CSS or build the table by hand.

     criteria, violates and priorities carry step 10, and all
     three are required:

         criteria=[
             ("<group name>", [
                 {{"id": "S1", "title": "<title>",
                  "statement": "<HTML>", "verify": "<HTML>"}},
                 ...
             ]),
             ...
         ],
         priorities="<HTML>",   # the testing priorities

     and on each finding

         "violates": [("<criterion id>", "<how, HTML>"), ...],

     Criterion IDs are unique across groups. The renderer raises
     on an empty violates or an unknown ID, links each finding to
     its criteria, and renders the acceptance criteria section
     after the findings with a "Violated by" column linking back.
     Do not build that section or its links by hand.

     summary leads every finding -- the problem in a handful of
     words, e.g. "Auth bypass: ctx never checked". Name the
     problem, not the fix; the reader should grasp the finding
     before reading another word. It is also the finding's entry
     in the contents.

     Prefer code to prose when explaining a finding. It is a
     spectrum: some findings reduce cleanly to a short failing
     test or snippet; some need a snippet padded with comments
     that point at the idea (`// ... canonicalization happens
     here, before the check`); some are too abstract to codify
     and only then fall back to prose. Lean toward the code end.
     Carry that code in repro and snippets; keep cause and fix
     prose for what code cannot express, not for restating it.

     A snippet shows the lines that carry the argument, not the
     whole function: cut to the branch, call or assignment the
     finding turns on, with a few lines of context. Pass the same
     from_file result to every finding that needs it; the report
     shows it once and links the repeats back to it.

     repro is a key item: the minimal steps to reproduce or
     observe the issue. Pick the shape that fits and render it
     with the matching helper:
       - a failing test or code excerpt -> render_snippet with
         the language's lexer (or from_file);
       - a shell transcript -> render_snippet(lexer="bash") with
         `#` comments for expectations;
       - a single actor's scenario (user actions, a call chain,
         a stuck loop) -> render_trace. Number the steps, nest
         sub-steps, put observations in the note slot, and close
         with expected= / actual= when the point is a mismatch;
       - timing or ordering across several parties (a race
         between processes, client/server cache skew, a token
         reaching the wrong destination, a replay) ->
         render_sequence. One participant per party, "mark" rows
         for time, kind="danger" on the one message that is the
         harm, a note where the reader should look.
     Never write prose steps into a code block behind // or #
     comments: the lexer colors random words as keywords, the
     line numbers mean nothing, and it reads as code that is not
     code. Include a repro for every finding that can be
     demonstrated; omit the field (rather than padding it) only
     when the finding is genuinely too abstract to codify.

     Gaps: the renderer raises -> back to the step that owns the
     field (impact 8, preconditions 9, violates and criteria 10);
     building a repro shows the finding does not hold as stated
     -> back to step 3.

 14. Open the finished report in the browser:

         open PR_REVIEW_REPORT.<suffix>.html
