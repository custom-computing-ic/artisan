"""End-to-end checks for the workflow and execution examples."""
import shutil
import os
import socket
import subprocess
import sys

import pytest
from artisan import Action, Ast


def test_exec_with_report_returns_when_make_fails(example_project):
    project = example_project("workflow")
    (project / "artisan.make").write_text("all:\n\t@exit 23\n")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    code = (
        "from artisan import Ast; "
        f"status = Ast('main.cpp', parse=False).exec(report=lambda *args: None, addr='127.0.0.1', port={port}); "
        "assert status != 0"
    )
    subprocess.run([sys.executable, "-c", code], cwd=project, check=True, timeout=10)


def test_clone_commit_sync_and_execute_make(example_project, tmp_path):
    if not shutil.which("make"):
        pytest.skip("make is required for Ast.exec")
    project = example_project("workflow")
    original = (project / "main.cpp").read_text()
    ast = Ast("main.cpp", parse=False).clone(name=str(tmp_path / "clone"))
    ast.sources[0].module.instrument(Action.before, code="// workflow test\n")
    ast.sync(commit=True)
    assert "// workflow test" in (tmp_path / "clone" / "main.cpp").read_text()
    assert (project / "main.cpp").read_text() == original
    assert ast.exec() == 0
    ast.discard()
    assert not (tmp_path / "clone").exists()


def test_transformed_source_compiles_and_runs(example_project, tmp_path):
    compiler = os.environ.get("ARTISAN_CXX")
    if not compiler:
        pytest.skip("ARTISAN_CXX is required to compile the transformed example")
    example_project("intro/query")
    ast = Ast("main.cpp", parse=False).clone(name=str(tmp_path / "clone"))
    fn = ast.query("fn{FunctionDecl}", where=lambda fn: fn.name == "foo")[0].fn
    fn.instrument(Action.before, code="// transformed by test\n")
    ast.sync(commit=True)
    clone = tmp_path / "clone"
    (clone / "driver.cpp").write_text("int foo(int, int, int);\nint main() { return foo(2, 2, 2); }\n")
    binary = clone / "example"
    subprocess.run([compiler, str(clone / "main.cpp"), str(clone / "driver.cpp"),
                    "-o", str(binary)], check=True, capture_output=True, text=True)
    subprocess.run([str(binary)], check=True, capture_output=True, text=True)
