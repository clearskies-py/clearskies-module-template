import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path

MIGRATION = Path(__file__).parent.parent / "migrations" / "update_pyproject_linter_tooling.py"
spec = importlib.util.spec_from_file_location("migration", MIGRATION)
assert spec and spec.loader
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def _dev(text: str) -> list[str]:
    return tomllib.loads(text)["dependency-groups"]["dev"]


def test_keeps_other_groups_with_dev_prefix():
    text = '[project]\nname = "x"\n\n[dependency-groups]\ndevtools = ["httpx"]\ndev = [\n    "mypy",\n]\n'
    result = tomllib.loads(migration.migrate_text(text))["dependency-groups"]
    assert result["devtools"] == ["httpx"]
    assert result["dev"] == ["mypy", *migration.REQUIRED_DEV_DEPENDENCIES]


def test_keeps_higher_or_custom_pins_and_raises_lower_ones():
    text = '[dependency-groups]\ndev = ["ruff>=99.0", "pytest==8.0.0", "ty>=0.0.1", "pre-commit"]\n'
    dev = _dev(migration.migrate_text(text))
    assert dev[:4] == ["ruff>=99.0", "pytest==8.0.0", "ty>=1.3.0", "pre-commit>=4.7.0"]
    assert dev[4:] == ["pytest-cov>=7.1.0"]


def test_adds_section_when_missing():
    dev = _dev(migration.migrate_text('[project]\nname = "x"'))
    assert dev == migration.REQUIRED_DEV_DEPENDENCIES


def test_up_to_date_file_is_untouched():
    text = (
        "[dependency-groups]\ndev = [  # tools\n"
        + "".join(f'  "{dep}",\n' for dep in migration.REQUIRED_DEV_DEPENDENCIES)
        + "]\n"
    )
    assert migration.migrate_text(text) == text


def test_check_mode_never_writes(tmp_path: Path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "x"\n')
    before = pyproject.read_text()
    result = subprocess.run(
        [sys.executable, str(MIGRATION), "--check", "--pyproject-file", str(pyproject)], capture_output=True
    )
    assert result.returncode == 1
    assert pyproject.read_text() == before


def test_required_list_matches_template():
    template = (Path(__file__).parent.parent / "template_content" / "pyproject.toml.jinja").read_text()
    template_dev = tomllib.loads(template.replace("{{", "").replace("}}", ""))["dependency-groups"]["dev"]
    for dep in migration.REQUIRED_DEV_DEPENDENCIES:
        assert dep in template_dev


def test_keeps_markers_and_include_groups():
    text = """[dependency-groups]\ndev = ['pytest; python_version < "3.13"', { include-group = "test" }]\ntest = ["httpx"]\n"""
    dev = _dev(migration.migrate_text(text))
    assert dev[:2] == ['pytest; python_version < "3.13"', {"include-group": "test"}]
    assert "ruff>=0.17.6" in dev


def test_equal_floors_are_up_to_date():
    text = (
        "[dependency-groups]\ndev = [" + ", ".join(f'"{dep}.0"' for dep in migration.REQUIRED_DEV_DEPENDENCIES) + "]\n"
    )
    assert migration.migrate_text(text) == text
