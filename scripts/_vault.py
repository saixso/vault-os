"""Shared vault-root and plugin-root resolution for vault-os Python scripts.

When vault-os is installed from a marketplace plugin cache, script-relative `..`
points at the plugin cache, not the user's vault. Keep the two distinct:

  - plugin_root(__file__)        -> plugin directory (bundled templates, sibling scripts)
  - resolve_vault_root(__file__) -> user's vault root:
        1. $VAULT_OS_VAULT_ROOT (explicit override)
        2. $PWD when it looks like a vault (wiki/, .obsidian/, or .vault-meta/)
        3. plugin_root(__file__) (legacy in-vault checkout)
"""
import os
from pathlib import Path

VAULT_MARKERS = ("wiki", ".obsidian", ".vault-meta")


def plugin_root(script_file: str | Path) -> Path:
    return Path(script_file).resolve().parent.parent


def resolve_vault_root(script_file: str | Path) -> Path:
    env_root = os.environ.get("VAULT_OS_VAULT_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    cwd = Path.cwd()
    if any((cwd / marker).is_dir() for marker in VAULT_MARKERS):
        return cwd.resolve()
    return plugin_root(script_file)
