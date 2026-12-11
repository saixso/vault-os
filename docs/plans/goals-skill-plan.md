# Plan: `goals` skill — living goal and project profiles for vault-os

**Status:** Draft plan (ready to build later)
**Target repo:** `saixso/vault-os`
**Proposed skill / command:** `skills/goals/SKILL.md`, `commands/goal.md` (`/goal`)
**Proposed script:** `scripts/goals.py` (stdlib only)

---

## Why this skill exists

`vault-os` already covers three distinct jobs well:

- **Knowledge filing (`wiki-ingest`, `save`):** turns sources and chats into `wiki/sources/`, `wiki/entities/`, and `wiki/concepts/`, cross-referenced and indexed.
- **Daily link discovery (`scripts/idea-links.py`):** matches ideas from meetings against existing notes, problems (`solves`), and aliases.
- **Commitments and strategy view (`bets`, `vault-map`):** tracks committed bets (`bets/Bet Radar.md`), maps `problem` notes ("fog"), and draws roads from idea to bet to shipped outcome.

What is missing is the **middle layer for multi-quarter goals and projects**—work that grows for 6 to 12 months, accumulates messy signals from dozens of conversations, unlocks new problem areas over time, and eventually spawns multiple ideas and child bets.

Today, if you feed a new call transcript or realization into `wiki-ingest`, it behaves like a librarian: it files a source summary and creates entity/concept pages, then stops. It does not:

1. Maintain a single living **Goal Profile** (purpose, boundaries, domain spine, unlocked areas, shared root causes, business case, and linked bets).
2. Route incoming signals into that goal's **Problem Index** using **Merge Before Add**—spotting when a new conversation is evidence #4 for an existing problem rather than creating duplicate notes.
3. Show you what just connected across existing `wiki/`, `ideas/`, `problems/`, and `bets/`, what still needs data sizing, and when an unlocked area is ready to graduate into a child bet.

The `goals` skill is a thin orchestrator that connects `wiki-ingest`, `idea-links.py`, `bets`, and `vault-map` around a living Goal Profile you can keep extending over a year.

---

## Design principles

1. **Deterministic script, agent judgment, human decisions.**
   Matches the split in `bets.py`, `idea-links.py`, `planner.py`, and `vault-map/build.py`:
   - `scripts/goals.py` (stdlib only, reusing `scripts/_frontmatter.py` and matching primitives from `scripts/idea-links.py`) handles read-only discovery, link matching, Problem Index parsing, and status rollups.
   - The agent handles problem-first inversion (stripping proposed solutions back to problems), Merge-Before-Add matching, crux clustering, and drafting briefs.
   - The user owns purpose and boundaries, `pursue` / `park` / `kill` verdicts, and all `bets` fields (`status`, `odds`, `wrong_if`, `stake`, `decision`, `rating`).
2. **Delegate, never duplicate.**
   - Raw sources still go through `wiki-ingest` / `save` (with `wiki-lock.sh` concurrency).
   - Commitments still live in `bets/` via `scripts/bets.py`. The Goal Profile reads live bet status from `bets/` instead of storing a second copy.
3. **Merge Before Add.**
   - Every new signal checks existing Problem Cards first. Merging multiple stakeholders' quotes onto one card is how you separate a company-wide root cause (a crux) from a single anecdote.
4. **Evidence-graded and solution-free.**
   - Problem Cards state observable pain without solution nouns and grade evidence honestly (`none`, `anecdotal`, `real`). Upgrading `anecdotal` to `real` requires a rate over a named total plus concrete examples.
5. **Domain-agnostic core with pluggable lenses.**
   - Works out of the box for any long-running work or personal goal.
   - Supports an optional per-goal **lens** (for example, a customer-centric product/business-case lens with journey stages, handoff gates, and economic levers) configured in the goal's own vault note, so `vault-os` stays clean and generic.

---

## Vault data model

All files use flat YAML frontmatter and standard Obsidian wikilinks.

### 1. Goal Profile (`goals/<Goal Name>.md` or `wiki/projects/<Goal Name>.md`)

One readable command center per multi-quarter goal or project.

```yaml
---
type: goal
title: "2027 Onboarding Overhaul"
created: 2026-12-11
updated: 2026-12-11
status: active            # active | paused | done
horizon: "2027"
lens: product             # general | product
parent_bet: "[[2027 Onboarding Overhaul]]"
problem_index: "[[2027 Onboarding Overhaul — Problem Index]]"
tags:
  - goal
---
```

