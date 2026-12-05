#!/usr/bin/env python3
"""test_manifests.py — hermetic parity tests for plugin manifests, versions, and skill catalog.

Guards against recurring release/metadata drift seen in git history:
  - 0f69e90: .claude-plugin/marketplace.json version left behind plugin.json
  - 127f27c: .cursor-plugin/*.json versions left behind .claude-plugin/*.json
  - 7eb3da7: marketplace.json versions & descriptions kept removed "teams" feature
  - 1bcdbcd / e108517: CITATION.cff version left at 2.6.0 after 2.7.0 release
  - 51aad5a: new skill (vault-map) added without listing it in AGENTS.md

Checks:
  1. All 4 plugin/marketplace JSON files parse as valid JSON.
  2. Every version field across all 4 JSON manifests, CITATION.cff, and the top
     released CHANGELOG.md heading agree on the exact same SemVer string.
  3. All manifest homepage/repository URLs point to saixso/vault-os, and no
     manifest description advertises the removed "teams" feature.
  4. Every skills/<dir>/SKILL.md has valid frontmatter (name == <dir>,
     non-empty description) and is listed in AGENTS.md.
  5. Every commands/<name>.md has valid frontmatter with non-empty description.

Pure stdlib; no network, no third-party dependencies.

Usage:
  python3 tests/test_manifests.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CLAUDE_PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
CLAUDE_MARKET = ROOT / ".claude-plugin" / "marketplace.json"
CURSOR_PLUGIN = ROOT / ".cursor-plugin" / "plugin.json"
CURSOR_MARKET = ROOT / ".cursor-plugin" / "marketplace.json"
CITATION = ROOT / "CITATION.cff"
CHANGELOG = ROOT / "CHANGELOG.md"
AGENTS_MD = ROOT / "AGENTS.md"
SKILLS_DIR = ROOT / "skills"
COMMANDS_DIR = ROOT / "commands"

EXPECTED_REPO_URL = "https://github.com/saixso/vault-os"
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
RELEASE_HEADING_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)
REMOVED_FEATURE_RE = re.compile(r"\bteams\b", re.IGNORECASE)


class Fail(SystemExit):
    pass


def check(label, cond, fix_hint=""):
    if not cond:
        detail = f": {fix_hint}" if fix_hint else ""
        raise Fail(f"FAIL {label}{detail}")
    print(f"OK   {label}")


def load_json(path: Path) -> dict:
    check(f"{path.relative_to(ROOT)} exists", path.is_file(), f"create {path.relative_to(ROOT)}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Fail(f"FAIL {path.relative_to(ROOT)} invalid JSON: {exc}")
    print(f"OK   {path.relative_to(ROOT)} valid JSON")
    return data


def parse_frontmatter_header(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    check(
        f"{path.relative_to(ROOT)} starts with YAML frontmatter",
        text.startswith("---\n"),
        f"add leading '---' YAML frontmatter to {path.relative_to(ROOT)}",
    )
    end = text.find("\n---", 4)
    check(
        f"{path.relative_to(ROOT)} closes YAML frontmatter",
        end != -1,
        f"add closing '---' to frontmatter in {path.relative_to(ROOT)}",
    )
    return text[4:end]


def fm_field(header: str, key: str) -> str:
    m = re.search(rf"^{re.escape(key)}:\s*(.*)$", header, re.MULTILINE)
    if not m:
        return ""
    val = m.group(1).strip()
    if val in (">", "|", ">-", "|-"):
        lines = header[m.end():].splitlines()
        collected = []
        for line in lines[1:]:
            if line.startswith((" ", "\t")):
                collected.append(line.strip())
            elif line.strip() == "":
                continue
            else:
                break
        return " ".join(collected).strip()
    return val.strip("'\"")


def test_version_parity():
    cp = load_json(CLAUDE_PLUGIN)
    cm = load_json(CLAUDE_MARKET)
    up = load_json(CURSOR_PLUGIN)
    um = load_json(CURSOR_MARKET)

    versions = {
        ".claude-plugin/plugin.json:version": cp.get("version"),
        ".claude-plugin/marketplace.json:metadata.version": cm.get("metadata", {}).get("version"),
        ".claude-plugin/marketplace.json:plugins[0].version": cm.get("plugins", [{}])[0].get("version"),
        ".cursor-plugin/plugin.json:version": up.get("version"),
        ".cursor-plugin/marketplace.json:metadata.version": um.get("metadata", {}).get("version"),
        ".cursor-plugin/marketplace.json:plugins[0].version": um.get("plugins", [{}])[0].get("version"),
    }

    cff_text = CITATION.read_text(encoding="utf-8")
    m_cff = re.search(r"^version:\s*['\"]?([^'\"\s]+)['\"]?", cff_text, re.MULTILINE)
    versions["CITATION.cff:version"] = m_cff.group(1) if m_cff else None

    cl_text = CHANGELOG.read_text(encoding="utf-8")
    m_cl = RELEASE_HEADING_RE.search(cl_text)
    versions["CHANGELOG.md:latest"] = m_cl.group(1) if m_cl else None

    for k, v in versions.items():
        check(
            f"{k} is SemVer",
            isinstance(v, str) and bool(SEMVER_RE.match(v)),
            f"got {v!r}; set to X.Y.Z",
        )

    distinct = sorted(set(versions.values()))
    if len(distinct) != 1:
        details = ", ".join(f"{k}={v}" for k, v in versions.items())
        raise Fail(
            f"FAIL version parity across release files: found {distinct} ({details}). "
            "Sync version across .claude-plugin/{plugin,marketplace}.json, "
            ".cursor-plugin/{plugin,marketplace}.json, CITATION.cff, and CHANGELOG.md."
        )
    print(f"OK   all 8 release version fields agree on {distinct[0]}")
    return cp, cm, up, um


def test_manifest_urls_and_copy(cp, cm, up, um):
    url_checks = [
        (".claude-plugin/plugin.json:homepage", cp.get("homepage")),
        (".claude-plugin/plugin.json:repository", cp.get("repository")),
        (".claude-plugin/marketplace.json:plugins[0].homepage", cm["plugins"][0].get("homepage")),
        (".claude-plugin/marketplace.json:plugins[0].repository", cm["plugins"][0].get("repository")),
        (".cursor-plugin/plugin.json:homepage", up.get("homepage")),
        (".cursor-plugin/plugin.json:repository", up.get("repository")),
        (".cursor-plugin/marketplace.json:plugins[0].homepage", um["plugins"][0].get("homepage")),
        (".cursor-plugin/marketplace.json:plugins[0].repository", um["plugins"][0].get("repository")),
    ]
    for label, url in url_checks:
        check(
            f"{label} points to saixso/vault-os",
            url == EXPECTED_REPO_URL,
            f"got {url!r}; set to {EXPECTED_REPO_URL!r}",
        )

    repo_slug = cm["plugins"][0].get("source", {}).get("repo")
    check(
        ".claude-plugin/marketplace.json source.repo is saixso/vault-os",
        repo_slug == "saixso/vault-os",
        f"got {repo_slug!r}; set to 'saixso/vault-os'",
    )

    descriptions = [
        (".claude-plugin/plugin.json:description", cp.get("description", "")),
        (".claude-plugin/marketplace.json:metadata.description", cm.get("metadata", {}).get("description", "")),
        (".claude-plugin/marketplace.json:plugins[0].description", cm["plugins"][0].get("description", "")),
        (".cursor-plugin/plugin.json:description", up.get("description", "")),
        (".cursor-plugin/marketplace.json:metadata.description", um.get("metadata", {}).get("description", "")),
        (".cursor-plugin/marketplace.json:plugins[0].description", um["plugins"][0].get("description", "")),
    ]
    for label, desc in descriptions:
        check(
            f"{label} does not advertise removed 'teams' feature",
            not REMOVED_FEATURE_RE.search(desc),
            f"remove 'teams' reference from {label} (teams-* skills were removed in v2.4.2)",
        )


def test_skills_and_agents_catalog():
    agents_text = AGENTS_MD.read_text(encoding="utf-8")
    skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
    check("skills/ contains at least one skill", len(skill_dirs) > 0)

    missing_from_agents = []
    for d in skill_dirs:
        skill_md = d / "SKILL.md"
        check(f"skills/{d.name}/SKILL.md exists", skill_md.is_file(), f"add {skill_md.relative_to(ROOT)}")
        header = parse_frontmatter_header(skill_md)
        name = fm_field(header, "name")
        desc = fm_field(header, "description")
        check(
            f"skills/{d.name}/SKILL.md name matches folder",
            name == d.name,
            f"got name={name!r}; set frontmatter name: {d.name}",
        )
        check(
            f"skills/{d.name}/SKILL.md has non-empty description",
            bool(desc),
            f"add a non-empty description: in skills/{d.name}/SKILL.md",
        )
        if f"`{d.name}`" not in agents_text:
            missing_from_agents.append(d.name)

    check(
        "every skill directory is cataloged in AGENTS.md",
        not missing_from_agents,
        f"add {', '.join(missing_from_agents)} to the skill tables in AGENTS.md",
    )


def test_commands_frontmatter():
    cmd_files = sorted(COMMANDS_DIR.glob("*.md"))
    check("commands/ contains at least one command", len(cmd_files) > 0)
    for cmd in cmd_files:
        header = parse_frontmatter_header(cmd)
        desc = fm_field(header, "description")
        check(
            f"commands/{cmd.name} has non-empty description",
            bool(desc),
            f"add frontmatter description: in commands/{cmd.name}",
        )


def main():
    print("=== test_manifests.py ===")
    cp, cm, up, um = test_version_parity()
    test_manifest_urls_and_copy(cp, cm, up, um)
    test_skills_and_agents_catalog()
    test_commands_frontmatter()
    print("\nAll manifest and catalog tests passed.")


if __name__ == "__main__":
    main()
