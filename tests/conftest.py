from pathlib import Path
import shutil
import textwrap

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


@pytest.fixture
def project(tmp_path, monkeypatch):
    """Writes {relative path: code} into a fresh project folder and enters it."""
    def make(files, name="project"):
        root = tmp_path / name
        for rel, code in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(code).lstrip("\n"))
        monkeypatch.chdir(root)
        return root
    return make


def first(ast_or_node, entity, where=None):
    """The first node of an entity (optionally filtered)."""
    rows = ast_or_node.query(f"n{{{entity}}}", where=where)
    assert len(rows) > 0, f"no {entity} found"
    return rows[0].n


def all_of(ast_or_node, entity, where=None):
    return [r.n for r in ast_or_node.query(f"n{{{entity}}}", where=where)]


def requires(tool):
    return pytest.mark.skipif(shutil.which(tool) is None, reason=f"{tool} is required")
