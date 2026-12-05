#!/usr/bin/env python3
"""test_hooks_schema.py — hermetic schema and safety tests for plugin hook configs.

Guards hooks/hooks.json and hooks/cursor-hooks.json against recurring hook bugs:
  - v2.4.1: `"type": "prompt"` on `SessionStart` (no conversation yet -> error).
  - B1+H1 (d2f9d35): unscoped `git diff --cached`/`git commit` sweeping unrelated
    staged files into `"wiki: auto-commit"` (fixed in hooks.json, missed in
    cursor-hooks.json).
  - H3 (7120970) & H4+S2 (3eb7ce6): missing wiki-lock deferral, missing
    `.vault-meta/auto-commit.disabled` opt-out, and missing `clear-stale` reaper
    in cursor-hooks.json due to duplicated inline commands.

Checks:
  1. Both files are valid JSON with the expected top-level shape.
  2. Event names are known.
  3. Each hook declares a valid `type` and the payload key that type needs.
  4. SessionStart accepts `command` hooks only.
  5. SessionStart matcher tokens are valid.
  6. Every command hook is syntactically valid shell (`bash -n`).
  7. Cursor hooks carry commands only (Cursor cannot inject prompts).
  8. Claude SessionStart and Cursor sessionStart stay in parity (hot-sync,
     cat wiki/hot.md, wiki-lock clear-stale).
  9. Claude PostToolUse and Cursor afterFileEdit both delegate to
     scripts/auto-commit.sh and pass behavioral git-sandbox safety checks
     (pathspec scoping, opt-out gate, lock deferral, lock-failure logging).

No network, no LLM. Pure stdlib plus bash + git.

Usage:
  python3 tests/test_hooks_schema.py
"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAUDE_HOOKS = ROOT / "hooks" / "hooks.json"
CURSOR_HOOKS = ROOT / "hooks" / "cursor-hooks.json"

# Claude Code lifecycle events this plugin is allowed to register.
KNOWN_EVENTS = {
    "SessionStart",
    "Stop",
    "PreToolUse",
    "PostToolUse",
    "PreCompact",
    "PostCompact",
    "UserPromptSubmit",
}

# Hook types and the payload key each one requires.
TYPE_PAYLOAD = {
    "command": "command",
    "prompt": "prompt",
    "http": "url",
    "agent": "agent",
}

# Events that fire with no conversation in place. A prompt hook has nowhere to
# inject on these, so only command hooks are legal. Inject startup context by
# writing to STDOUT from a command hook instead.
COMMAND_ONLY_EVENTS = {"SessionStart"}

# Valid SessionStart matcher tokens (the matcher is a `|` alternation).
SESSION_START_MATCHERS = {"startup", "resume", "clear", "compact"}


class Fail(SystemExit):
    pass


def assert_eq(label, expected, actual):
    if expected != actual:
        raise Fail(f"FAIL {label}: expected {expected!r}, got {actual!r}")
    print(f"OK   {label}")


def assert_true(label, cond, detail=""):
    if not cond:
        raise Fail(f"FAIL {label}{': ' + detail if detail else ''}")
    print(f"OK   {label}")


def load(path):
    if not path.is_file():
        raise Fail(f"FAIL missing hook config: {path}")
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise Fail(f"FAIL invalid JSON in {path.name}: {exc}")


def iter_claude_hooks(cfg):
    """Yield (event, matcher, index, hook) for every Claude hook entry."""
    for event, entries in cfg["hooks"].items():
        for entry in entries:
            for i, hook in enumerate(entry.get("hooks", [])):
                yield event, entry.get("matcher", ""), i, hook


# ─── Shape ───────────────────────────────────────────────────────────────────
def test_claude_shape():
    cfg = load(CLAUDE_HOOKS)
    assert_true("hooks.json has top-level hooks object",
                isinstance(cfg.get("hooks"), dict))
    for event, entries in cfg["hooks"].items():
        assert_true(f"{event} value is a list", isinstance(entries, list))
        assert_true(f"{event} has at least one entry", len(entries) > 0)
        for entry in entries:
            assert_true(f"{event} entry has string matcher",
                        isinstance(entry.get("matcher", ""), str))
            assert_true(f"{event} entry has non-empty hooks list",
                        isinstance(entry.get("hooks"), list) and entry["hooks"])
    return cfg


def test_event_names_known(cfg):
    unknown = sorted(set(cfg["hooks"]) - KNOWN_EVENTS)
    assert_eq("all event names known", [], unknown)


# ─── Hook types and payloads ─────────────────────────────────────────────────
def test_hook_types_valid(cfg):
    for event, _, i, hook in iter_claude_hooks(cfg):
        t = hook.get("type")
        assert_true(f"{event}[{i}] type is known",
                    t in TYPE_PAYLOAD, f"got {t!r}")
        key = TYPE_PAYLOAD[t]
        val = hook.get(key)
        assert_true(f"{event}[{i}] type={t} carries non-empty {key}",
                    isinstance(val, str) and val.strip() != "")


def test_no_prompt_hook_on_command_only_events(cfg):
    """The v2.4.1 regression gate."""
    offenders = [
        f"{event}[{i}]"
        for event, _, i, hook in iter_claude_hooks(cfg)
        if event in COMMAND_ONLY_EVENTS and hook.get("type") != "command"
    ]
    assert_eq(f"{'/'.join(sorted(COMMAND_ONLY_EVENTS))} carries command hooks only",
              [], offenders)


def test_session_start_matchers(cfg):
    for entry in cfg["hooks"].get("SessionStart", []):
        tokens = [t for t in entry.get("matcher", "").split("|") if t]
        assert_true("SessionStart matcher is non-empty", bool(tokens))
        bad = sorted(set(tokens) - SESSION_START_MATCHERS)
        assert_eq("SessionStart matcher tokens valid", [], bad)


# ─── Command hooks are runnable shell ────────────────────────────────────────
def test_command_hooks_parse_as_shell(cfg):
    for event, _, i, hook in iter_claude_hooks(cfg):
        if hook.get("type") != "command":
            continue
        proc = subprocess.run(
            ["bash", "-n"], input=hook["command"],
            text=True, capture_output=True,
        )
        assert_eq(f"{event}[{i}] command parses as shell", 0, proc.returncode)


# ─── Hot-cache restore path must survive ─────────────────────────────────────
def test_hot_cache_restore_present(cfg):
    """SessionStart STDOUT is the only working hot-cache restore path.

    Removing this hook kills the feature silently, so pin it.
    """
    found = any(
        hook.get("type") == "command" and "wiki/hot.md" in hook.get("command", "")
        for event, _, _, hook in iter_claude_hooks(cfg)
        if event == "SessionStart"
    )
    assert_true("SessionStart still cats wiki/hot.md", found)


# ─── Cursor config ───────────────────────────────────────────────────────────
def test_cursor_hooks_are_commands_only():
    cfg = load(CURSOR_HOOKS)
    assert_true("cursor-hooks.json declares a version", "version" in cfg)
    assert_true("cursor-hooks.json has top-level hooks object",
                isinstance(cfg.get("hooks"), dict))
    for event, entries in cfg["hooks"].items():
        assert_true(f"cursor {event} value is a list", isinstance(entries, list))
        for i, hook in enumerate(entries):
            cmd = hook.get("command")
            assert_true(f"cursor {event}[{i}] has non-empty command",
                        isinstance(cmd, str) and cmd.strip() != "")
            assert_true(f"cursor {event}[{i}] declares no prompt",
                        "prompt" not in hook,
                        "Cursor cannot inject prompts; use rules/vault-os.mdc")
            proc = subprocess.run(
                ["bash", "-n"], input=cmd, text=True, capture_output=True,
            )
            assert_eq(f"cursor {event}[{i}] command parses as shell",
                      0, proc.returncode)
    return cfg


# ─── Claude/Cursor parity & behavioral safety ────────────────────────────────
def _claude_event_commands(cfg, event):
    return [
        hook["command"]
        for ev, _, _, hook in iter_claude_hooks(cfg)
        if ev == event and hook.get("type") == "command"
    ]


def _cursor_event_commands(cfg, event):
    return [h["command"] for h in cfg["hooks"].get(event, []) if "command" in h]


def test_session_start_parity(claude_cfg, cursor_cfg):
    required = [
        ("scripts/hot-sync.sh", "hot-sync refresh"),
        ("wiki/hot.md", "hot-cache restore"),
        ("scripts/wiki-lock.sh clear-stale", "stale-lock reaper (H4)"),
    ]
    for label, cmds in (
        ("Claude SessionStart", _claude_event_commands(claude_cfg, "SessionStart")),
        ("Cursor sessionStart", _cursor_event_commands(cursor_cfg, "sessionStart")),
    ):
        joined = "\n".join(cmds)
        for token, desc in required:
            assert_true(
                f"{label} includes {desc}",
                token in joined,
                f"missing '{token}' — keep hooks/hooks.json and hooks/cursor-hooks.json in parity",
            )


def test_auto_commit_single_sourced(claude_cfg, cursor_cfg):
    for label, cmds in (
        ("Claude PostToolUse", _claude_event_commands(claude_cfg, "PostToolUse")),
        ("Cursor afterFileEdit", _cursor_event_commands(cursor_cfg, "afterFileEdit")),
    ):
        assert_true(
            f"{label} delegates to scripts/auto-commit.sh",
            any("scripts/auto-commit.sh" in c for c in cmds),
            "route auto-commit through scripts/auto-commit.sh instead of duplicating inline git commands",
        )


def _git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, text=True, capture_output=True, check=True,
    ).stdout.strip()


def _init_sandbox():
    sandbox = Path(tempfile.mkdtemp(prefix="hooks-test-"))
    (sandbox / "wiki").mkdir()
    (sandbox / ".raw").mkdir()
    (sandbox / ".vault-meta" / "locks").mkdir(parents=True)
    (sandbox / "scripts").mkdir()
    for name in ("auto-commit.sh", "wiki-lock.sh", "_vault-root.sh"):
        src = ROOT / "scripts" / name
        if src.is_file():
            dst = sandbox / "scripts" / name
            shutil.copy2(src, dst)
            dst.chmod(dst.stat().st_mode | stat.S_IXUSR)
    shutil.copy2(ROOT / ".gitignore", sandbox / ".gitignore")
    (sandbox / "wiki" / "page.md").write_text("initial\n", encoding="utf-8")
    (sandbox / ".raw" / ".gitkeep").write_text("", encoding="utf-8")
    (sandbox / ".vault-meta" / ".gitkeep").write_text("", encoding="utf-8")
    (sandbox / "UNRELATED.md").write_text("v1\n", encoding="utf-8")
    _git(sandbox, "init", "-q")
    _git(sandbox, "config", "user.email", "test@example.com")
    _git(sandbox, "config", "user.name", "Test")
    _git(sandbox, "add", "-A")
    _git(sandbox, "commit", "-qm", "seed")
    return sandbox


def _run_hook(sandbox, cmd):
    env = dict(os.environ)
    env["VAULT_OS_VAULT_ROOT"] = str(sandbox)
    env.pop("WIKI_LOCK_VAULT", None)
    return subprocess.run(["bash", "-c", cmd], cwd=sandbox, env=env, text=True, capture_output=True)


def test_auto_commit_behavior(claude_cfg, cursor_cfg):
    targets = [
        ("Claude PostToolUse", _claude_event_commands(claude_cfg, "PostToolUse")[0]),
        ("Cursor afterFileEdit", _cursor_event_commands(cursor_cfg, "afterFileEdit")[0]),
    ]
    for label, cmd in targets:
        sandbox = _init_sandbox()
        try:
            # 1. B1+H1: unrelated staged file alone must NOT trigger a commit.
            head0 = _git(sandbox, "rev-parse", "HEAD")
            (sandbox / "UNRELATED.md").write_text("staged-only\n", encoding="utf-8")
            _git(sandbox, "add", "UNRELATED.md")
            _run_hook(sandbox, cmd)
            assert_eq(f"{label}: unrelated staged file alone does not trigger auto-commit",
                      head0, _git(sandbox, "rev-parse", "HEAD"))

            # 2. B1+H1: wiki edit commits ONLY wiki/ and keeps UNRELATED.md staged.
            (sandbox / "wiki" / "page.md").write_text("edit-1\n", encoding="utf-8")
            _run_hook(sandbox, cmd)
            head1 = _git(sandbox, "rev-parse", "HEAD")
            assert_true(f"{label}: wiki edit creates auto-commit", head1 != head0)
            committed = _git(sandbox, "show", "--name-only", "--format=", "HEAD").splitlines()
            assert_eq(f"{label}: auto-commit contains only wiki/page.md (B1+H1)",
                      ["wiki/page.md"], committed)
            still_staged = _git(sandbox, "diff", "--cached", "--name-only").splitlines()
            assert_eq(f"{label}: UNRELATED.md remains staged untouched",
                      ["UNRELATED.md"], still_staged)

            # 3. S2: .vault-meta/auto-commit.disabled suppresses auto-commit.
            (sandbox / ".vault-meta" / "auto-commit.disabled").write_text("", encoding="utf-8")
            (sandbox / "wiki" / "page.md").write_text("edit-while-disabled\n", encoding="utf-8")
            _run_hook(sandbox, cmd)
            assert_eq(f"{label}: auto-commit.disabled opt-out suppresses commit (S2)",
                      head1, _git(sandbox, "rev-parse", "HEAD"))
            (sandbox / ".vault-meta" / "auto-commit.disabled").unlink()

            # 4. H3: active wiki-lock defers auto-commit until released.
            lock_env = dict(os.environ, VAULT_OS_VAULT_ROOT=str(sandbox))
            lock_env.pop("WIKI_LOCK_VAULT", None)
            subprocess.run(["bash", "scripts/wiki-lock.sh", "acquire", "wiki/page.md"],
                           cwd=sandbox, env=lock_env, check=True, capture_output=True)
            _run_hook(sandbox, cmd)
            assert_eq(f"{label}: active wiki-lock defers auto-commit (H3)",
                      head1, _git(sandbox, "rev-parse", "HEAD"))
            subprocess.run(["bash", "scripts/wiki-lock.sh", "release", "wiki/page.md"],
                           cwd=sandbox, env=lock_env, check=True, capture_output=True)
            _run_hook(sandbox, cmd)
            head2 = _git(sandbox, "rev-parse", "HEAD")
            assert_true(f"{label}: commit resumes after lock release", head2 != head1)

            # 5. H3: wiki-lock list failure defers auto-commit and logs to hook.log.
            broken_lock = sandbox / "scripts" / "wiki-lock.sh"
            broken_lock.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
            broken_lock.chmod(0o755)
            (sandbox / "wiki" / "page.md").write_text("edit-with-broken-lock\n", encoding="utf-8")
            _run_hook(sandbox, cmd)
            assert_eq(f"{label}: broken wiki-lock defers auto-commit (H3)",
                      head2, _git(sandbox, "rev-parse", "HEAD"))
            hook_log = sandbox / ".vault-meta" / "hook.log"
            assert_true(f"{label}: broken wiki-lock logs to .vault-meta/hook.log",
                        hook_log.is_file() and "wiki-lock list failed" in hook_log.read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(sandbox, ignore_errors=True)


def main():
    print("=== test_hooks_schema.py ===")
    cfg = test_claude_shape()
    test_event_names_known(cfg)
    test_hook_types_valid(cfg)
    test_no_prompt_hook_on_command_only_events(cfg)
    test_session_start_matchers(cfg)
    test_command_hooks_parse_as_shell(cfg)
    test_hot_cache_restore_present(cfg)
    cursor_cfg = test_cursor_hooks_are_commands_only()
    test_session_start_parity(cfg, cursor_cfg)
    test_auto_commit_single_sourced(cfg, cursor_cfg)
    test_auto_commit_behavior(cfg, cursor_cfg)
    print("\nAll hook schema tests passed.")


if __name__ == "__main__":
    main()
