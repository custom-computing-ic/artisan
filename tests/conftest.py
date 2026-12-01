from pathlib import Path
import shutil

import pytest


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def example_project(tmp_path, monkeypatch):
    """Copy an example project before parsing or transforming its sources."""
    def prepare(relative):
        project = tmp_path / "project"
        shutil.copytree(EXAMPLES / relative, project)
        monkeypatch.chdir(project)
        return project
    return prepare
