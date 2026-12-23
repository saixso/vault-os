#!/usr/bin/env python3
"""Hermetic tests for scripts/theme.py. A made-up bakery vault only.

Usage:
  python3 tests/test_theme.py
"""
import contextlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import theme  # noqa: E402

TODAY = "2026-03-15"

LIST = """---
type: theme-list
goals:
  - Growth
  - Retention
themes:
  - New Shops
  - Bread Club
---
# Themes
"""

SHOPS = """---
type: domain
title: New Shops
status: active
created: 2026-02-01
theme_goals:
  - Growth
theme_tags:
  - new-shops
  - shop-opening
theme_roots:
  - "[[bets/Open Faster]]"
theme_terms:
  - new shop
  - oven rollout
finish:
finish_date: 2026-06-30
last_review:
---

# New Shops

We open bakeries, and this is why it matters.

## Goal measures

- Growth: days from lease to first sale [now:: 40] [target:: 10] [asof:: 2026-03-01] [src:: ops sheet]

## Revenue estimate

<!-- an example, not a fact
- shops_per_month = 999 [asof:: 2026-01-01] [src:: nobody]
-->
- shops_per_month = 6 [asof:: 2026-03-01] [src:: ops sheet]
- sales_per_shop_day = $1,000 [asof:: 2026-03-01] [src:: finance]
- Growth = (40 - 10) * shops_per_month * sales_per_shop_day [unit:: per month of openings]
- Margin = margin_rate * 5

## Current understanding

- Opening takes 45 days [asof:: 2026-02-01] [src:: old plan]
- The landlord signs first [asof:: 2025-10-01] [src:: lease call]

## Architecture

The oven talks to the till.

## What changed
"""

