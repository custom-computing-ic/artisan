"""Tests for the Artisan changes needed by mecha-llm (begin/end on own braces,
several annotations at one position, parse errors raise, atomic commit)."""
import pytest

from artisan import Ast, Action, ParseError


SRC = """\
int f(int n)
{
    int s = 0;
    for (int i = 0; i < n; i++)
        if (i > 2) { s += i; }
    return s;
}
"""


@pytest.fixture
def ast(tmp_path, monkeypatch):
    (tmp_path / "k.cpp").write_text(SRC)
    monkeypatch.chdir(tmp_path)
    return Ast("k.cpp", preprocessor=0)


def loop(ast):
    return ast.query("l{ForStmt}")[0].l


def fn(ast):
    return ast.query("f{FunctionDecl}")[0].f


def test_begin_unbraced_loop_raises(ast):
    with pytest.raises(RuntimeError, match="no braced body"):
        loop(ast).instrument(Action.begin, code="// x\n")


def test_begin_end_use_own_braces(ast):
    f = fn(ast)
    f.instrument(Action.begin, code="\n// B\n")
    f.instrument(Action.end, code="\n// E\n")
    out = ast.unparse(changes=True)
    assert out.index("// B") < out.index("int s")
    assert out.index("// E") > out.index("return s")


def test_begin_on_compound_stmt(ast):
    body = fn(ast).body
    body.instrument(Action.begin, code="\n// B\n")
    assert "{\n// B" in ast.unparse(changes=True)


def test_several_annotations_same_position_in_call_order(ast):
    f = fn(ast)
    f.instrument(Action.begin, code="\n// one\n")
    f.instrument(Action.begin, code="// two\n")
    l = loop(ast)
    l.instrument(Action.before, code="// b1\n")
    l.instrument(Action.before, code="// b2\n")
    out = ast.unparse(changes=True)
    assert out.index("// one") < out.index("// two")
    assert out.index("// b1") < out.index("// b2") < out.index("for")


def test_replace_twice_still_raises(ast):
    l = loop(ast)
    l.instrument(Action.replace, code="s = 1;")
    with pytest.raises(RuntimeError):
        l.instrument(Action.replace, code="s = 2;")


def test_parse_error_raises(tmp_path, monkeypatch):
    (tmp_path / "bad.cpp").write_text("int f( { return 0; }\n")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ParseError) as e:
        Ast("bad.cpp", preprocessor=0)
    assert e.value.diagnostics and "bad.cpp" in str(e.value)


def test_commit_atomic_on_parse_error(ast):
    before = ast.unparse()
    ids = sorted(n.id for n in ast.sources[0].cnodes)
    loop(ast).instrument(Action.before, code="this is not C++;\n")
    with pytest.raises(ParseError):
        ast.commit()
    assert ast.unparse() == before
    assert sorted(n.id for n in ast.sources[0].cnodes) == ids
    assert ast.has_changes  # pending annotations kept
    ast.reset()
    loop(ast).instrument(Action.before, code="// ok\n")
    ast.commit()
    assert "// ok" in ast.unparse()