Sections:

- **`## Purpose`** — What changes if this goes well in 12 months, why it matters, explicit non-goals, and 3 accept/reject questions that filter incoming work.
- **`## Spine`** — How the problem space is organized. For the `product` lens: customer journey stages plus the handoff gates between them (for example, `Pre-Install -> Gate A: Ship-Ready -> Install Day -> Gate B: Live-Ready -> Days 1-90 Cradle`). Organizing by customer phase and handoff gate exposes cross-team seams that org-chart folders hide.
- **`## Shared Cruxes`** — The 3 to 5 root causes that explain ~80% of the Problem Index, each linking to the `P-xx` cards it explains and the teams it unlocks.
- **`## Unlocked Areas`** — Thematic clusters of linked `wiki/concepts/`, `ideas/`, and child `bets/`.
- **`## Business Case Rollup`** — Ranked value levers (time-to-revenue, early churn, product activation, cost to serve, competitive risk), separating sized numbers from `needs sizing`.
- **`## Linked Bets & Ideas`** — Auto-refreshed read-only table generated by `scripts/goals.py status` from `bets/` (children with `parent: "[[<Parent Bet>]]"` or explicit links) and `ideas/`.
- **`## Recent Extensions`** — Short dated log of what each `extend` pass added, merged, or changed.

### 2. Goal Problem Index (`wiki/meta/<Goal Name> — Problem Index.md`)

One structured ledger per goal, keeping all discovered problems comparable on a single page.

- Stable IDs (`P-01`, `P-02`, … or custom prefix like `GL-01`). Never renumber existing entries.
- Top summary table: `ID | Stage / Gate | Problem | Evidence | Levers | Linked | Verdict`.
- Per-card entry format:
  - **Stage / Gate** and **Who feels it** (customer, end-user, frontline operator, downstream product)
  - **Pain (no solution nouns):** observable failure in 1 to 3 sentences
  - **Current workaround / hack:** how people cope today
  - **Problem class:** `missing-contract` | `broken-handoff` | `blind-spot` | `local-debt`
  - **Evidence:** `none` | `anecdotal` | `real` — with verbatim quote receipts, source wikilinks, and pull dates; plus the cheapest check when not yet `real`
  - **Business levers & sizing:** tagged economic levers, rate over named total + concrete cases (or `needs sizing`)
  - **Linked notes:** existing `[[concepts/...]]`, `[[ideas/...]]`, `[[bets/...]]`
  - **Verdict:** `open` | `crux` | `pursue` | `park` | `kill`

### 3. Hybrid promotion to `vault-map`

Keeping early signals inside the Goal Problem Index prevents vault sprawl (50 thin `anecdotal` problem notes). When a Problem Card reaches `real` evidence or links to an idea/bet, `promote` can optionally materialize it as a standalone `type: problem` note (in `wiki/problems/` or `problems/`) with `goal: "[[<Goal Name>]]"` so `scripts/vault-map/build.py` automatically renders it as fog or a road to a bet.

---

## Skill operations (`skills/goals/SKILL.md` and `/goal`)

Five explicit routes, matching the routing-table style in `skills/bets/SKILL.md` and `skills/vault-map/SKILL.md`:

| Ask / trigger | Flow |
|---|---|
| new goal profile, start a goal, `/goal init` | 1. Init |
| extend goal, add call/note to goal, `/goal extend` | 2. Extend |
| find cruxes, cluster problems, `/goal synthesize` | 3. Synthesize |
| promote problem to idea or bet, `/goal promote` | 4. Promote |
| goal status, business case brief, `/goal status` | 5. Status & Brief |

### Flow 1 — `init`: Create a Goal Profile

1. Run a short purpose pass (one question at a time, or seed from an existing project note):
   - What is different 12 months from now?
   - What is the customer/domain spine (stages + handoff gates, or pillars)?
   - What are the 3 accept/reject tests and explicit non-goals?
   - Which lens applies (`product` or `general`) and which business levers matter?
2. Call `scripts/goals.py init` to scaffold the Goal Profile and Problem Index from templates (never overwriting existing notes).
3. Run `scripts/goals.py match` against the new goal's terms to surface existing `wiki/`, `ideas/`, and `bets/` notes that already belong under it.
4. Optionally ask if the user wants an umbrella Parent Bet in `bets/` (delegating to the `bets` skill opening interview).

