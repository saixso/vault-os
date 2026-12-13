#!/usr/bin/env python3
"""test_bets_reachability.py — hermetic guard for dead bets scoring code.

bets.py used to score each bet with an ordered rule table (off-track, drifting,
stalled), delivery, and KPI hit/partial/missed. Status is now whatever the user
wrote, but the rule helpers and the threshold flags that fed them
(--blocker-days, --stale-days, --warn-days) were left behind. Nothing reachable
from main calls those helpers, and nothing reachable reads the flag values.

Checks, all static (the file is parsed, not imported):
  1. Every module-level function is reachable from main. A function counts only
     when a reachable function calls it, or when a reachable function reads a
     global whose value points at it. A table that nothing reads does not keep
     its handlers alive.
  2. Every module-level assign, class, and import is read by that same set.
  3. Every field of a class that is constructed by reachable code is loaded as
     an attribute by reachable code. Storing it with setattr is not a read.
  4. Every argparse dest is loaded as an attribute of the parse_args result
     (args.dest) in reachable code. getattr(args, "dest") that only fills an
     unused config object does not count.
  5. The live score path (score_bet, follow_ups, cmd_score) stays reachable, so
     a broken walk cannot pass by marking nothing.

Pure stdlib. No network.

Usage:
  python3 tests/test_bets_reachability.py
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BETS_PY = ROOT / "scripts" / "bets.py"
LIVE_SCORE = ("score_bet", "follow_ups", "cmd_score")


class Fail(SystemExit):
    pass


class Scan(ast.NodeVisitor):
    """Name loads and calls, not descending into nested functions or classes."""

    def __init__(self):
        self.loaded = set()
        self.called = set()

    def visit_FunctionDef(self, node):
        return

    def visit_AsyncFunctionDef(self, node):
        return

    def visit_ClassDef(self, node):
        return

    def visit_Lambda(self, node):
        self.visit(node.body)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit(node.value)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load):
            self.loaded.add(node.id)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            self.called.add(node.func.id)
        self.generic_visit(node)


def _scan_parts(decorators, args, body):
    vis = Scan()
    for dec in decorators:
        vis.visit(dec)
    for default in list(args.defaults) + [d for d in args.kw_defaults if d is not None]:
        vis.visit(default)
    for stmt in body:
        vis.visit(stmt)
    return vis.loaded, vis.called


def _nested_functions(fn_node):
    found = {}

    class Collect(ast.NodeVisitor):
        def visit_FunctionDef(self, node):
            if node is fn_node:
                for stmt in node.body:
                    self.visit(stmt)
                return
            found[node.name] = node

        def visit_AsyncFunctionDef(self, node):
            if node is fn_node:
                for stmt in node.body:
                    self.visit(stmt)
                return
            found[node.name] = node

        def visit_ClassDef(self, node):
            return

    Collect().visit(fn_node)
    return found


def function_refs(fn_node):
    """Names and calls used if this function runs, including nested helpers it calls."""
    nested = _nested_functions(fn_node)
    loaded, called = _scan_parts(fn_node.decorator_list, fn_node.args, fn_node.body)
    pending = [name for name in nested if name in loaded or name in called]
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen or name not in nested:
            continue
        seen.add(name)
        node = nested[name]
        nested.update(_nested_functions(node))
        n_loaded, n_called = _scan_parts(node.decorator_list, node.args, node.body)
        loaded |= n_loaded
        called |= n_called
        for n in n_loaded | n_called:
            if n in nested and n not in seen:
                pending.append(n)
    return loaded, called


def _module_index(tree):
    functions, classes, assignments, imports = {}, {}, {}, set()
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[stmt.name] = stmt
        elif isinstance(stmt, ast.ClassDef):
            classes[stmt.name] = stmt
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    assignments[target.id] = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            assignments[stmt.target.id] = stmt.value
        elif isinstance(stmt, ast.Import):
            for alias in stmt.names:
                imports.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.module == "__future__":
                continue
            for alias in stmt.names:
                imports.add(alias.asname or alias.name)
    return functions, classes, assignments, imports


def _entry_points(tree):
    entries = set()
    for stmt in tree.body:
        if not isinstance(stmt, ast.If):
            continue
        test = stmt.test
        if not (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "__name__"):
            continue
        for node in ast.walk(stmt):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                entries.add(node.func.id)
    return entries


def _touch(node, functions, classes, assignments, imports, reachable, queued, referenced, queue):
    if node is None:
        return
    vis = Scan()
    vis.visit(node)
    for found in vis.loaded | vis.called:
        _note(found, functions, classes, assignments, imports, reachable, queued, referenced, queue)


def _touch_class(name, functions, classes, assignments, imports, reachable, queued, referenced, queue):
    """Decorators, bases, and field defaults. Method bodies stay out of this walk."""
    cls = classes[name]
    for dec in cls.decorator_list:
        _touch(dec, functions, classes, assignments, imports, reachable, queued, referenced, queue)
    for base in cls.bases:
        _touch(base, functions, classes, assignments, imports, reachable, queued, referenced, queue)
    for stmt in cls.body:
        if isinstance(stmt, ast.AnnAssign):
            _touch(stmt.value, functions, classes, assignments, imports, reachable, queued, referenced, queue)
        elif isinstance(stmt, ast.Assign):
            _touch(stmt.value, functions, classes, assignments, imports, reachable, queued, referenced, queue)


def _note(name, functions, classes, assignments, imports, reachable, queued, referenced, queue):
    if name in functions and name not in reachable and name not in queued:
        queued.add(name)
        queue.append(name)
    if name in classes and name not in referenced:
        referenced.add(name)
        _touch_class(name, functions, classes, assignments, imports, reachable, queued, referenced, queue)
    if name in assignments and name not in referenced:
        referenced.add(name)
        _touch(assignments[name], functions, classes, assignments, imports, reachable, queued, referenced, queue)
    if name in imports:
        referenced.add(name)


def reachable_from_main(tree):
    functions, classes, assignments, imports = _module_index(tree)
    entries = _entry_points(tree)
    if "main" not in entries:
        raise Fail("FAIL could not find main() as the __main__ entry of scripts/bets.py")
    reachable, queued, referenced = set(), set(entries), set()
    queue = list(entries)
    while queue:
        name = queue.pop()
        if name in reachable or name not in functions:
            continue
        reachable.add(name)
        loaded, called = function_refs(functions[name])
        for found in loaded | called:
            _note(found, functions, classes, assignments, imports, reachable, queued, referenced, queue)
    return functions, classes, assignments, imports, reachable, referenced


def _class_fields(node):
    fields = []
    for stmt in node.body:
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            fields.append(stmt.target.id)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    fields.append(target.id)
    return fields


def _loaded_attrs(nodes):
    attrs = set()
    for node in nodes:
        for child in ast.walk(node):
            if isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Load):
                attrs.add(child.attr)
    return attrs


def _const_strings(node, env):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Name) and isinstance(env.get(node.id), str):
        return [env[node.id]]
    if isinstance(node, (ast.List, ast.Tuple)):
        out = []
        for elt in node.elts:
            part = _const_strings(elt, env)
            if part is None:
                return None
            out.extend(part)
        return out
    return None


def _dest_for(option, explicit):
    if explicit:
        return explicit
    if option.startswith("--"):
        return option[2:].replace("-", "_")
    if option.startswith("-"):
        return option[1:].replace("-", "_")
    return option


def _record_add_argument(node, env, found, unresolved):
    func = node.func
    fname = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else "")
    if fname != "add_argument" or not node.args:
        return
    options = _const_strings(node.args[0], env)
    if not options:
        unresolved.add(node.lineno)
        return
    explicit = None
    for kw in node.keywords:
        if kw.arg != "dest":
            continue
        got = _const_strings(kw.value, env)
        if not got or len(got) != 1:
            unresolved.add(node.lineno)
            return
        explicit = got[0]
    for option in options:
        dest = _dest_for(option, explicit)
        found.setdefault(dest, set()).add(option)


def _walk_flag_stmt(stmt, env, found, unresolved):
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return
    if isinstance(stmt, ast.For):
        seq = _const_strings(stmt.iter, env) if isinstance(stmt.target, ast.Name) else None
        if seq:
            for item in seq:
                child = dict(env)
                child[stmt.target.id] = item
                for sub in stmt.body:
                    _walk_flag_stmt(sub, child, found, unresolved)
            return
        for sub in stmt.body:
            _walk_flag_stmt(sub, env, found, unresolved)
        return
    if isinstance(stmt, ast.If):
        for sub in stmt.body + stmt.orelse:
            _walk_flag_stmt(sub, env, found, unresolved)
        return
    if isinstance(stmt, (ast.With, ast.AsyncWith, ast.While)):
        for sub in stmt.body:
            _walk_flag_stmt(sub, env, found, unresolved)
        return
    if isinstance(stmt, ast.Try):
        for sub in list(stmt.body) + list(stmt.orelse) + list(stmt.finalbody):
            _walk_flag_stmt(sub, env, found, unresolved)
        for handler in stmt.handlers:
            for sub in handler.body:
                _walk_flag_stmt(sub, env, found, unresolved)
        return
    for node in ast.walk(stmt):
        if isinstance(node, ast.Call):
            _record_add_argument(node, env, found, unresolved)


def _flags_in(fn_node):
    found, unresolved = {}, set()
    for stmt in fn_node.body:
        _walk_flag_stmt(stmt, {}, found, unresolved)
    return found, unresolved


def _parse_args_names(fn_node):
    names = set()
    for node in ast.walk(fn_node):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        func = node.value.func
        fname = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else "")
        if fname != "parse_args":
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                names.add(target.id)
    return names


def _flag_reads(fn_node, namespaces):
    reads = set()
    if not namespaces:
        return reads
    for node in ast.walk(fn_node):
        if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Load):
            continue
        if isinstance(node.value, ast.Name) and node.value.id in namespaces:
            reads.add(node.attr)
    return reads


def _fmt(names):
    return ", ".join(names)


def analyze(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    functions, classes, assignments, imports, reachable, referenced = reachable_from_main(tree)
    unreachable = [f"{name}:{functions[name].lineno}" for name in sorted(set(functions) - reachable)]
    unreferenced = sorted(
        (set(assignments) - referenced)
        | (set(classes) - referenced)
        | (imports - referenced)
    )
    missing_live = [name for name in LIVE_SCORE if name not in reachable]

    attrs = _loaded_attrs([functions[name] for name in reachable] + [classes[name] for name in classes if name in referenced])
    unread_fields = []
    for name in sorted(set(classes) & referenced):
        for field in _class_fields(classes[name]):
            if field not in attrs:
                unread_fields.append(f"{name}.{field}")

    flags, unresolved = {}, set()
    reads = set()
    for name in sorted(reachable):
        found, bad = _flags_in(functions[name])
        unresolved |= bad
        for dest, options in found.items():
            flags.setdefault(dest, set()).update(options)
        reads |= _flag_reads(functions[name], _parse_args_names(functions[name]))
    orphaned = []
    for dest in sorted(flags):
        if dest not in reads:
            shown = ", ".join(sorted(flags[dest]))
            orphaned.append(f"{dest} ({shown})")
    unresolved_at = [str(n) for n in sorted(unresolved)]
    return unreachable, unreferenced, unread_fields, orphaned, unresolved_at, missing_live


def test_bets_py_reachability():
    unreachable, unreferenced, unread_fields, orphaned, unresolved_at, missing_live = analyze(BETS_PY)
    failures = []

    def collect(label, problems):
        if problems:
            detail = _fmt(problems)
            print(f"FAIL {label}: {detail}")
            failures.append(f"{label}: {detail}")
        else:
            print(f"OK   {label}")

    collect("every function in scripts/bets.py is reachable from main", unreachable)
    collect("every symbol in scripts/bets.py is referenced by reachable code", unreferenced)
    collect("every field of a used bets.py class is read by reachable code", unread_fields)
    collect("every CLI flag in scripts/bets.py is read from parsed args", orphaned)
    collect("argparse destinations in scripts/bets.py resolve statically", unresolved_at)
    collect("score_bet, follow_ups, and cmd_score stay reachable from main", missing_live)
    return failures


def main():
    print("=== test_bets_reachability.py ===")
    failures = test_bets_py_reachability()
    if failures:
        raise Fail("FAIL bets.py reachability\n" + "\n".join(failures))
    print("\nAll bets reachability checks passed.")


if __name__ == "__main__":
    main()