DAILY_1 = """## Ideas
- [[Idea - Window Bell]] new for the new shop
## Record
- [ ] #promise Send the new shop plan [to:: Ana] \u23f3 2026-03-03
- [ ] #todo Order flour for home \u23f3 2026-03-02
- #decision Every new shop gets one oven [expect:: ?] [review:: 2026-03-10] [src:: Ana call]
- [ ] #outcome New shop owner named [mtg:: Ana]
- [ ] Pick the new shop tiles \u23f3 2026-03-02
"""
DAILY_2 = """## Record
- [ ] #promise Send the new shop plan (still open) [to:: Ana] \u23f3 2026-03-05
- [x] Pick the new shop tiles \u2705 2026-03-04
- #decision The oven rollout starts in May [expect:: 3 shops live] [src:: Bo call]
- A renew shopper programme is not the theme
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.v = tempfile.mkdtemp(prefix="theme-test-")
        self.addCleanup(shutil.rmtree, self.v)
        os.makedirs(os.path.join(self.v, ".obsidian"))
        self.put("wiki/domains/Themes.md", LIST)
        self.put("wiki/domains/New Shops.md", SHOPS)
        self.put("bets/Open Faster.md", "---\ntype: bet\ntags:\n  - bet\nowner: Ana\nstatus: in progress\n"
                 "why: Shops open late.\nvalue: A shop open in 10 days.\n---\n# Open Faster\n")
        self.put("bets/Oven Kit.md", "---\ntype: bet\nstatus: in progress\nwhy: One kit.\nparent: \"[[Open Faster]]\"\n---\n")
        self.put("bets/Oven Bolts.md", "---\ntype: bet\nstatus: done\nparent: \"[[Oven Kit]]\"\n---\n")
        self.put("bets/Van Fleet.md", "---\ntype: bet\nstatus: in progress\n---\n")
        self.put("wiki/concepts/Proofing.md", "---\ntype: concept\ntags: [bread, new-shops]\nsummary: Dough rests.\n---\n")
        self.put("Shop Ideas/Idea - Window Bell.md", "---\ntags:\n- idea\n---\nSee [[Oven Kit]].\n")
        self.put("wiki/log.md", "[[Open Faster]]\n")
        self.put("inbox/note.md", "---\ntags: [new-shops]\n---\n[[Open Faster]]\n")
        self.put("reviews/daily/2026-03-02.md", DAILY_1)
        self.put("reviews/daily/2026-03-04.md", DAILY_2)

    def put(self, rel, text):
        path = os.path.join(self.v, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def get(self, rel):
        with open(os.path.join(self.v, rel), encoding="utf-8", newline="") as fh:
            return fh.read()

    def run_(self, *args, today=TODAY):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            theme.main(["--vault", self.v, "--today", today, *args])
        return out.getvalue()

    def fails(self, needle, *args):
        with self.assertRaises(SystemExit) as e:
            self.run_(*args)
        self.assertIn(needle, str(e.exception))

    def tree(self):
        return {str(p): p.read_bytes() for p in pathlib.Path(self.v).rglob("*") if p.is_file()}


class ListTests(Base):
    def test_only_names_on_the_list_work(self):
        for cmd in ("new", "build", "pack", "sweep", "review", "status"):
            self.fails("on the user's list", cmd, "Cakes")
        self.assertFalse(os.path.exists(os.path.join(self.v, "wiki/domains/Cakes.md")))

    def test_goal_off_the_list_is_refused(self):
        self.put("wiki/domains/New Shops.md", SHOPS.replace("  - Growth", "  - Fame"))
        self.fails("not a goal", "build", "New Shops")

    def test_slug_and_case_find_the_theme(self):
        self.assertIn("New Shops, as of", self.run_("pack", "new-shops"))

    def test_missing_list_and_duplicates(self):
        self.put("wiki/domains/Themes.md", LIST.replace("Bread Club", "growth"))
        self.fails("twice", "list")
        os.remove(os.path.join(self.v, "wiki/domains/Themes.md"))
        self.fails("The user names", "list")

    def test_path_in_a_name_is_refused(self):
        self.put("wiki/domains/Themes.md", LIST.replace("Bread Club", "../../evil"))
        self.fails("cannot be a file name", "list")

    def test_new_starts_a_note_once_and_its_examples_are_not_facts(self):
        self.run_("new", "Bread Club")
        self.run_("new", "Growth")
        self.fails("already exists", "new", "Bread Club")
        self.assertIn("type: goal", self.get("wiki/domains/Growth.md"))
        text = self.run_("pack", "Bread Club")
        self.assertNotIn("sites_per_month", text)
        self.run_("build", "Bread Club")
        self.assertIn("0 notes", self.run_("build", "Bread Club"))


class BuildTests(Base):
    def test_members_by_root_parent_chain_and_tag(self):
        self.run_("build", "New Shops")
        text = self.get("wiki/domains/New Shops.md")
        for name in ("Open Faster", "Oven Kit", "Oven Bolts", "Proofing"):
            self.assertIn(f"| [[{name}]] |", text)
        for name in ("Van Fleet", "[[note]]", "[[log]]", "Window Bell]]"):
            self.assertNotIn(name, text)

    def test_a_note_can_belong_to_two_themes(self):
        self.run_("new", "Bread Club")
        self.put("bets/Van Fleet.md", "---\ntype: bet\nstatus: in progress\ntags: [new-shops, bread-club]\n---\n")
        for name in ("New Shops", "Bread Club"):
            self.run_("build", name)
            self.assertIn("[[Van Fleet]]", self.get(f"wiki/domains/{name}.md"))
        self.assertEqual(json.loads(self.run_("status", "--json"))["bets_without_theme"], [])

    def test_a_bet_can_have_two_parents(self):
        self.put("bets/Van Fleet.md", "---\ntype: bet\nparent:\n  - \"[[Oven Kit]]\"\n  - \"[[Elsewhere]]\"\n---\n")
        self.run_("build", "New Shops")
        self.assertIn("[[Van Fleet]]", self.get("wiki/domains/New Shops.md"))

    def test_user_text_is_kept_and_a_second_run_changes_nothing(self):
        self.run_("build", "New Shops")
        text = self.get("wiki/domains/New Shops.md")
        self.assertTrue(text.startswith(SHOPS.rstrip("\n")))
        before = self.tree()
        self.assertIn("unchanged wiki/domains/New Shops.md", self.run_("build", "New Shops"))
        self.assertEqual(before, self.tree())

    def test_broken_markers_write_nothing(self):
        self.put("wiki/domains/New Shops.md", SHOPS + theme.START + "\nmine\n")
        before = self.tree()
        self.fails("markers are broken", "build", "New Shops")
        self.assertEqual(before, self.tree())

    def test_crlf_note_stays_crlf(self):
        self.put("wiki/domains/New Shops.md", SHOPS.replace("\n", "\r\n"))
        self.run_("build", "New Shops")
        text = self.get("wiki/domains/New Shops.md")
        self.assertEqual(text.count("\n"), text.count("\r\n"))

    def test_base_lists_untagged_members_by_path_and_keeps_hand_edits(self):
        self.run_("build", "New Shops")
        base = self.get("dashboards/New Shops.base")
        self.assertIn('file.hasTag("new-shops")', base)
        self.assertIn('file.path == "bets/Oven Kit.md"', base)
        self.assertNotIn("Proofing", base)
        self.put("dashboards/New Shops.base", "views: []\n")
        self.assertIn("edited by hand", self.run_("build", "New Shops"))
        self.assertEqual(self.get("dashboards/New Shops.base"), "views: []\n")

    def test_same_named_notes_get_full_path_links(self):
        self.put("Projects/Proofing.md", "---\ntype: project\n---\n")
        self.run_("build", "New Shops")
        self.assertIn("[[wiki/concepts/Proofing\\|Proofing]]", self.get("wiki/domains/New Shops.md"))

    def test_unknown_or_ambiguous_root_is_an_error(self):
        self.put("Old/Open Faster.md", "x")
        self.run_("build", "New Shops")   # the root gives a folder, so it is clear
        self.put("wiki/domains/New Shops.md", SHOPS.replace("[[bets/Open Faster]]", "[[Open Faster]]"))
        self.fails("2 notes match", "build", "New Shops")

    def test_parent_loop_ends(self):
        self.put("bets/Open Faster.md", "---\ntype: bet\nparent: \"[[Oven Bolts]]\"\n---\n")
        self.assertIn("4 notes", self.run_("build", "New Shops"))


class DailyTests(Base):
    def test_open_items_join_copies_and_drop_done_ones(self):
        text = self.run_("pack", "New Shops")
        self.assertIn("Send the new shop plan (still open) (12 days overdue, owed to Ana, in 2 daily notes)", text)
        self.assertNotIn("tiles", text)
        self.assertNotIn("flour", text)
        self.assertNotIn("owner named", text)

    def test_tasks_that_differ_stay_apart(self):
        self.put("reviews/daily/2026-03-05.md", "- [ ] Call Ana about new shop\n- [ ] Call Bo about oven rollout\n")
        text = self.run_("pack", "New Shops")
        self.assertIn("Call Ana", text)
        self.assertIn("Call Bo", text)

    def test_a_task_reopened_after_a_tick_is_open(self):
        self.put("reviews/daily/2026-03-06.md", "- [ ] Pick the new shop tiles \u23f3 2026-03-06\n")
        self.assertIn("Pick the new shop tiles (9 days overdue)", self.run_("pack", "New Shops"))

    def test_decisions_say_when_no_result_was_written(self):
        text = self.run_("pack", "New Shops")
        self.assertIn("one oven (expects: no result written down)", text)
        self.assertIn("starts in May (expects: 3 shops live)", text)
        self.assertNotIn("renew shopper", text)

    def test_long_lists_say_how_many_more(self):
        kinds = ["alder", "birch", "cedar", "elm", "fir", "hazel", "ivy", "juniper", "larch", "maple", "oak", "pine", "rowan"]
        self.put("reviews/daily/2026-03-05.md", "".join(f"- [ ] {k} {k}x {k}y new shop\n" for k in kinds))
        self.assertIn("- and 2 more", self.run_("pack", "New Shops"))


class RevenueTests(Base):
    def test_estimate_and_missing_input(self):
        text = self.run_("pack", "New Shops")
        self.assertIn("Growth: $180,000 per month of openings, estimate = (40 - 10)", text)
        self.assertIn("Margin: no estimate, missing margin_rate", text)

    def test_only_arithmetic_runs(self):
        for expr in ("__import__('os')", "shops_per_month ** 9", "shops_per_month.real", "len(shops_per_month)", "1 +"):
            self.put("wiki/domains/New Shops.md", SHOPS.replace("margin_rate * 5", expr))
            line = next(l for l in self.run_("pack", "New Shops").split("\n") if l.startswith("- Margin"))
            self.assertIn("no estimate", line)

    def test_divide_by_zero_and_percent(self):
        self.put("wiki/domains/New Shops.md", SHOPS.replace("margin_rate * 5", "5 / (1 - 1)"))
        self.assertIn("divides by zero", self.run_("pack", "New Shops"))
        self.put("wiki/domains/New Shops.md", SHOPS.replace("- Margin = margin_rate * 5", "- margin_rate = 20%\n- Margin = margin_rate * 500"))
        self.assertIn("Margin: $100, estimate = margin_rate * 500; no source or date for margin_rate", self.run_("pack", "New Shops"))


class PackTests(Base):
    def test_order_and_nothing_written(self):
        before = self.tree()
        text = self.run_("pack", "New Shops")
        self.assertEqual(before, self.tree())
        heads = [l[3:] for l in text.split("\n") if l.startswith("## ")]
        self.assertEqual(heads[:3], ["Where it stands", "Open, oldest overdue first", "Current understanding"])
        self.assertIn("A shop open in 10 days (by 2026-06-30, from Open Faster)", text)
        self.assertIn("The oven talks to the till.", text)

    def test_what_this_is_comes_first(self):
        self.put("wiki/domains/New Shops.md", SHOPS.replace("## Goal measures", "## What this is\n\nOpening bakeries sooner.\n\n## Goal measures"))
        text = self.run_("pack", "New Shops")
        self.assertIn("## What this is\nOpening bakeries sooner.\n\n## Where it stands", text)
        self.assertEqual(text.count("Opening bakeries sooner."), 1)

    def test_budget_holds_and_names_what_was_left_out(self):
        for i in range(80):
            self.put(f"wiki/concepts/Loaf {i}.md", f"---\ntype: concept\ntags: [new-shops]\nsummary: {'crumb ' * 20}\n---\n")
        text = self.run_("pack", "New Shops", "--budget", "900")
        self.assertLessEqual(theme.tokens(text), 900)
        self.assertIn("Left out to stay in budget: ", text)
        self.assertIn("Concepts (", text)


class SweepTests(Base):
    def test_lists_reasons_and_writes_nothing(self):
        before = self.tree()
        text = self.run_("sweep", "New Shops")
        self.assertIn("bets/Oven Kit.md: parent is Open Faster", text)
        self.assertIn("Shop Ideas/Idea - Window Bell.md: links to Oven Kit", text)
        self.assertNotIn("wiki/log.md", text)
        self.assertNotIn("inbox", text)
        self.assertEqual(before, self.tree())

    def test_apply_tags_only_the_named_notes(self):
        self.run_("sweep", "New Shops", "--apply", "Oven Kit")
        self.assertIn("tags:\n  - new-shops\n---", self.get("bets/Oven Kit.md"))
        self.assertNotIn("new-shops", self.get("bets/Open Faster.md"))
        self.run_("sweep", "New Shops", "--apply", "Van Fleet")
        self.assertIn("new-shops", self.get("bets/Van Fleet.md"))
        before = self.tree()
        for name in ("Van Fleet", "New Shops", "Themes"):
            self.fails("nothing was changed", "sweep", "New Shops", "--apply", "Oven Bolts", name)
        self.fails("0 notes match", "sweep", "New Shops", "--apply", "Oven Bolts", "Nowhere")
        self.assertEqual(before, self.tree())

    def test_add_tag_keeps_the_list_style(self):
        for head, want in [("tags:\n  - a\nx: 1", "tags:\n  - a\n  - t\nx: 1"), ("tags:\n- a", "tags:\n- a\n- t"),
                           ("tags: [a, b]", "tags: [a, b, t]"), ("tags: []", "tags: [t]"), ("tags: a", "tags: [a, t]"),
                           ("tags:", "tags:\n  - t"), ("x: 1", "x: 1\ntags:\n  - t")]:
            self.assertEqual(theme.add_tag(f"---\n{head}\n---\nbody\n", "t"), f"---\n{want}\n---\nbody\n")
        self.assertIsNone(theme.add_tag("no frontmatter", "t"))
        self.assertIsNone(theme.add_tag("---\ntags: {a: b}\n---\n", "t"))


class StatusTests(Base):
    def test_counts_and_bets_with_no_theme(self):
        s = json.loads(self.run_("status", "--json"))
        t = s["themes"][0]
        self.assertEqual((t["open"], t["overdue"], t["decisions"], t["decisions_no_result"]), (1, 1, 2, 1))
        self.assertEqual(len(t["decisions_past_review"]), 1)
        self.assertEqual(t["closed_recent"], 1)
        self.assertEqual(s["bets_without_theme"], ["Van Fleet"])
        self.assertEqual(s["no_note"], ["Bread Club"])

    def test_no_recent_evidence_is_said_plainly(self):
        self.assertIn("no recent evidence, last dated 2026-03-04", self.run_("status", today="2026-05-01"))

    def test_next_meeting_to_decide_in(self):
        self.put("reviews/daily/2026-03-16.md", "**9:00 Ana** \u00b7 decide \u00b7 which new shop opens first?\n")
        self.assertIn("which new shop opens first?", self.run_("status", "New Shops"))


class LearnTests(Base):
    def test_replace_moves_the_old_line_to_what_changed(self):
        self.run_("build", "New Shops")
        self.run_("learn", "New Shops", "--text", "Opening takes 40 days", "--src", "[[ops sheet]]",
                  "--replaces", "45 days", "--why", "measured it")
        text = self.get("wiki/domains/New Shops.md")
        known, changed = text.split("## Current understanding")[1].split("## What changed")
        self.assertIn("- Opening takes 40 days [asof:: 2026-03-15] [src:: ops sheet]", known)
        self.assertNotIn("45 days", known)
        self.assertIn('- 2026-03-15: was "Opening takes 45 days" (as of 2026-02-01; old plan). '
                      "Now: Opening takes 40 days. Why: measured it", changed.split(theme.START)[0])
        self.assertNotIn("45 days", self.run_("pack", "New Shops"))

    def test_add_drop_and_refusals(self):
        self.run_("learn", "New Shops", "--text", "Ovens need two people", "--src", "Bo call")
        self.run_("learn", "New Shops", "--replaces", "landlord", "--why", "not true in Spain")
        text = self.get("wiki/domains/New Shops.md")
        self.assertIn("Ovens need two people", text)
        self.assertIn("Dropped. Why: not true in Spain", text)
        before = self.tree()
        self.fails("already in", "learn", "New Shops", "--text", "ovens need two people", "--src", "x")
        self.fails("needs --src", "learn", "New Shops", "--text", "x")
        self.fails("needs --why", "learn", "New Shops", "--text", "x", "--src", "y", "--replaces", "Ovens")
        self.fails("0 lines match", "learn", "New Shops", "--text", "x", "--src", "y", "--replaces", "zzz", "--why", "w")
        self.assertEqual(before, self.tree())

    def test_old_facts_and_contradictions_need_a_check(self):
        self.put("wiki/concepts/Proofing.md", "---\ntype: concept\ntags: [new-shops]\n---\n> [!contradiction] no\n")
        text = self.run_("pack", "New Shops")
        self.assertIn("Not confirmed since 2025-10-01: The landlord signs first", text)
        self.assertIn("Contradiction flagged in [[Proofing]]", text)

    def test_review_reads_since_the_last_one(self):
        self.assertIn("one oven", self.run_("review", "New Shops"))
        self.run_("review", "New Shops", "--done", "2026-03-02")
        text = self.run_("review", "New Shops")
        self.assertNotIn("one oven", text)
        self.assertIn("starts in May", text)
        self.run_("review", "New Shops", "--done")
        self.assertIn("last_review: 2026-03-14", self.get("wiki/domains/New Shops.md"))

    def test_superseded_note_leaves_the_pack(self):
        self.put("wiki/concepts/Cold Proofing.md", "---\ntype: concept\ntags: [new-shops]\n---\nBetter.\n")
        self.run_("supersede", "Proofing", "Cold Proofing")
        self.assertIn('superseded_by: "[[wiki/concepts/Cold Proofing]]"', self.get("wiki/concepts/Proofing.md"))
        self.assertNotIn("- Proofing:", self.run_("pack", "New Shops"))
        self.run_("build", "New Shops")
        self.assertIn("- [[Proofing]], now [[wiki/concepts/Cold Proofing]]", self.get("wiki/domains/New Shops.md"))
        self.fails("itself replaced", "supersede", "Cold Proofing", "Proofing")


if __name__ == "__main__":
    unittest.main()