### Flow 2 — `extend`: The core Tuesday workflow

Triggered whenever the user brings a call transcript, voice note, Slack thread, field visit, or new realization.

1. **Extract receipts:** pull every distinct topic with verbatim quote receipts (Agreed / Open / Dropped + commitments). Never invent an agreement.
2. **Invert solutions to problems:** strip any proposed feature/tool/hack ("give me an API", "add a threshold") back to the underlying pain without solution nouns.
3. **Match against the vault (`scripts/goals.py match`):**
   - Check existing Problem Cards in the goal's Problem Index first (**Merge Before Add**).
   - Check existing `ideas/`, `bets/`, `wiki/concepts/`, and `wiki/projects/` for links.
4. **Show an Extension Diff before writing:**
   - **Merge into existing card (`P-xx`):** new quote receipt, additional affected persona/team, evidence change.
   - **New card (`P-yy`):** stage/gate, pain, workaround, problem class, evidence grade, cheapest sizing check.
   - **Vault connections found:** existing notes, ideas, and bets that link to this signal.
   - **Suggested next actions:** cards that need data sizing, or cards ready to promote.
5. **Write on user confirmation:**
   - File raw source in `wiki/sources/` (following `wiki-ingest` / `save` rules and `wiki-lock.sh`).
   - Update the Goal Problem Index and the Goal Profile's `## Recent Extensions` and `## Linked Bets & Ideas`.
   - Refresh `wiki/log.md` and `wiki/hot.md`.

### Flow 3 — `synthesize`: Crux clustering and business-case pass

Run periodically (every 2 to 3 weeks or before quarterly planning).

1. Run `scripts/goals.py status --goal "<Goal>" --json` to get all cards grouped by stage, evidence grade, and lever.
2. Build a MECE Issue Tree and Causal Tree across the active cards to surface the **3 to 5 Shared Cruxes** where one root fix resolves multiple teams' problems.
3. Separate **cruxes** (high cross-team leverage, `real` evidence) from **unsized high-upside candidates** (queue for data pulls) and **local debt / noise** (recommend `park` or `kill`).
4. Update `## Shared Cruxes`, `## Unlocked Areas`, and `## Business Case Rollup` on the Goal Profile after user review.

### Flow 4 — `promote`: Unlock to Idea or Child Bet

1. Check readiness on the selected card or crux (real pain beyond one person, named business lever, cheapest test run or scoped, failure modes named).
2. Route by commitment level:
   - **Pre-commitment unlock:** create an `ideas/` note (`type: idea`, `solves: "[[...]]"`, `goal: "[[<Goal>]]"`).
   - **Committed bet:** delegate to the `bets` skill (`scripts/bets.py new`) with `parent: "[[<Parent Bet>]]"` and `from_ideas`, then run `scripts/bets.py score` to refresh `bets/Bet Radar.md`.
   - **Optional `vault-map` node:** materialize a standalone `type: problem` note when promoting so fog/roads render on the map.

### Flow 5 — `status` & `brief`: Portfolio view and stakeholder output

- **`status`:** runs `scripts/goals.py status` (deterministic, read-only) to print card counts by stage and evidence grade, top unsized high-leverage cards, open cruxes, and live status of linked child bets from `bets/`.
- **`brief`:** renders the current Goal Profile state into either:
  - a 30-second executive business case (What Changed / Why It Matters / What I Need, anchored to sized levers and cost of waiting), or
  - a solution-free PM problem brief (problem, outcomes, constraints, non-goals, open questions, acceptance checks) for partner teams.

---

## Deterministic CLI contract (`scripts/goals.py`)

Pure Python standard library. Reuses `scripts/_frontmatter.py`, `scripts/idea-links.py` tokenization/BM25 helpers (extracting shared matching utilities if helpful), and the shared `VAULT_ROOT` resolution convention (`--vault`, then `$VAULT_OS_VAULT_ROOT`, then cwd).

