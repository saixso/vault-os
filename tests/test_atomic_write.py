#!/usr/bin/env python3
"""test_atomic_write.py — hermetic guard for atomic vault and state writes.

A direct ``write_text`` or ``open(..., "w")`` truncates the destination
before the new bytes are finished. A crash in that window leaves a blank
or half-written note, index, or cache. ``scripts/_atomic.py`` writes a
temp file in the destination directory and swaps it in with ``os.replace``.

Checks:
  1. The scanner flags ``write_text`` / ``write_bytes`` and ``open`` modes
     that start with ``w``, and ignores reads, appends, and ``os.open`` locks.
  2. Static AST guard over ``scripts/``: every ``*.py`` except
     ``scripts/_atomic.py`` must call ``atomic_write()`` instead.
  3. Behavioral: a successful write replaces the destination and leaves no
     temp file; a crash during the write or before ``os.replace`` leaves the
     previous file intact and removes the temp file.

Append-only logs (``open(..., "a")``, such as ``.vault-meta/hook.log``) are
not replace-in-place writes and stay as they are.

Pure stdlib. No network.

Usage:
  python3 tests/test_atomic_write.py
"""
import ast
import os
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
HELPER = SCRIPTS_DIR / "_atomic.py"
sys.path.insert(0, str(SCRIPTS_DIR))


class Fail(SystemExit):
    pass


def check(label, cond, fix_hint=""):
    if not cond:
        detail = f": {fix_hint}" if fix_hint else ""
        raise Fail(f"FAIL {label}{detail}")
    print(f"OK   {label}")


def _const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _call_kind(func):
    """Classify a call as a truncate-style writer, or None to ignore it.

    ``os.open`` is the low-level lock/create syscall (integer flags), not
    ``open(..., "w")``. ``Path.open`` takes the mode as its first argument;
    builtin ``open`` / ``io.open`` / ``os.fdopen`` take it as the second.
    """
    if isinstance(func, ast.Name) and func.id == "open":
        return "builtin_open"
    if not isinstance(func, ast.Attribute):
        return None
    owner = func.value.id if isinstance(func.value, ast.Name) else ""
    if func.attr in ("write_text", "write_bytes"):
        return func.attr
    if func.attr == "open" and owner == "os":
        return None
    if func.attr == "fdopen":
        return "builtin_open"
    if func.attr == "open" and owner == "io":
        return "builtin_open"
    if func.attr == "open":
        return "path_open"
    return None


def _mode_node(call, kind):
    if any(isinstance(arg, ast.Starred) for arg in call.args) or any(kw.arg is None for kw in call.keywords):
        return False
    for kw in call.keywords:
        if kw.arg == "mode":
            return kw.value
    if kind == "path_open":
        return call.args[0] if call.args else None
    if len(call.args) >= 2:
        return call.args[1]
    return None


def non_atomic_write_sites(tree):
    """Return ``(lineno, description)`` for direct non-atomic write calls."""
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        kind = _call_kind(node.func)
        if kind is None:
            continue
        if kind in ("write_text", "write_bytes"):
            hits.append((node.lineno, f"{kind}()"))
            continue
        mode_node = _mode_node(node, kind)
        if mode_node is None:
            continue
        if mode_node is False:
            hits.append((node.lineno, "open(..., <non-constant mode>)"))
            continue
        mode = _const_str(mode_node)
        if mode is None:
            hits.append((node.lineno, "open(..., <non-constant mode>)"))
        elif mode.startswith("w"):
            hits.append((node.lineno, f"open(..., {mode!r})"))
    hits.sort()
    return hits


def test_scanner_flags_direct_writes_and_ignores_appends_and_locks():
    bad = ast.parse(
        "\n".join([
            "from pathlib import Path",
            "p = Path('note.md')",
            "p.write_text('x')",
            "p.write_bytes(b'x')",
            "open('note.md', 'w', encoding='utf-8')",
            "open('note.md', 'wb')",
            "open('note.md', mode='w+')",
            "p.open('wt')",
            "open('note.md', mode)",
            "os.fdopen(3, 'w')",
        ])
    )
    assert_sites = [
        (3, "write_text()"),
        (4, "write_bytes()"),
        (5, "open(..., 'w')"),
        (6, "open(..., 'wb')"),
        (7, "open(..., 'w+')"),
        (8, "open(..., 'wt')"),
        (9, "open(..., <non-constant mode>)"),
        (10, "open(..., 'w')"),
    ]
    check(
        "scanner flags write_text, write_bytes, and open(..., 'w...')",
        non_atomic_write_sites(bad) == assert_sites,
        f"got {non_atomic_write_sites(bad)}",
    )

    safe = ast.parse(
        "\n".join([
            "import os, json, sys",
            "from pathlib import Path",
            "p = Path('note.md')",
            "os.open('lock', os.O_CREAT | os.O_WRONLY, 0o644)",
            "p.open('a', encoding='utf-8')",
            "open('note.md', encoding='utf-8')",
            "open('note.md')",
            "p.read_text()",
            "sys.stdout.write('hi')",
            "json.dump({}, sys.stdout)",
        ])
    )
    check(
        "scanner ignores reads, appends, stdout, and os.open locks",
        non_atomic_write_sites(safe) == [],
        f"got {non_atomic_write_sites(safe)}",
    )


