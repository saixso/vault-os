# vault-os: Agent Instructions

This repo is a Claude Code + Cursor plugin **and** an Obsidian vault that builds persistent, compounding knowledge bases using Andrej Karpathy's LLM Wiki pattern. It works with **any AI coding agent** that supports the Agent Skills standard, including Codex CLI, OpenCode, Cursor, and similar.

Skills follow the cross-platform Agent Skills spec. Newer skills use only `name` and `description` frontmatter. Older skills may still carry an optional `allowed-tools` field for Claude Code; agents that do not recognize it should ignore it.

**Prefer Core skills** unless the user explicitly asks for a gated or dormant capability.

## Skills Discovery

All skills live in `skills/<name>/SKILL.md`. Discovery depends on the agent:

- **Claude Code**: auto-discovered via `.claude-plugin/plugin.json` (install from the `vault-os-marketplace`).
- **Cursor**: auto-discovered via `.cursor-plugin/plugin.json` once the plugin is installed from the marketplace (`saixso/vault-os`) or as a self-hosted marketplace. No symlink needed.
- **Codex CLI / OpenCode / Gemini CLI / Windsurf**: still need a symlink. Run:

```bash
bash bin/setup-multi-agent.sh
```

Or manually:

```bash
# Codex CLI
ln -s "$(pwd)/skills" ~/.codex/skills/vault-os

# OpenCode
ln -s "$(pwd)/skills" ~/.opencode/skills/vault-os
```

## Skills

### Core (default path)

| Skill | Trigger phrases |
|---|---|
| `wiki` | `/wiki`, set up wiki, scaffold vault |
| `wiki-ingest` | ingest, ingest this url, ingest this image, batch ingest |
| `wiki-query` | query, what do you know about, query quick:, query deep: |
| `wiki-lint` | lint the wiki, health check, find orphans |
| `save` | /save, file this conversation |
| `hot-sync` | /hot-sync, /hot, refresh hot cache, regenerate hot.md |
| `defuddle` | clean this url, defuddle |
| `canvas` | /canvas, add to canvas, create canvas |
| `obsidian-markdown` | obsidian syntax, wikilink, callout |
| `obsidian-bases` | obsidian bases, .base file, dynamic table |
| `learn-mode` | learning mode, teach and quiz me on, make flashcards from, /learn-mode |

### Gated (needs setup or maintainer context)

| Skill | Gate |
|---|---|
| `publish` | Maintainer: version bump + push this plugin |
| `feature-request` | Maintainer: file ideas as GitHub issues |
| `planner` | Periodic notes: routes to `daily-planner`, `weekly-planner`, `monthly-planner`. Needs calendar, meeting-notes and mail connectors and the planner templates. See `docs/planner.md` |
| `bets` | Bets with owner, why, value, a status you set (in progress, paused, done), odds and what would prove it wrong, and at the close a decision rating (good, bad) kept apart from the result (won, lost, push). `scripts/bets.py` rewrites `bets/Bet Radar.md`. See `docs/bets.md` |
| `vault-map` | Strategy-game map of the vault (territories, terrain maturity, roads from idea to bet, unexplored routes, fog). `scripts/vault-map/build.py` writes JSON, self-contained HTML, and a weekly turn report |
| `theme` | Workstreams across folders, on a fixed list only the user changes. `scripts/theme.py` gathers each theme's bets, decisions and open items, prints a context pack for an agent, works out revenue estimates, and replaces outdated facts while keeping their history. See `docs/themes.md` |

### Dormant / advanced (opt-in only)

Do not lead with these. Use only when the user asks or a doc explicitly opts them in.

| Skill | Notes |
|---|---|
| `wiki-fold` | DragonScale log rollups |
| `wiki-retrieve` | Hybrid BM25 + rerank retrieval (opt-in setup) |
| `wiki-mode` | LYT / PARA / Zettelkasten methodology modes |
| `wiki-cli` | Obsidian CLI transport |
| `autoresearch` | Autonomous research loop (easy to misuse as ecosystem watch) |
| `think` | Niche thinking-loop helper |

DragonScale / Compound Vault guides: `docs/dragonscale-guide.md`, `docs/compound-vault-guide.md`.

## Key Conventions

- **Vault root**: the directory containing `wiki/` and `.raw/`
- **Hot cache**: `wiki/hot.md` (read at session start; Ground Truth owned by `scripts/hot-sync.sh`)
- **Source documents**: `.raw/` (immutable: agents never modify these)
- **Generated knowledge**: `wiki/` (agent-owned, links to sources via wikilinks)
- **Manifest**: `.raw/.manifest.json` tracks ingested sources (delta tracking)

## Bootstrap

When the user opens this project for the first time:

1. Read this file (`AGENTS.md`) and the project `CLAUDE.md` for full context
2. Read `skills/wiki/SKILL.md` for the orchestration pattern
3. If `wiki/hot.md` exists, read it silently to restore recent context (SessionStart may have already run `scripts/hot-sync.sh`)
4. If the user types `/wiki` (or "set up wiki"), follow the wiki skill's scaffold workflow

## Reference

- Plugin source: https://github.com/saixso/vault-os
- Pattern source: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
- Cross-reference: https://github.com/kepano/obsidian-skills (Obsidian-specific skills)
