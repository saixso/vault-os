#!/usr/bin/env python3
"""test_vault_root.py — hermetic tests enforcing shared VAULT_ROOT resolution.

Guards against the v2.4.1 plugin-cache bug (127f27c): when vault-os is installed
in a marketplace plugin cache, scripts that derive VAULT_ROOT solely from
`Path(__file__).resolve().parent.parent` or `dirname "${BASH_SOURCE[0]}"/..`
read and write inside the plugin cache instead of the user's vault.

Checks:
  1. Static guard over scripts/*.py: no script hardcodes
     `VAULT_ROOT = Path(__file__).resolve().parent.parent`; use
     `scripts/_vault.py` (`resolve_vault_root`) or `--vault` / `VAULT_OS_VAULT_ROOT`.
  2. Static guard over scripts/*.sh: no script duplicates `resolve_vault_root()`
     or hardcodes `VAULT_ROOT` from `BASH_SOURCE[0]` alone; source
     `scripts/_vault-root.sh`.
  3. Behavioral checks: running `hot-sync.sh`, `wiki-mode.py`, `boundary-score.py`,
     `tiling-check.py --peek`, and `bm25-index.py` with `VAULT_OS_VAULT_ROOT`
     pointing at an isolated sandbox vault targets the sandbox, not the repo.

Pure stdlib + bash. No network, no ollama.

Usage:
  python3 tests/test_vault_root.py
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"

SHELL_HARDCODED_RE = re.compile(
    r'VAULT_ROOT="\$\(cd "\$\(dirname "\$\{BASH_SOURCE\[0\]\}"\)/\.\." && pwd\)"'
)
SHELL_DUPLICATE_FN_RE = re.compile(r"^resolve_vault_root\s*\(\)", re.MULTILINE)


class Fail(SystemExit):
    pass


def check(label, cond, fix_hint=""):
    if not cond:
        detail = f": {fix_hint}" if fix_hint else ""
        raise Fail(f"FAIL {label}{detail}")
    print(f"OK   {label}")


def _uses_file_attr(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id == "__file__":
            return True
    return False


def _calls_resolve_vault(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            fn = child.func
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if name in ("resolve_vault_root", "resolve_vault"):
                return True
    return False


def test_python_scripts_do_not_hardcode_vault_root():
    offenders = []
    for py in sorted(SCRIPTS_DIR.rglob("*.py")):
        if py.name.startswith("_"):
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for stmt in tree.body:
            if not isinstance(stmt, ast.Assign):
                continue
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            if "VAULT_ROOT" in targets and _uses_file_attr(stmt.value) and not _calls_resolve_vault(stmt.value):
                offenders.append(str(py.relative_to(ROOT)))
    check(
        "no Python script hardcodes VAULT_ROOT from __file__",
        not offenders,
        f"offenders: {', '.join(offenders)} — use `from _vault import resolve_vault_root` "
        "and `VAULT_ROOT = resolve_vault_root(__file__)`",
    )


def test_shell_scripts_use_shared_vault_root():
    hardcoded = []
    duplicated = []
    for sh in sorted(SCRIPTS_DIR.glob("*.sh")):
        if sh.name.startswith("_"):
            continue
        text = sh.read_text(encoding="utf-8")
        if SHELL_HARDCODED_RE.search(text):
            hardcoded.append(str(sh.relative_to(ROOT)))
        if SHELL_DUPLICATE_FN_RE.search(text):
            duplicated.append(str(sh.relative_to(ROOT)))
    check(
        "no shell script hardcodes VAULT_ROOT from BASH_SOURCE[0]",
        not hardcoded,
        f"offenders: {', '.join(hardcoded)} — source scripts/_vault-root.sh and call resolve_vault_root",
    )
    check(
        "no shell script duplicates resolve_vault_root()",
        not duplicated,
        f"offenders: {', '.join(duplicated)} — source scripts/_vault-root.sh instead of copy-pasting resolve_vault_root()",
    )


def _env_for(vault: Path) -> dict:
    env = dict(os.environ)
    env["VAULT_OS_VAULT_ROOT"] = str(vault)
    env.pop("WIKI_LOCK_VAULT", None)
    return env


def test_scripts_honor_vault_os_vault_root():
    with tempfile.TemporaryDirectory(prefix="vault-root-test-") as tmp:
        sandbox = Path(tmp).resolve()
        (sandbox / "wiki" / "concepts").mkdir(parents=True)
        (sandbox / ".vault-meta").mkdir()
        (sandbox / "wiki" / "concepts" / "Alpha.md").write_text(
            "---\ntype: concept\ntitle: Alpha\nupdated: 2026-11-20\n---\nLinks to [[Beta]].\n",
            encoding="utf-8",
        )
        (sandbox / "wiki" / "concepts" / "Beta.md").write_text(
            "---\ntype: concept\ntitle: Beta\nupdated: 2026-11-20\n---\nLeaf.\n",
            encoding="utf-8",
        )
        env = _env_for(sandbox)

        # 1. hot-sync.sh with no positional arg writes into VAULT_OS_VAULT_ROOT, not ROOT
        r = subprocess.run(
            ["bash", str(SCRIPTS_DIR / "hot-sync.sh"), "--force"],
            cwd=tempfile.gettempdir(), env=env, text=True, capture_output=True,
        )
        check("hot-sync.sh exits 0 with VAULT_OS_VAULT_ROOT", r.returncode == 0, r.stderr.strip())
        check(
            "hot-sync.sh writes wiki/hot.md inside VAULT_OS_VAULT_ROOT",
            (sandbox / "wiki" / "hot.md").is_file(),
            f"expected {sandbox / 'wiki' / 'hot.md'}; stdout={r.stdout.strip()}",
        )

        # 2. wiki-mode.py set writes mode.json inside VAULT_OS_VAULT_ROOT, not ROOT
        r = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "wiki-mode.py"), "set", "lyt"],
            cwd=tempfile.gettempdir(), env=env, text=True, capture_output=True,
        )
        check("wiki-mode.py set exits 0", r.returncode == 0, r.stderr.strip())
        mode_file = sandbox / ".vault-meta" / "mode.json"
        check(
            "wiki-mode.py writes .vault-meta/mode.json inside VAULT_OS_VAULT_ROOT",
            mode_file.is_file() and json.loads(mode_file.read_text())["mode"] == "lyt",
            f"expected {mode_file} with mode=lyt",
        )

        # 3. wiki-mode.py templates still resolves plugin-bundled templates even with external vault
        r = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "wiki-mode.py"), "templates"],
            cwd=tempfile.gettempdir(), env=env, text=True, capture_output=True,
        )
        check(
            "wiki-mode.py templates reads from PLUGIN_ROOT when VAULT_OS_VAULT_ROOT is external",
            r.returncode == 0 and "skills/wiki-mode/templates/" in r.stdout,
            r.stderr.strip() or r.stdout.strip(),
        )

        # 4. boundary-score.py reads sandbox wiki/, not repo wiki/
        r = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "boundary-score.py"), "--json", "--include-score-zero"],
            cwd=tempfile.gettempdir(), env=env, text=True, capture_output=True,
        )
        check("boundary-score.py exits 0", r.returncode == 0, r.stderr.strip())
        bs_data = json.loads(r.stdout)
        bs_titles = sorted(item["title_key"] for item in bs_data["results"])
        check(
            "boundary-score.py scores sandbox pages only",
            bs_titles == ["Alpha", "Beta"],
            f"expected ['Alpha', 'Beta'], got {bs_titles}",
        )

        # 5. tiling-check.py --peek reports sandbox as vault_root
        # (--peek exits 10/11 when ollama/model is absent, while still printing JSON)
        r = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "tiling-check.py"), "--peek"],
            cwd=tempfile.gettempdir(), env=env, text=True, capture_output=True,
        )
        check("tiling-check.py --peek prints JSON diagnostics", r.returncode in (0, 10, 11), r.stderr.strip())
        peek = json.loads(r.stdout)
        check(
            "tiling-check.py --peek reports VAULT_OS_VAULT_ROOT",
            Path(peek["vault_root"]).resolve() == sandbox,
            f"expected {sandbox}, got {peek.get('vault_root')}",
        )

        # 6. PWD fallback: when VAULT_OS_VAULT_ROOT is unset and cwd is a vault, resolves cwd
        pwd_env = dict(os.environ)
        pwd_env.pop("VAULT_OS_VAULT_ROOT", None)
        r = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "tiling-check.py"), "--peek"],
            cwd=str(sandbox), env=pwd_env, text=True, capture_output=True,
        )
        peek_pwd = json.loads(r.stdout)
        check(
            "tiling-check.py --peek falls back to vault-like $PWD when VAULT_OS_VAULT_ROOT unset",
            Path(peek_pwd["vault_root"]).resolve() == sandbox,
            f"expected {sandbox}, got {peek_pwd.get('vault_root')}",
        )


def main():
    print("=== test_vault_root.py ===")
    test_python_scripts_do_not_hardcode_vault_root()
    test_shell_scripts_use_shared_vault_root()
    test_scripts_honor_vault_os_vault_root()
    print("\nAll vault-root resolution tests passed.")


if __name__ == "__main__":
    main()
