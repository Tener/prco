---
name: refining-technical-prose
description: Use when iteratively refining technical prose (RFDs, design docs, PR descriptions, READMEs, or other structured documentation) and the goal is targeted reviewable edits, not wholesale rewrites. Triggers include "tighten this paragraph", "this reads as jargon-heavy", "polish the Non-Goals section", "what's weak in this section", or reviewing an existing draft.
---

# Refining Technical Prose

## Overview

Refining technical prose is a search problem, not a rewrite problem. For each unit (paragraph, bullet, section): find weak spots → generate alternatives → combine → apply. The user steers with directional feedback; the assistant explores the variant space.

Small reviewable diffs over wholesale rewrites. Surface alternatives that span genuinely different shapes — not paraphrases — before applying, so the user can intercept ("actually, B is closer"). Each round is one edit plus a brief rationale. Depth is the assistant's job: see "Going deep" below.

## The Loop

1. **Audit.** Find weak spots in the unit using the heuristics below.
2. **Generate alternatives — at least 4, each on a *different axis*, including at least one *structural* axis.** Axes split into two tiers:

   - *Structural* (change what the explanation *does* — high leverage; **at least one variant must come from here**): flip framing, rotate POV, shift abstraction level.
   - *Surface* (change how the same explanation is delivered — useful, never sufficient alone): reorder, compress to one sentence, expand to several short sentences, change the load-bearing word (verb, noun, modifier, or conjunction), change what leads.

   Label each variant with its axis. Same-axis variants count as one — go again on a fresh axis. Variants that differ only in word choice are paraphrases, not variants. **If you can't produce a structural variant, the audit was incomplete** — re-read the unit and ask what it's actually *doing* before continuing.
3. **Evaluate and combine — name the parts, then splice.** For each variant, name in one phrase what it does *well* ("A leads with the load-bearing claim"; "C makes the inadequacy concrete"; "D's verb commits to the right thing"). Then assemble: take one variant's structure, splice in another's concrete phrase, drop a third's lead-in into the gap. Write the hybrid out as a literal sentence — do not declare a winner without producing combined text. If no hybrid is clearly stronger than the original, generate two more variants on axes you haven't used yet; don't settle.
4. **Apply.** Make the edit. Note rationale briefly so the user can push back on the reasoning, not just the result.

Patch holes as you find them: terminology mismatches, factual contradictions, anti-patterns. Don't defer.

Parallelize to force diversity. Dispatch one subagent per axis (one reorders only, one compresses only, one flips framing only). Each subagent constrained to its axis cannot converge on the others' shape. Use this whenever one-shot variants cluster, when the unit is structurally important (Why, Overview, Non-Goals), or when you catch yourself producing near-duplicates. See `superpowers:dispatching-parallel-agents`. Skip for single-sentence fixes.

## Going deep: avoiding shallow exploration

The dominant failure mode is generating 3–5 near-duplicate variants and declaring the search done. Pattern-match on these symptoms — if any fire, you are not done with step 2:

