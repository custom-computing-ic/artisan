"""Running clones: exec, environment, ExecResult, the trace file and the C++ runtime."""
import os
import subprocess
import sys

import pytest

from artisan import Ast, ExecResult, StateError
from artisan.execution import read_trace
from conftest import first, requires


MAKEFILE = """
all:
\t@echo "workdir=$(AST_WORKDIR)"
\t@echo "sources=$(AST_SOURCES)"
\t@echo "flags=$(AST_FLAGS)"
\t@echo "trace=$(ARTISAN_TRACE)"
\t@echo "extra=$(EXTRA)"

fail:
\t@echo failing
\t@exit 3
"""


@pytest.fixture
def ast(project):
    project({"main.cpp": "int main() { return N; }\n", "artisan.make": MAKEFILE})
    return Ast("main.cpp", flags=["-DN=0"], std="c++17")


def py(code):
    """A command that runs Python code (portable alternative to shell snippets)."""
    return [sys.executable, "-c", code]


# ------------------------------------------------------------ preconditions
def test_only_clones_run(ast):
    with pytest.raises(StateError, match="only clones"):
        ast.exec()


def test_pending_changes_block_exec(ast):
    with ast.clone() as w:
        w.module.weave("before", "// x\n")
        with pytest.raises(StateError, match="uncommitted"):
            w.exec(py("pass"))


def test_missing_makefile(project):
    project({"main.cpp": "int main() { return 0; }\n"})
    with Ast("main.cpp").clone() as w:
        with pytest.raises(FileNotFoundError, match="artisan.make"):
            w.exec()
        assert w.exec(py("print('fine')"), echo=False).output == "fine\n"


# ------------------------------------------------------------ make and environment
@requires("make")
def test_default_make_and_environment(ast, capsys):
    with ast.clone() as w:
        r = w.exec(env={"EXTRA": 7})
        assert isinstance(r, ExecResult) and r.ok and r.returncode == 0
        out = dict(line.split("=", 1) for line in r.output.splitlines())
        assert out["workdir"] == w.workdir
        assert out["sources"] == os.path.join(w.workdir, "main.cpp")
        assert out["flags"] == "-DN=0 -std=c++17"
        assert out["trace"] == os.path.join(w.workdir, ".artisan", "trace.jsonl")
        assert out["extra"] == "7"
    assert "workdir=" in capsys.readouterr().out     # echoed while running


@requires("make")
def test_nonzero_exit_and_quiet(ast, capsys):
    with ast.clone() as w:
        r = w.exec("make -f artisan.make fail", echo=False)
        assert r.returncode != 0 and not r.ok and "failing" in r.output
    assert capsys.readouterr().out == ""


def test_command_as_list_and_string(ast):
    with ast.clone() as w:
        assert w.exec(py("import os; print(os.getcwd())"), echo=False).output.strip() == w.workdir
        assert w.exec(f'"{sys.executable}" -c "print(1+1)"', echo=False).output == "2\n"


def test_stderr_is_captured(ast):
    with ast.clone() as w:
        r = w.exec(py("import sys; print('out'); sys.stderr.write('err\\n')"), echo=False)
        assert "out" in r.output and "err" in r.output


def test_timeout(ast):
    with ast.clone() as w:
        with pytest.raises(subprocess.TimeoutExpired):
            w.exec(py("import time; time.sleep(30)"), timeout=0.5, echo=False)


# ------------------------------------------------------------ trace
WRITE_TRACE = (
    "import json, os\n"
    "with open(os.environ['ARTISAN_TRACE'], 'a') as f:\n"
    "    f.write(json.dumps({'event': 'a', 'n': 1}) + '\\n')\n"
    "    f.write(json.dumps({'event': 'b', 'ms': 2.5}) + '\\n')\n"
)


def test_trace_events(ast):
    with ast.clone() as w:
        r = w.exec(py(WRITE_TRACE), echo=False)
        assert r.trace == [{"event": "a", "n": 1}, {"event": "b", "ms": 2.5}]
        assert "2 event" in repr(r)


def test_trace_is_reset_between_runs(ast):
    with ast.clone() as w:
        w.exec(py(WRITE_TRACE), echo=False)
        assert w.exec(py("pass"), echo=False).trace == []


def test_trace_survives_a_crash(ast):
    crash = WRITE_TRACE + (
        "    f.write('{\"event\": \"cut')\n"
        "    f.flush()\n"
        "os.abort()\n")
    with ast.clone() as w:
        r = w.exec(py(crash), echo=False)
        assert r.returncode != 0
        assert [e["event"] for e in r.trace] == ["a", "b"]


def test_read_trace_missing_file(tmp_path):
    assert read_trace(str(tmp_path / "none.jsonl")) == []


# ------------------------------------------------------------ C++ runtime
RUNTIME_MAKE = """
run: app
\t./app

app: main.cpp
\t"$(ARTISAN_CXX)" -std=c++11 -O1 $(ARTISAN_CXXFLAGS) -o app $(AST_SOURCES)
"""


@requires("make")
@pytest.mark.skipif(not os.environ.get("ARTISAN_CXX"), reason="ARTISAN_CXX is required")
def test_cpp_runtime_trace_timer_and_mem(project):
    project({
        "main.cpp": """
            #include <cstdio>
            int main() {
              int total = 0;
              int data[10];
              for (int i = 0; i < 10; i++) {
                data[i] = i;
                total += i;
              }
              return total == 45 ? 0 : 1;
            }
        """,
        "artisan.make": RUNTIME_MAKE,
    })
    with Ast("main.cpp").clone() as w:
        w.module.weave("before", "#include <artisan>\n")
        loop = first(w, "ForStmt")
        loop.weave("before", '{ int count = 0; artisan::Timer t([](double ms) { '
                             'artisan::trace("time", {{"ms", ms}}); });\n')
        loop.weave("begin", "count++;\n")
        loop.weave("after", '\nartisan::Mem::reg(data, sizeof(data));\n'
                            'artisan::trace("loop", {{"count", count}, {"bytes", (long)artisan::Mem::size(data)}, '
                            '{"name", "a \\"quoted\\" name"}, {"hot", true}}); }\n')
        w.commit()
        r = w.exec(echo=False)
        assert r.ok, r.output
        events = {e["event"]: e for e in r.trace}
        assert events["loop"] == {"event": "loop", "count": 10, "bytes": 40,
                                  "name": 'a "quoted" name', "hot": True}
        assert events["time"]["ms"] >= 0
        assert [e["event"] for e in r.trace] == ["loop", "time"]   # the timer fires at block end


@pytest.mark.skipif(not os.environ.get("ARTISAN_CXX"), reason="ARTISAN_CXX is required")
def test_cpp_runtime_without_trace_file_is_a_noop(tmp_path):
    header = os.path.join(os.path.dirname(__import__("artisan").__file__), "assets", "cpp", "include")
    src = tmp_path / "t.cpp"
    src.write_text('#include <artisan>\nint main() { artisan::trace("x", {{"a", 1}}); return 0; }\n')
    flags = os.environ.get("ARTISAN_CXXFLAGS", "")
    subprocess.run(f'"{os.environ["ARTISAN_CXX"]}" -std=c++11 -Wall -Werror -I "{header}" {flags} '
                   f'-o "{tmp_path}/t" "{src}"', shell=True, check=True)
    env = {k: v for k, v in os.environ.items() if k != "ARTISAN_TRACE"}
    assert subprocess.run([str(tmp_path / "t")], env=env).returncode == 0
