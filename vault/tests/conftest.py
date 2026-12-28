"""Tests may import the code under test, never use the real vault as cwd."""
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "00_System" / "Scripts"))


@pytest.fixture(scope="session")
def scratch():
    # Native Windows volume: packaged %TEMP% can reject atomic rename (650).
    base = Path(__file__).resolve().parents[1] / ".claude/tmp/pytest-vault"
    base.mkdir(parents=True, exist_ok=True)
    if base.resolve() != base:
        pytest.fail("Refusing redirected test scratch directory")
    with tempfile.TemporaryDirectory(dir=base) as folder:
        yield Path(folder)


@pytest.fixture(autouse=True)
def isolated_vault(scratch, monkeypatch):
    tmp_path = Path(tempfile.mkdtemp(dir=scratch))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".obsidian").mkdir()
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty.gitconfig"))
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(key, raising=False)