def test_scripts_do_not_write_directly():
    offenders = []
    for py in sorted(SCRIPTS_DIR.rglob("*.py")):
        if py.name == "_atomic.py":
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for lineno, desc in non_atomic_write_sites(tree):
            offenders.append(f"{py.relative_to(ROOT)}:{lineno} {desc}")
    check(
        "no script writes with write_text or open(..., 'w')",
        not offenders,
        "use atomic_write() from scripts/_atomic.py instead of write_text or open(..., \"w\")\n  "
        + "\n  ".join(offenders),
    )


def test_helper_is_the_only_writer():
    check(
        "scripts/_atomic.py exists",
        HELPER.is_file(),
        "add scripts/_atomic.py defining atomic_write()",
    )
    tree = ast.parse(HELPER.read_text(encoding="utf-8"), filename=str(HELPER))
    names = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
    check(
        "atomic_write is defined in scripts/_atomic.py",
        "atomic_write" in names,
        "define atomic_write() in scripts/_atomic.py",
    )
    helper_hits = non_atomic_write_sites(tree)
    leaked = [f"{lineno} {desc}" for lineno, desc in helper_hits if desc.endswith("()")]
    check(
        "scripts/_atomic.py does not call write_text or write_bytes",
        not leaked,
        f"helper should own the write itself, found {leaked}",
    )
    check(
        "helper is the exempt open(..., 'w') implementation",
        any(desc == "open(..., 'w')" for _, desc in helper_hits),
        f"got {helper_hits}",
    )


def _umask():
    current = os.umask(0)
    os.umask(current)
    return current


def _leftovers(directory, keep):
    keep = {Path(p).resolve() for p in keep}
    return [p.name for p in Path(directory).iterdir() if p.resolve() not in keep]


