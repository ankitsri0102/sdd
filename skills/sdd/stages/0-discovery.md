# Stage 0: Discovery (new products and large work)

**Announce:** "Stage 0: discovery for `<product>`."

**Goal:** an approved `docs/sdd/discovery.md` that says what problem is worth solving, for whom,
how success is measured, what the solution must satisfy, and what could sink it, so the
roadmap, the ADRs and every spec rest on it instead of on the first idea in the chat.

```
NO ROADMAP, NO ADR AND NO SPEC UNTIL THE USER APPROVES THE DISCOVERY
```

**When to run it.** A new product or system from a problem statement, or work in an existing
codebase big enough for a roadmap that adds a new product area. Skip it for a single feature or
fix; Stage 1's grounding covers those. If you are unsure, ask the user one question: "This looks
like a new product; shall I start with a discovery (problem, users, value, NFRs, risks) before
the roadmap?" Once `discovery.md` exists, `assess` holds new features until the user approves it.

## Checklist (one todo per item)

1. Gather what exists
2. Frame the problem and challenge it
3. Interview the user in themed batches
4. Diverge, then converge on a direction
5. Technical analysis
6. Spike the risky unknowns
7. Write `discovery.md`
8. Self-review
9. Independent review (a fresh subagent)
10. Present for approval (**GATE**)
11. Hand off

## 1. Gather what exists

Read whatever the user gave you: the problem statement, briefs, decks, tickets, process docs,
existing systems' READMEs, and the repository if there is one. **Never ask what a document already
answers.** Note each fact with its source.

## 2. Frame the problem and challenge it

- Restate the problem in one paragraph: who, what hurts, how they cope today, what it costs.
- Ask where the evidence comes from. A solution stated as the problem ("we need a mobile app") gets
  one question back: "What should be true for users once it exists?"
- Name the cheapest thing that might solve it (a process change, a spreadsheet, an existing
  product). If it would, say so; the user may still want to build, and that is their call.

## 3. Interview the user in themed batches

Stage 1 asks one question at a time; discovery covers too much ground for that. Ask in batches of
**at most 5 questions on one theme**, each with your proposed default and the reason, so the user
can answer "defaults are fine" or correct only what's wrong. Themes, in order:

1. **Users and stakeholders:** who uses it, who decides, who operates it, who pays.
2. **Value and success:** the outcome for the business, 1–3 metrics with a baseline and target, a
   guardrail metric, and the date that matters.
3. **Scope:** must-haves for the first release, what can wait, what is out.
4. **Constraints:** load, latency, availability, data volume and residency, compliance, identity,
   approved vendors and hosting, team skills, budget, deadlines.
5. **Context:** systems it must talk to, the data it owns or borrows, who owns those.

Skip a theme the documents already answer, and say so. Play the answers back in about 200 words
per theme before moving on. Anything still unknown becomes `[NEEDS CLARIFICATION: …]` or an
(assumed) default the user sees at approval.

## 4. Diverge, then converge

Put **2–3 genuinely different directions** in one message. They differ in who they serve first,
what they do, or build vs buy, not only in technology. For each: one line, who it serves, what it
leaves out, rough effort, main risk. Recommend one with its reason, and get a pick.