| Symptom | What it means | Fix |
|---|---|---|
| All variants are roughly the same length | You only varied word choice, not shape. | Add a 1-sentence compression and a 3-sentence expansion. |
| All variants start with the same word, subject, or load-bearing verb | You varied the tail, not the lead. | Force a variant that opens with the conclusion; another that opens with the contrast. |
| You labeled three variants "reorder" or three "compress" | Reorder is one axis. Use a fresh one. | Pick an axis you haven't touched; if you've touched them all, flip framing. |
| All variants came from *surface* axes (reorder, compress, change verb, change lead) — zero structural | You skipped the high-leverage moves. Flip framing and POV rotation are where units usually break open; surface-only edits leave the angle of the explanation intact. | Stop. Generate at least one structural variant before continuing. If nothing comes to mind, the audit missed something — what *distinction* is the unit drawing, and what is the opposite of that distinction? |
| All variants are from the same POV (same stakeholder, same question-answered, same reader stance) | You varied phrasing, not vantage. The angle of the explanation may itself be wrong. | Generate one variant from a deliberately different POV — operator instead of developer, lifecycle instead of state-at-rest, why-it-exists instead of what-it-does. If the new POV reads markedly better, consider whether the paragraph belongs in a different section. |
| The variant set sits within a small radius of the original | You explored *near* the starting point. | Generate one variant deliberately far from the original — different structure, different lead, different abstraction level — then combine inward. |
| The combination step picked one variant whole | You ranked, you didn't combine. | Return to step 3. Name each variant's strongest *part*; splice the parts. |
| The combined version reads almost identically to one of the variants | The splice was cosmetic. | Identify what each *other* variant contributes; if nothing, those variants were dead weight — regenerate them on fresh axes. |
| You moved on without naming what made the winner win | You're applying taste, not building it. | State the rule the winner embodies ("lead with the load-bearing claim") so it transfers to the next unit. |

## Heuristics: finding weak spots