def test_atomic_write_behavior():
    import _atomic

    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "note.md"
        dest.write_text("original\n", encoding="utf-8")

        _atomic.atomic_write(dest, "café — β\n")
        check(
            "atomic_write replaces the destination",
            dest.read_text(encoding="utf-8") == "café — β\n",
            dest.read_text(encoding="utf-8"),
        )
        check(
            "successful write leaves no temp file",
            _leftovers(tmp, [dest]) == [],
            str(_leftovers(tmp, [dest])),
        )
        mode = stat.S_IMODE(dest.stat().st_mode)
        expected = 0o666 & ~_umask()
        check(
            "replaced file mode follows the process umask",
            mode == expected,
            f"mode {mode:o}, expected {expected:o}",
        )
        secret = Path(tmp) / "mode.json"
        _atomic.atomic_write(secret, "{}\n", mode=0o600)
        secret_mode = stat.S_IMODE(secret.stat().st_mode)
        check(
            "mode=0o600 stays owner-only after umask",
            secret_mode == (0o600 & ~_umask()) and secret_mode & 0o077 == 0,
            f"mode {secret_mode:o}",
        )

        created = Path(tmp) / "new.md"
        _atomic.atomic_write(created, "")
        check("atomic_write creates a missing file", created.read_text(encoding="utf-8") == "", "")

        real_replace = _atomic.os.replace

        def spy(src, dst):
            src_path, dst_path = Path(src), Path(dst)
            check(
                "temp file is in the destination directory",
                src_path.parent.resolve() == dst_path.parent.resolve(),
                f"{src_path} -> {dst_path}",
            )
            check(
                "temp file holds the full payload before replace",
                src_path.read_text(encoding="utf-8") == "swapped\n",
                src_path.read_text(encoding="utf-8"),
            )
            return real_replace(src, dst)

        _atomic.os.replace = spy
        try:
            _atomic.atomic_write(dest, "swapped\n")
        finally:
            _atomic.os.replace = real_replace
        check(
            "spy replace landed the new contents",
            dest.read_text(encoding="utf-8") == "swapped\n",
            dest.read_text(encoding="utf-8"),
        )

        def boom(src, dst):
            raise OSError("interrupted before replace")

        _atomic.os.replace = boom
        try:
            try:
                _atomic.atomic_write(dest, "should-not-land\n")
                raise Fail("FAIL crash before replace: atomic_write swallowed the error")
            except OSError as exc:
                check(
                    "crash before replace propagates",
                    "interrupted before replace" in str(exc),
                    str(exc),
                )
        finally:
            _atomic.os.replace = real_replace
        check(
            "crash before replace leaves the previous file",
            dest.read_text(encoding="utf-8") == "swapped\n",
            dest.read_text(encoding="utf-8"),
        )
        check(
            "crash before replace removes the temp file",
            _leftovers(tmp, [dest, created, secret]) == [],
            str(_leftovers(tmp, [dest, created, secret])),
        )

        def interrupt(src, dst):
            raise KeyboardInterrupt()

        _atomic.os.replace = interrupt
        try:
            try:
                _atomic.atomic_write(dest, "nope\n")
                raise Fail("FAIL KeyboardInterrupt: atomic_write swallowed the interrupt")
            except KeyboardInterrupt:
                check("KeyboardInterrupt before replace propagates", True)
        finally:
            _atomic.os.replace = real_replace
        check(
            "KeyboardInterrupt leaves the previous file and no temp",
            dest.read_text(encoding="utf-8") == "swapped\n" and _leftovers(tmp, [dest, created, secret]) == [],
            f"text={dest.read_text(encoding='utf-8')!r} temps={_leftovers(tmp, [dest, created, secret])}",
        )

        real_fdopen = _atomic.os.fdopen

        def failing_fdopen(fd, mode="r", encoding=None):
            fh = real_fdopen(fd, mode, encoding=encoding)
            original = fh.write

            def partial(data):
                original(data[:1] if data else data)
                raise OSError("interrupted during write")

            fh.write = partial
            return fh

        _atomic.os.fdopen = failing_fdopen
        try:
            try:
                _atomic.atomic_write(dest, "partial-must-not-land\n")
                raise Fail("FAIL crash during write: atomic_write swallowed the error")
            except OSError as exc:
                check(
                    "crash during write propagates",
                    "interrupted during write" in str(exc),
                    str(exc),
                )
        finally:
            _atomic.os.fdopen = real_fdopen
        check(
            "crash during write leaves the previous file and no temp",
            dest.read_text(encoding="utf-8") == "swapped\n" and _leftovers(tmp, [dest, created, secret]) == [],
            f"text={dest.read_text(encoding='utf-8')!r} temps={_leftovers(tmp, [dest, created, secret])}",
        )

        target = Path(tmp) / "target.md"
        target.write_text("target\n", encoding="utf-8")
        link = Path(tmp) / "link.md"
        link.symlink_to(target.name)
        _atomic.atomic_write(link, "replaced\n")
        check(
            "atomic_write replaces a symlink instead of truncating its target",
            link.is_file() and not link.is_symlink()
            and link.read_text(encoding="utf-8") == "replaced\n"
            and target.read_text(encoding="utf-8") == "target\n",
            f"link_symlink={link.is_symlink()} target={target.read_text(encoding='utf-8')!r}",
        )

        folder = Path(tmp) / "adir"
        folder.mkdir()
        (folder / "child.txt").write_text("keep\n", encoding="utf-8")
        try:
            _atomic.atomic_write(folder, "nope")
            raise Fail("FAIL atomic_write overwrote a directory")
        except OSError:
            check("refusing to replace a directory propagates", True)
        check(
            "a failed directory replace leaves the directory in place",
            (folder / "child.txt").read_text(encoding="utf-8") == "keep\n",
            "child missing",
        )
        check(
            "a failed directory replace leaves no temp file",
            _leftovers(tmp, [dest, created, secret, target, link, folder]) == [],
            str(_leftovers(tmp, [dest, created, secret, target, link, folder])),
        )

        missing = Path(tmp) / "missing-dir" / "note.md"
        try:
            _atomic.atomic_write(missing, "x")
            raise Fail("FAIL atomic_write created a missing parent directory")
        except FileNotFoundError:
            check("missing parent directory is not created", not missing.parent.exists())


def main():
    print("=== test_atomic_write.py ===")
    test_scanner_flags_direct_writes_and_ignores_appends_and_locks()
    test_scripts_do_not_write_directly()
    test_helper_is_the_only_writer()
    test_atomic_write_behavior()
    print("\nAll atomic-write tests passed.")


if __name__ == "__main__":
    main()
