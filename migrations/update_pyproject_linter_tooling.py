#!/usr/bin/env python3
"""Update dependency-groups.dev linter/tooling dependencies in pyproject.toml."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # ty: ignore[import-not-found]


REQUIRED_DEV_DEPENDENCIES = [
    "pre-commit>=4.7.0",
    "pytest>=9.2.0",
    "pytest-cov>=7.1.0",
    "ruff>=0.17.6",
    "ty>=1.3.0",
]

# A bare name, optionally with a single ">=" floor. Anything else is a custom pin we leave alone.
_SIMPLE_REQUIREMENT = re.compile(r"\s*[A-Za-z0-9_.-]+\s*(?:>=\s*([0-9]+(?:\.[0-9]+)*))?\s*")


def _dependency_name(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9_.-]+)", requirement)
    if not match:
        return requirement.strip().lower()
    return match.group(1).lower().replace("_", "-")


def _version(text: str) -> tuple[int, ...]:
    parts = [int(part) for part in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _keep_existing(existing: str, required: str) -> bool:
    """Keep the user's entry unless it is a bare name or a lower ">=" floor than ours."""
    match = _SIMPLE_REQUIREMENT.fullmatch(existing)
    if not match:
        return True
    if match.group(1) is None:
        return False
    required_match = _SIMPLE_REQUIREMENT.fullmatch(required)
    assert required_match and required_match.group(1), required
    return _version(match.group(1)) >= _version(required_match.group(1))


def _merge_dependencies(existing: list[str | dict]) -> list[str | dict]:
    required = {_dependency_name(dep): dep for dep in REQUIRED_DEV_DEPENDENCIES}
    merged: list[str | dict] = []
    for dep in existing:
        if not isinstance(dep, str):  # e.g. { include-group = "test" }
            merged.append(dep)
            continue
        name = _dependency_name(dep)
        if name in required:
            merged.append(dep if _keep_existing(dep, required[name]) else required[name])
            del required[name]
        else:
            merged.append(dep)
    merged.extend(required.values())
    return merged


def _render_value(value: str | dict) -> str:
    # JSON strings are valid TOML basic strings, so quotes in markers stay escaped.
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{key} = {json.dumps(item)}" for key, item in value.items()) + " }"
    return json.dumps(value)


def _render_dev_block(dependencies: list[str | dict]) -> list[str]:
    block = ["dev = [\n"]
    block.extend([f"    {_render_value(dependency)},\n" for dependency in dependencies])
    block.append("]\n")
    return block


def _find_section_bounds(lines: list[str], section: str) -> tuple[int, int] | None:
    section_header = f"[{section}]"
    for index, line in enumerate(lines):
        if line.strip() == section_header:
            end_index = len(lines)
            for next_index in range(index + 1, len(lines)):
                if lines[next_index].lstrip().startswith("["):
                    end_index = next_index
                    break
            return index, end_index
    return None


def _find_dev_block(lines: list[str], start: int, end: int) -> tuple[int, int] | None:
    for index in range(start + 1, end):
        if re.match(r"\s*dev\s*=", lines[index]):
            rest = lines[index][lines[index].index("[") :]
            depth = rest.count("[") - rest.count("]")
            block_end = index
            while depth > 0 and block_end + 1 < end:
                block_end += 1
                depth += lines[block_end].count("[") - lines[block_end].count("]")
            return index, block_end
    return None


def migrate_text(original_text: str) -> str:
    """Return the pyproject text with the required dev dependencies merged in."""
    parsed = tomllib.loads(original_text)
    existing_dev = parsed.get("dependency-groups", {}).get("dev", [])
    if not isinstance(existing_dev, list):
        raise ValueError("[dependency-groups].dev must be a list")

    merged_dev = _merge_dependencies(existing_dev)
    if merged_dev == existing_dev:
        return original_text

    lines = original_text.splitlines(keepends=True)
    section_bounds = _find_section_bounds(lines, "dependency-groups")
    # shortcut: the dev block is re-rendered, so comments inside it are lost when it changes.
    replacement = _render_dev_block(merged_dev)

    if section_bounds is None:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] = lines[-1] + "\n"
        if lines and lines[-1].strip():
            lines.append("\n")
        lines.extend(["[dependency-groups]\n", *replacement])
    else:
        section_start, section_end = section_bounds
        dev_bounds = _find_dev_block(lines, section_start, section_end)
        if dev_bounds is None:
            insertion_index = section_end
            if insertion_index > section_start + 1 and lines[insertion_index - 1].strip():
                replacement = ["\n", *replacement]
            lines[insertion_index:insertion_index] = replacement
        else:
            dev_start, dev_end = dev_bounds
            lines[dev_start : dev_end + 1] = replacement

    updated_text = "".join(lines)
    tomllib.loads(updated_text)  # never write a file that no longer parses
    return updated_text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pyproject-file", default="pyproject.toml", help="Path to pyproject.toml")
    parser.add_argument("--check", action="store_true", help="Exit with code 1 if an update is needed")
    args = parser.parse_args()

    pyproject_file = Path(args.pyproject_file)
    if not pyproject_file.exists():
        print(f"Error: file does not exist: {pyproject_file}", file=sys.stderr)
        return 2

    original_text = pyproject_file.read_text()
    updated_text = migrate_text(original_text)
    changed = updated_text != original_text

    if args.check:
        if changed:
            print("pyproject.toml needs linter/tooling dependency migration")
            return 1
        print("pyproject.toml linter/tooling dependencies are up to date")
        return 0

    if changed:
        pyproject_file.write_text(updated_text)
        print(f"Updated {pyproject_file}")
    else:
        print(f"No changes needed for {pyproject_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
