# Themes

A theme is a workstream you follow across folders. Its bets, projects, decisions
and concepts stay where they are; one theme note gathers them. Themes serve
goals. Both are a fixed list that only you change.

| Part | Path |
|---|---|
| Skill | `skills/theme/SKILL.md` |
| Templates | `skills/theme/templates/` |
| Script | `scripts/theme.py` (standard library only) |
| Command | `/theme` |
| Tests | `tests/test_theme.py`, `make test-theme` |

## Files in the vault

| File | Written by |
|---|---|
| `wiki/domains/Themes.md` | You: the list of goals and themes |
| `wiki/domains/<Goal>.md` | You: metric, target, dates |
| `wiki/domains/<Theme>.md` | You, plus `learn` for facts and `build` between the THEME-INDEX markers |
| `dashboards/<Theme>.base` | `build`, until you edit it; then `build` leaves it alone |

## What belongs to a theme

- A note listed in `theme_roots`.
- A note whose `parent:` leads to a root, at any depth.
- A note with one of the `theme_tags`.
- A task, decision or idea line in a daily note that holds one of the exact
  phrases in `theme_terms`.

A note can belong to several themes. Each theme counts it, so do not add counts or
revenue estimates across themes.

The inbox, reviews, dashboards, templates, archives, indexes and logs never
belong.

## Commands

```
export VAULT_OS_VAULT_ROOT=/path/to/your/vault
python3 scripts/theme.py list
python3 scripts/theme.py new "New Shops"
python3 scripts/theme.py build "New Shops"
python3 scripts/theme.py pack "New Shops" --budget 4000
python3 scripts/theme.py sweep "New Shops"
python3 scripts/theme.py status --json
python3 scripts/theme.py learn "New Shops" --text "Opening takes 40 days" --src "ops sheet" \
  --replaces "45 days" --why "measured in January"
```

## Limits

- The script cannot tell that two sentences disagree. The agent checks that when
  you log, and can miss some. `build` lists flagged contradictions and facts not
  confirmed for 90 days.
- Tasks copied from one daily note to the next are joined when their words are
  nearly the same. A task reworded a lot counts twice.
- A task done but never ticked still shows as open.
- The Base file's "Not edited for 14 days" view uses the file's modified time,
  which a sync or a tag change resets. `status` uses dates written in notes.
