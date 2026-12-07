"""End-to-end checks for the workflow and execution examples."""
import os
import shutil
import subprocess

import pytest
from artisan import Ast


@pytest.mark.skipif(not shutil.which("make"), reason="make is required")
def test_exec_reports_a_failing_make(example_project):
    project = example_project("workflow")
    (project / "artisan.make").write_text("all:\n\t@exit 23\n")
    with Ast("main.cpp").clone() as w:
        r = w.exec(echo=False)
        assert r.returncode != 0 and not r.ok


@pytest.mark.skipif(not shutil.which("make"), reason="make is required")
def test_clone_commit_and_execute_make(example_project, tmp_path):
    project = example_project("workflow")
    original = (project / "main.cpp").read_text()
    w = Ast("main.cpp").clone(tmp_path / "clone")
    w.module.weave("before", "// workflow test\n")
    w.commit()
    assert "// workflow test" in (tmp_path / "clone" / "main.cpp").read_text()
    assert (project / "main.cpp").read_text() == original
    r = w.exec(echo=False)
    assert r.ok and "artisan.make" in r.output
    w.discard()
    assert not (tmp_path / "clone").exists()


@pytest.mark.skipif(not os.environ.get("ARTISAN_CXX"), reason="ARTISAN_CXX is required")
def test_transformed_source_compiles_and_runs(example_project):
    example_project("intro/query")
    with Ast("main.cpp").clone() as w:
        fn = w.query("fn{FunctionDecl}", where=lambda fn: fn.name == "foo")[0].fn
        fn.weave("before", "// transformed by test\n")
        w.commit()
        clone = w.workdir
        with open(os.path.join(clone, "driver.cpp"), "w") as f:
            f.write("int foo(int, int, int);\nint main() { return foo(2, 2, 2) < 0; }\n")
        binary = os.path.join(clone, "example")
        subprocess.run([os.environ["ARTISAN_CXX"], os.path.join(clone, "main.cpp"),
                        os.path.join(clone, "driver.cpp"), "-o", binary],
                       check=True, capture_output=True, text=True)
        subprocess.run([binary], check=True, capture_output=True, text=True)
