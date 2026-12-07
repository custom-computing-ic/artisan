"""Package surface, quiet output and process-wide side effects."""
import logging
import os

import pytest

import artisan
from artisan import Ast
from conftest import first


def test_public_names():
    for name in ["Ast", "Weave", "ParseError", "WeaveError", "StateError", "ExecResult", "verbose", "RSet"]:
        assert hasattr(artisan, name), name
    for gone in ["Action"]:
        assert not hasattr(artisan, gone)
    assert artisan.__version__ == "2.0"


def test_quiet_by_default(project, capsys, caplog):
    project({"m.cpp": "int f() { return 1; }\n"})
    with Ast("m.cpp").clone() as w:
        w.module.weave("before", "// x\n")
        w.commit()
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_verbose_logs_progress(project, caplog):
    project({"m.cpp": "int f() { return 1; }\n"})
    artisan.verbose()
    try:
        with caplog.at_level(logging.INFO, logger="artisan"):
            with Ast("m.cpp").clone() as w:
                w.module.weave("before", "// x\n")
                w.commit()
        messages = " ".join(r.getMessage() for r in caplog.records)
        assert "loading" in messages and "cloning" in messages and "committing" in messages
    finally:
        artisan.verbose(False)


def test_parsing_does_not_change_the_current_directory(project, monkeypatch):
    project({"m.cpp": '#include "k.h"\nint v = K;\n', "k.h": "#define K 1\n"})

    def no_chdir(path):
        raise AssertionError("os.chdir must not be called")
    monkeypatch.setattr(os, "chdir", no_chdir)
    ast = Ast("m.cpp")
    with ast.clone() as w:
        w.module.weave("after", "int w2 = K;\n")
        w.commit()


def test_parse_error_does_not_exit_the_process(project):
    project({"bad.cpp": "int f( {\n"})
    with pytest.raises(artisan.ParseError):
        Ast("bad.cpp")


def test_node_repr_and_help(project, capsys):
    project({"m.cpp": "int f() { return 1; }\n"})
    node = first(Ast("m.cpp"), "FunctionDecl")
    assert repr(node).startswith("<FunctionDecl ") and "m.cpp:1:5" in repr(node)
    node.help()
    assert "FunctionDecl" in capsys.readouterr().out