- **Standalone readability.** Can a skimmer who reads only this unit follow it? Forward references to terms, states, or sections not yet introduced are red flags.
- **Section-purpose alignment.** Each section has a job. Examples: *Why* = elevator pitch; *Non-Goals* = preempt confusion and scope-creep pulls, not enumerate every absence; *Future Work* = forward-looking items. If a unit doesn't do its section's job, it's padding.
- **Wrong-section content.** Ask: does this paragraph advance this section's job, or would it land better elsewhere? Common symptoms: forward-looking tails ("X is future work") in Non-Goals belong in Future Work; rationale buried in Scope belongs in Why; design details in Overview belong further down. When a fact appears in two sections, pick one home and cut from the other.
- **Hedge audit.** Count hedges per claim. "By convention, all spec fields are *treated as* immutable" is two hedges. Pick one.
- **Factual cross-check.** Claims in one section sometimes contradict another (e.g., an RBAC table that grants `update` contradicting prose saying editors can't update).
- **Terminology consistency.** Is the same concept named the same way across sections? "Record" in one place and "state" in another for the same thing is friction; one word stretched across two distinct concepts is worse. Pick one name per concept and use it everywhere.
- **Defensive padding.** If nobody's asking "why X?", don't defend X. Unrequested justification adds noise.
- **Vague framings.** "Same audience, different shape", "load-bearing case", "passive record vs. operator nudge" without saying what each *is* tells the reader nothing.
- **Reasoning left implicit.** "Audit events are not enough" grades the inadequacy; "audit events do not fill *this* gap" names *what kind*. When a claim states a verdict without naming the mechanism, the reasoning is implicit and the reader has to fill in the blank.
- **POV mismatch.** Whose vantage point is this written from, and does it fit the reader's task here? Common mismatches: the prose reads as the *author's design journey* rather than the reader's reading journey; mechanism leads when the reader needs motivation (or vice versa); a stakeholder is implicit (operator? developer? auditor? end-user?) that doesn't match the section's audience; the reader has to already know the answer to parse the question. When prose "reads fine in isolation" but feels off, POV is the usual culprit. Fix by rotating POV (see variant heuristics) — and if the right POV puts the paragraph in a different section, move it.

## Heuristics: generating variants

The surface axes (reorder, compress/expand, change load-bearing word, change what leads) are self-explanatory; step 2 of the Loop names them. The structural axes need catalogs:

- **Shift abstraction level.** Replace abstract framings with concrete ones:
  - "Different shape" → "one record per VM vs. one record per (integration, issue type)"
  - "Lossy and expensive" → "append-only, not indexed for per-resource lookup"
- **Flip the framing.** Re-cast the same fact along a different distinction. Fuzzy paragraphs are usually fuzzy because the author hasn't committed to one side of one of these pairs:
  - *State ↔ event* (snapshot vs. log)
  - *Cardinality ↔ role* (how many vs. what they're for)
  - *Capability ↔ mechanism* (what's possible vs. how it's done)
  - *Pull ↔ push* (who initiates)
  - *Sync ↔ async* (when the work happens)
  - *Declarative ↔ imperative* (what vs. how-to)
  - *Constraint ↔ goal* (what must hold vs. what we're aiming for)
  - *Failure mode ↔ success mode* (what goes wrong vs. what works)
  - *Interface ↔ implementation* (contract vs. behavior)
  - *Precomputed ↔ derived* (stored vs. computed-on-demand)
  - *Producer ↔ consumer* (who makes vs. who reads)
  - *Whole ↔ part* (aggregate vs. member)

  Switching the axis often reveals a sharper distinction the original was talking around. Flip framing is the most under-used structural axis; scan this list before reaching for reorder or compress.
- **Rotate POV.** Re-tell the same fact from a different vantage — who is looking, not what they're looking at. Common rotations:
  - *Stakeholder:* operator ↔ developer ↔ auditor ↔ end-user. Each cares about a different consequence of the same fact.
  - *Time:* state-at-rest ↔ workflow-over-time ↔ lifecycle ↔ event-stream.
  - *Question answered:* what-it-is ↔ why-it-exists ↔ when-to-use ↔ how-it-works. A paragraph trying to answer two of these usually answers neither well.
  - *Reader stance:* skeptic needing the pitch ↔ already-convinced reader filling in details ↔ newcomer needing orientation.
  - *Causal direction:* cause → effect ↔ effect → cause. Reversing often reveals which the reader needs first.

  Example swap: *"The cluster reconciles state every 30s"* (mechanism POV) → *"Operators see desired state converge within 30s"* (operator-outcome POV). Same fact, different reader utility. If the rotated version fits the section's job better, the original was angled wrong — and may even belong in a different section.

## Heuristics: choosing and combining

- **Strongest argument leads.** Lead with the structural / load-bearing point; demote incidental supporters.
- **Concrete beats abstract.** "Run side by side on the same VM" beats "coexist with separate identities".
- **One sentence, one job.** Several short sentences beat one with embedded clauses.
- **Cut filler.** "Building on this primitive", "as future work" tails, restatements of the section title.

## Worked example: depth in one paragraph

Original sentence: *"Audit events are not enough."*

**Shallow set** (what laziness produces — all paraphrases of the same shape):

- "Audit events do not suffice."
- "Audit events alone are not enough."
- "Relying on audit events is insufficient."

All three sit on a single axis (synonym swap) and lead with the same subject. No splice across them produces anything different from the original.

**Deep set** (each on a different axis, labeled):

1. *Reorder (lead with the gap):* "The gap is reads, not writes — audit events log writes."
2. *Concrete (replace abstract verdict with mechanism):* "Audit events are append-only and not indexed for per-resource lookup."
3. *Flip framing (capability → mechanism):* "The cluster cannot read its own audit log back efficiently."
4. *Name the inadequacy specifically:* "Audit events do not fill *this* gap" — names a gap, doesn't grade events.
5. *Lead with the contradiction:* "Audit events record what happened; a status field needs the *current* state."

**Combination** — name each variant's strongest part, then splice:

- #2 contributes the concrete mechanism ("append-only, not indexed for per-resource lookup").
- #3 contributes the *why-it-matters* framing ("the cluster cannot read it back").
- #5 contributes the lead (events vs. state contrast) — but it's heavier than the section needs.

Splice #2 + #3, drop #5's lead as overkill: *"The audit log is append-only and not indexed for per-resource lookup, so the cluster cannot efficiently read it back."* Three variants were scaffolding; the answer is built from parts, not picked from the list.

## Anti-Patterns

| Pattern | Fix |
|---|---|
| Hand-wavy contrasts ("same audience, different shape") | Spell out the actual difference. |
| Doubled hedges ("by convention, *treated as* immutable") | Pick one. |
| Em-dashes as cheap connectors | Replace with periods, colons, or proper sentence structure. |
| Forward-referenced jargon (state names used before defined) | Introduce the term first, or pick a more obvious phrase. |
| Meta-commentary instead of content ("This section explains...", "Now we'll discuss...", echoing the section title) | Cut the framing; start with the actual point. |
| Future-work tails in Non-Goals ("we don't do X; X is future work") | Move the second clause to Future Work. |
| Bullets mixing 3 concerns (explain + justify + alternatives) | Split. One bullet, one thrust. |
| Overclaim on incidental benefits | Drop the parts the doc doesn't actually deliver. |

## Pattern: bold lead-ins as pseudo-headers

A paragraph starting with `**Topic name.**` acts as an unofficial header: it tells the reader "now we're discussing X" but never appears in the TOC, anchor index, or section listing. Two or three of these inside a section create a parallel hierarchy the structure doesn't acknowledge.

To distinguish a lead-in from inline emphasis, ask whether the bolded text can move into the surrounding sentence flow without losing meaning. If yes, it's inline emphasis and fine. If removing the bold leaves the paragraph feeling orphaned, the bold was doing structural work; it's a lead-in.

Triage by count per section:

| Bolds | Default action |
|---|---|
| 1 | Drop. Integrate as a topic sentence. |
| 2 | Drop unless load-bearing. |
| 3+ | Promote to real subsection headers (`###`). The section is fragmenting anyway; make it navigable. |

This rule does not apply to bullet items prefixed with bold labels (definition-list style: `* **Term.** gloss...`); the bold there is a label, not a pseudo-header.

Two adjacent symptoms are also worth flagging. Bolds after a bullet list often mark adjacent topics that aren't really about the same thing as the bullets; split the section. Bolds at the end of an otherwise unbroken section often signal that the author ran out of words and started adding asides; each aside may belong elsewhere.

## When to escalate

If a unit's rewrite ripples into adjacent sections (terminology drift between "record" and "state"; the solution paragraph no longer flows from the problem paragraph), pause and consider section-level restructuring. Sometimes the right answer is reordering paragraphs, not rewording one.

## Division of substrate with word-alchemy

Both skills refine prose; they are not interchangeable, and the practical division is sharper than their shared overview suggests.

- **Refining-technical-prose is the variant-generator.** Its structural axes (flip framing, rotate POV, shift abstraction level) and weak-spot audit produce variants on shapes a per-unit distillation loop tends to converge near. Strongest on longer paragraphs and on section-spanning issues (POV mismatch, wrong-section content, bold-lead-in triage) where the right move is changing the angle, not just the words.
- **Word-alchemy is the assay lens.** Its potency-per-word criterion and impurities table catch discrete dross — em-dash connectors used as cheap joins, "happy ending" register breaks, doubled hedges, filler connectors — faster than this skill's audit step does. Strongest on short units (single sentences, bullets) where compression is the dominant lever, and during the splice phase, where competing variants need a settled criterion to decide between them.

**Mixing the lenses.** Generate variants with this skill's structural axes; assay and splice with `word-alchemy`'s impurity table and potency-per-word criterion. The combination raises the floor — fewer obvious misses — at the cost of a narrower variant spread, because both lenses prune toward shapes they agree on. When peak quality matters more than reliability, generate with this skill's axes alone; reach for `word-alchemy` when the variants need a tiebreaker or the unit is short enough that compression is the whole game.

## Division of labor

- **User owns** doc voice, directional feedback ("this is jargon-heavy", "non-goals should preempt confusion, not enumerate absences"), and big-picture decisions.
- **Assistant owns** searching the variant space *deeply* (across axes, not just word choice), applying heuristics, combining parts across variants, and surfacing the result with rationale. Shallow exploration is not the user's job to detect — it is the assistant's job to prevent.