| Subcommand | Writes? | Purpose |
|---|---|---|
| `goals.py init --title "..." [--lens product\|general] [--prefix P] [--parent-bet "..."]` | Yes (refuses overwrite) | Scaffolds Goal Profile + Problem Index from templates. |
| `goals.py list [--json]` | No | Lists all `type: goal` notes with status, horizon, card count, and linked bet count. |
| `goals.py match --goal "<Goal>" < candidate.json` | No | Reads candidate problem/signal JSON on stdin; returns ranked matches against existing `P-xx` cards (for Merge Before Add) plus matching `ideas/`, `bets/`, `wiki/concepts/`, and `wiki/projects/`. |
| `goals.py status --goal "<Goal>" [--json]` | No | Parses Problem Index + scans `bets/` and `ideas/` for linked items; prints coverage by stage, evidence breakdown (`none`/`anecdotal`/`real`), unsized cards, and live child-bet table. |

Note: `goals.py` never mutates `bets/` notes (that belongs strictly to `scripts/bets.py`) and never edits `.raw/`.

---

## Repo file map (when built)

| Path | Role |
|---|---|
| `skills/goals/SKILL.md` | Cross-platform skill definition (`name` + `description` frontmatter) |
| `skills/goals/references/goal-contract.md` | Schema, Merge-Before-Add rules, evidence grades, delegation rules |
| `skills/goals/templates/goal-profile.md` | Starter template for Goal Profile (`general` and `product` lens sections) |
| `skills/goals/templates/problem-index.md` | Starter template for Goal Problem Index |
| `commands/goal.md` | `/goal` slash command entry point |
| `scripts/goals.py` | Stdlib-only CLI (`init`, `list`, `match`, `status`) |
| `tests/test_goals.py` | Hermetic temp-vault tests (wired into `Makefile` as `test-goals` and included in `make test`) |
| `docs/goals.md` | User guide matching `docs/bets.md` and `docs/planner.md` |
| `AGENTS.md` | Add `goals` under Gated skills (verified by `tests/test_manifests.py`) |

Release metadata (`.claude-plugin/*.json`, `.cursor-plugin/*.json`, `CITATION.cff`, `CHANGELOG.md`) bumps only when ready to cut a release, verified by `make test-manifests`.

---

## Phased build plan

### Slice 1 — Read-only script, templates, and hermetic tests
- Build `scripts/goals.py` (`init`, `list`, `match`, `status`) reusing `scripts/_frontmatter.py` and BM25/title matching logic from `scripts/idea-links.py`.
- Add `skills/goals/templates/goal-profile.md` and `skills/goals/templates/problem-index.md`.
- Add `tests/test_goals.py` covering: `init` no-overwrite guard, Problem Index parsing, Merge-Before-Add match ranking, cross-vault link discovery (`ideas/`, `bets/`, `concepts/`), and live child-bet status rollup from `bets/`.
- Wire `test-goals` into `Makefile`. Verify `make test` passes.

### Slice 2 — Skill, contract, command, and docs
- Write `skills/goals/SKILL.md`, `skills/goals/references/goal-contract.md`, `commands/goal.md`, and `docs/goals.md`.
- Register `goals` in `AGENTS.md` under Gated skills.
- Verify `make test` (including `make test-manifests`) passes.

### Slice 3 — Dogfood on a real year-long goal
- Run `/goal init` on a real 2027 multi-quarter goal in a live vault.
- Run `/goal extend` across 3 real call transcripts and notes; verify Merge-Before-Add catches overlapping root causes and links existing `ideas/`, `bets/`, and `concepts/` cleanly.
- Tune `match` thresholds and the `product` lens template based on real runs before releasing.

### Slice 4 — Optional `vault-map` integration (follow-up PR)
- Teach `scripts/vault-map/build.py` to recognize `type: goal` hubs and promoted `goal:` problem notes so multi-quarter goals can filter or highlight territories and roads on the strategy map.

---

## Open decisions to confirm before building

1. **Skill & command naming:** `goals` (`/goal`) vs. `project-profile` (`/project`) vs. `horizons`. (`goals` parallels `bets` and `planner` cleanly.)
2. **Default folder for Goal Profiles:** top-level `goals/` (parallel to `bets/`) vs. `wiki/projects/` (keeping everything inside `wiki/`). Supporting `--goals-dir` with one clear default covers both.
3. **Problem Card storage:** single Problem Index file per goal with optional promotion of `real` cards to standalone `type: problem` notes (recommended — avoids clutter while feeding `vault-map`), vs. one file per problem from day one.
4. **Shared matcher refactor:** whether to extract a tiny `scripts/_matching.py` helper shared by `scripts/idea-links.py` and `scripts/goals.py`, or import directly from `idea-links.py` (prefer a tiny shared module only if `test_idea_links.py` stays 100% green with zero behavior change).
