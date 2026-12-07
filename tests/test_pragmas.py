"""Pragmas: collected from tokens (unknown ones included), exact text, next/scope links,
node views, weaving, and formatting that keeps pragma text."""
import pytest

from artisan import Ast, StateError, WeaveError
from conftest import first, all_of


CODE = """
#pragma once_in_a_while file level
void f(int *a, int *b, int n) {
  #pragma omp parallel for
  #pragma GCC ivdep
  for (int i = 0; i < n; i++) {
    #pragma HLS PIPELINE II=1
    a[i] = b[i];
  }
  {
    #pragma HLS bare_block
    n++;
  }
  #pragma HLS INLINE off
}
struct S {
  #pragma pack_member
  int x;
};
// #pragma in a comment is not a pragma
const char *s = "#pragma in a string";
#pragma at_the_end_of_the_file
"""


@pytest.fixture
def ast(project):
    project({"p.cpp": CODE})
    return Ast("p.cpp")


def by_word(ast, word):
    ps = [p for p in ast.pragmas if word in p.words]
    assert len(ps) == 1, f"pragma with {word!r}: {ps}"
    return ps[0]


def test_all_pragmas_are_collected(ast):
    texts = [p.text for p in ast.pragmas]
    assert texts == ["#pragma once_in_a_while file level", "#pragma omp parallel for",
                     "#pragma GCC ivdep", "#pragma HLS PIPELINE II=1", "#pragma HLS bare_block",
                     "#pragma HLS INLINE off", "#pragma pack_member", "#pragma at_the_end_of_the_file"]


def test_words_and_lines(ast):
    p = by_word(ast, "PIPELINE")
    assert p.words == ["HLS", "PIPELINE", "II", "=", "1"]
    assert p.line == 6 and p.srcname == "p.cpp"
    assert "PIPELINE" in repr(p)


def test_next_and_scope(ast):
    loop = first(ast, "ForStmt")
    f = first(ast, "FunctionDecl")
    omp, ivdep = by_word(ast, "omp"), by_word(ast, "ivdep")
    assert omp.next is loop and ivdep.next is loop         # consecutive pragmas share next
    assert omp.scope is f
    pipe = by_word(ast, "PIPELINE")
    assert pipe.scope is loop and pipe.next.unparse() == "a[i] = b[i];"
    bare = by_word(ast, "bare_block")
    assert bare.scope.entity == "CompoundStmt" and bare.scope.parent is f.body
    inline = by_word(ast, "INLINE")
    assert inline.scope is f and inline.next is None       # nothing follows in the block
    member = by_word(ast, "pack_member")
    assert member.scope.entity == "StructDecl" and member.next.entity == "FieldDecl"
    top = by_word(ast, "once_in_a_while")
    assert top.scope is ast.module and top.next is f
    end = by_word(ast, "at_the_end_of_the_file")
    assert end.scope is ast.module and end.next is None


def test_node_views(ast):
    loop = first(ast, "ForStmt")
    f = first(ast, "FunctionDecl")
    assert [p.words[0] for p in loop.pragmas] == ["omp", "GCC"]
    assert [p.text for p in loop.inner_pragmas] == ["#pragma HLS PIPELINE II=1"]
    assert {p.words[0] for p in f.inner_pragmas} == {"omp", "GCC", "HLS"}
    assert [p.words[0] for p in ast.module.inner_pragmas] == ["once_in_a_while", "at_the_end_of_the_file"]
    assert [p.words[0] for p in f.pragmas] == ["once_in_a_while"]


def test_pragmas_in_comments_and_strings_are_ignored(ast):
    assert not any("comment" in p.text or "string" in p.text for p in ast.pragmas)


def test_continuation_lines(project):
    project({"c.cpp": "void f() {\n  #pragma HLS INTERFACE \\\n      port=a\n  int x = 0;\n}\n"})
    [p] = Ast("c.cpp").pragmas
    assert p.text == "#pragma HLS INTERFACE \\\n      port=a"
    assert p.words == ["HLS", "INTERFACE", "port", "=", "a"]
    assert p.next.unparse() == "int x = 0;"


def test_known_loop_pragmas_still_point_at_the_loop(project):
    # Clang wraps the loop in an AttributedStmt for '#pragma unroll'
    project({"u.cpp": "void f(int n) {\n#pragma unroll 4\n  for (int i = 0; i < n; i++) {}\n}\n"})
    ast = Ast("u.cpp")
    loop = first(ast, "ForStmt")
    assert [p.text for p in loop.pragmas] == ["#pragma unroll 4"]


def test_clone_keeps_pragma_text(ast):
    with ast.clone() as w:
        assert "#pragma HLS PIPELINE II=1" in w.unparse()      # not 'II = 1'
        assert [p.text for p in w.pragmas] == [p.text for p in ast.pragmas]
        first(w, "ForStmt").weave("before", "int  t = 0;")
        w.commit()
        assert "#pragma HLS PIPELINE II=1" in w.unparse()


def test_weave_pragmas(ast):
    with ast.clone() as w:
        by_word(w, "PIPELINE").weave("replace", "#pragma HLS PIPELINE II=2")
        by_word(w, "ivdep").weave("replace", "")
        by_word(w, "INLINE").weave("before", "#pragma HLS new\n")
        by_word(w, "omp").weave("after", "\n#pragma extra")
        w.commit()
        texts = [p.text for p in w.pragmas]
        assert "#pragma HLS PIPELINE II=2" in texts and "#pragma GCC ivdep" not in texts
        assert texts.index("#pragma HLS new") == texts.index("#pragma HLS INLINE off") - 1
        assert "#pragma extra" in texts
        loop = first(w, "ForStmt")
        assert [p.text for p in loop.pragmas] == ["#pragma omp parallel for", "#pragma extra"]


def test_weave_pragma_errors(ast):
    p = ast.pragmas[0]
    with pytest.raises(WeaveError, match="read-only"):
        p.weave("replace", "")
    with ast.clone() as w:
        p = by_word(w, "PIPELINE")
        with pytest.raises(WeaveError, match="not valid for a pragma"):
            p.weave("begin", "x")
        p.weave("replace", "#pragma a")
        with pytest.raises(WeaveError):
            p.weave("replace", "#pragma b")
        w.commit()
        with pytest.raises(StateError, match="stale"):
            p.weave("before", "x")


def test_new_pragmas_are_woven_as_code(ast):
    with ast.clone() as w:
        first(w, "ForStmt").weave("begin", "\n#pragma HLS UNROLL factor=2\n")
        w.commit()
        loop = first(w, "ForStmt")
        assert "#pragma HLS UNROLL factor=2" in [p.text for p in loop.inner_pragmas]