Then write the chosen direction's **user journeys**: the end-to-end paths users take, each a
numbered list of steps (`J1: buyer orders: browse → cart → pay → receipt`). Mark the one the
MVP must make work end to end `(core)`. Give each success metric an id (`M1`). Journeys and
metrics are what roadmap features will cite, so every feature traces back to a user path or a
business outcome. Turn the direction into scope: MVP capabilities, later ones, and ideas set
aside with the reason (they become the roadmap's "Not planned").

Include **do nothing** and **buy** in the alternatives table whenever a product could plausibly
cover the need. A recommendation to build has to beat them on the drivers.

## 5. Technical analysis

From the answers, write down what the architecture must satisfy, before choosing anything:

- **NFRs with numbers**, each with an id (`NFR-01`) that ADRs and specs will cite.
- **Security, privacy and compliance:** the sensitive data and where it flows, the regulations
  that apply and what they demand, and the top threats with a mitigation each.
- **Data and system context:** the core entities with rough volumes, every external system
  with its direction, protocol, owner and limits, and how users sign in.
- **Organisation:** what the team knows and what ops can run, because the stack ADRs weigh it.
- **Risks and assumptions**, each with a way to test or mitigate it.
- **Rough cost and effort** for the MVP (build and monthly run cost), with your confidence.

Don't pick the stack here; that is the ADRs' job, right after the roadmap. Discovery gives them
their drivers.

## 6. Spike the risky unknowns

A spike answers one question that would change the plan ("can the partner API return 1,000
records in under 2 s?", "does the OCR library read our scans?"). Only for those.

- Ask the user before the first spike, listing each question and its time box (default 1 hour).
- Write throwaway code **outside the repository**, in a scratch directory. It is never merged
  and never becomes production code; the real build goes through Stages 1–4 with tests first.
- Record each result in `## Feasibility spikes` with the evidence (command output, a number).
  An unspiked risk stays in the table marked (assumed).

## 7. Write `discovery.md`

Copy `templates/discovery.md` to `docs/sdd/discovery.md` and fill it in. Rules:

- Facts carry a source; guesses say (assumed). Never invent numbers; ask, or mark them.
- Metrics and NFRs are numbers with units, not adjectives.
- Proportionate: an internal tool for 20 people gets a two-page discovery, not a business plan.
  Delete sections that do not apply, with one line saying why.
- Leave `Status: draft`.

## 8. Self-review (fix inline)

- [ ] The problem has evidence, and the cheapest alternative was considered.
- [ ] Every success metric has an id (`M1`), a baseline, a target and a source.
- [ ] The journeys are numbered (`J1`), each step concrete, and exactly one is marked `(core)`.
- [ ] Every MVP capability traces to the problem or a metric; nothing in scope is unexplained.
- [ ] Every NFR is a number; security and compliance name the data and the rules.
- [ ] Every high risk has a mitigation or a spike; spike results have evidence.
- [ ] No placeholders left; unknowns are `[NEEDS CLARIFICATION]` or (assumed).

## 9. Independent review

Dispatch a fresh subagent with `prompts/discovery-reviewer.md`, giving it the path only. Sort what
comes back as in Stage 1 step 7: answered, minor (fold in, mark (assumed)), or the user's call
(ask, most important first).

## 10. Present for approval (GATE)

Show the user, in one message of about 300 words: the problem and evidence, the chosen
direction and why, the MVP scope, the metrics, the NFRs that will drive the stack, the top
risks, the rough cost, and the open questions. Ask them to approve it, or tell you what to change.

Only the user approves. After their explicit approval, set `Status: approved` and copy
`Discovery-Hash` from `assess-sdd-state.py --stamp` into `Approved-Hash:`. Any later edit
breaks the match, and `assess` holds new features again (`discovery_approval_stale`).

## 11. Hand off

No `handoff.md` is needed: `discovery.md` is the handoff. Commit `docs(sdd): discovery`. Then, in order (`stages/1-spec-generation.md`):

1. **Roadmap:** features derived from the journeys as vertical slices, each marked with what it
   serves (`serves: J1, M1`), scored, walking skeleton first ("Roadmap" in Stage 1).
2. **ADRs:** one per hard-to-reverse choice, each citing its drivers from discovery (`NFR-02`,
   a constraint, a risk).
3. **Cross-cutting concerns:** `docs/sdd/cross-cutting.md`, the standard per concern that every
   feature follows.
4. **First spec** (the walking skeleton): its Problem and Goals cite the discovery; the NFRs it
   must meet become `AC-N` criteria.

If the direction changes later (a spike fails, the user pivots), update `discovery.md` and get
it re-approved before the roadmap changes.
