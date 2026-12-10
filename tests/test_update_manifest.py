import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "template_content" / "docs" / "python" / "update_manifest.py"


def _run(tmp_path: Path) -> subprocess.CompletedProcess:
    (tmp_path / "pyproject.toml").write_text('[project]\nauthors = [{name = "alice"}]\nname = "clear-skies-b"\n')
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--pyproject_file=pyproject.toml", "--modules_location=/modules/"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )


def test_adds_module_sorted_and_fixes_url(tmp_path: Path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps([{"name": "clear-skies-c", "url": "/c/"}, {"name": "clear-skies-a", "url": "/a/"}]))
    assert _run(tmp_path).returncode == 0
    assert [entry["name"] for entry in json.loads(manifest.read_text())] == [
        "clear-skies-a",
        "clear-skies-b",
        "clear-skies-c",
    ]

    manifest.write_text(json.dumps([{"name": "clear-skies-b", "url": "/old/"}]))
    assert _run(tmp_path).returncode == 0
    assert json.loads(manifest.read_text()) == [{"name": "clear-skies-b", "url": "/modules/clear-skies-b/"}]


def test_missing_manifest_starts_new(tmp_path: Path):
    assert _run(tmp_path).returncode == 0
    assert json.loads((tmp_path / "manifest.json").read_text()) == [
        {"name": "clear-skies-b", "url": "/modules/clear-skies-b/"}
    ]


@pytest.mark.parametrize("content", ["{not json", '{"name": "x"}'])
def test_refuses_to_overwrite_bad_manifest(tmp_path: Path, content: str):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(content)
    assert _run(tmp_path).returncode == 1
    assert manifest.read_text() == content
