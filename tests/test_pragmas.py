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


# ---------------------------------------------------------------- pragma IDs

def test_pragma_ids(ast):
    m = ast.module.id
    assert [p.id for p in ast.pragmas] == [f"p{k}@{m}" for k in range(8)]
    p = by_word(ast, "PIPELINE")
    assert ast[p.id] is p
    assert p.id in repr(p)


def test_pragma_ids_are_counted_per_source(project):
    project({"a.cpp": "#pragma a0\n#pragma a1\nint x;\n", "b.cpp": "#pragma b0\nint y;\n"})
    ast = Ast(["a.cpp", "b.cpp"])
    a, b = ast.sources["a.cpp"].module.id, ast.sources["b.cpp"].module.id
    assert a != b
    assert [p.id for p in ast.pragmas] == [f"p0@{a}", f"p1@{a}", f"p0@{b}"]
    assert ast[f"p0@{b}"].words == ["b0"]


@pytest.mark.parametrize("bad", ["p8@0", "p0@999", "p0", "x0@0", "p-1@0"])
def test_unknown_pragma_id(ast, bad):
    with pytest.raises(KeyError):
        ast[bad]


def test_pragma_ids_are_reproducible_after_commit(ast):
    with ast.clone(keep=True) as w:
        by_word(w, "ivdep").weave("replace", "")
        w.commit()
        ids = [(p.id, p.text) for p in w.pragmas]
        assert [i for i, _ in ids] == [f"p{k}@{w.module.id}" for k in range(7)]
        assert w["p2@%d" % w.module.id].text == "#pragma HLS PIPELINE II=1"
        assert [(p.id, p.text) for p in Ast.open(w.workdir).pragmas] == ids
        w.discard()


def test_tree_shows_pragmas_in_their_block(ast, capsys):
    import re
    ast.tree()
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", l) for l in capsys.readouterr().out.splitlines()]
    shown = [l for l in lines if ":Pragma " in l]
    assert [l.split(":Pragma ")[0].split()[-1] for l in shown] == [p.id for p in ast.pragmas]
    m = ast.module.id
    # file level, before the function; the loop pragma inside the loop body, first
    pipe = by_word(ast, "PIPELINE")
    k = next(i for i, l in enumerate(lines) if f"{pipe.id}:Pragma p.cpp:6 #pragma HLS PIPELINE II=1" in l)
    assert "CompoundStmt" in lines[k - 1] and lines[k + 1].strip().startswith("├─")
    assert lines[1].strip() == f"├─ p0@{m}:Pragma p.cpp:1 #pragma once_in_a_while file level"
    # a subtree shows only its own pragmas
    first(ast, "ForStmt").tree()
    out = capsys.readouterr().out
    assert pipe.id in out and f"p1@{m}" not in out


def test_pragma_ids_follow_the_module_ids_after_commit(project):
    # a commit in a.cpp adds nodes, so b.cpp's module ID (and its pragma IDs) move,
    # exactly as a fresh load of the committed files would number them
    project({"a.cpp": "#pragma a0\nvoid f(int n) { for (int i = 0; i < n; i++) {} }\n",
             "b.cpp": "#pragma b0\nint y;\n#pragma b1\n"})
    with Ast(["a.cpp", "b.cpp"]).clone(keep=True) as w:
        old = w["p1@%d" % w.sources["b.cpp"].module.id]
        a = w.sources["a.cpp"].module.id
        first(w, "ForStmt").weave("begin", "int t = 0; t++;")
        w.commit()
        b = w.sources["b.cpp"].module.id
        assert [p.id for p in w.pragmas] == [f"p0@{a}", f"p0@{b}", f"p1@{b}"]
        assert w[f"p1@{b}"].words == ["b1"] and w[f"p1@{b}"] is not old
        fresh = Ast.open(w.workdir)
        assert [(p.id, p.text) for p in fresh.pragmas] == [(p.id, p.text) for p in w.pragmas]
        w.discard()


def test_node_ids_and_pragma_ids_do_not_clash(ast):
    p = ast.pragmas[0]
    assert ast[0] is ast.module and ast[p.id] is p
    with pytest.raises(KeyError):
        ast["0"]                       # a node ID is an int, not a string


def test_pragma_weaves_go_on_their_own_lines(ast):
    with ast.clone() as w:
        pipe = by_word(w, "PIPELINE")
        pipe.weave("before", "#pragma HLS before")
        pipe.weave("after", "#pragma HLS after")
        by_word(w, "INLINE").weave("replace", "#pragma HLS INLINE")
        w.commit()
        loop = first(w, "ForStmt")
        assert [p.text for p in loop.inner_pragmas] == [
            "#pragma HLS before", "#pragma HLS PIPELINE II=1", "#pragma HLS after"]
        assert by_word(w, "INLINE").text == "#pragma HLS INLINE"
        assert all(p.next is loop.body.children[0] for p in loop.inner_pragmas)


def test_inline_pragma_weaves_are_exact(ast):
    with ast.clone() as w:
        pipe = by_word(w, "PIPELINE")
        pipe.weave("after", " rewind", inline=True)      # continues the pragma's line
        by_word(w, "INLINE").weave("before", "/*x*/", inline=True)
        changed = w.unparse(changes=True)
        assert "#pragma HLS PIPELINE II=1 rewind\n" in changed
        assert "/*x*/#pragma HLS INLINE off" in changed
        w.commit()
        assert by_word(w, "PIPELINE").words == ["HLS", "PIPELINE", "II", "=", "1", "rewind"]


def test_an_inline_pragma_after_a_pragma_is_absorbed(ast):
    # inline=True is exact: the woven text becomes part of the pragma's line
    with ast.clone() as w:
        by_word(w, "omp").weave("after", "#pragma extra", inline=True)
        w.commit()
        assert "#pragma extra" not in [p.text for p in w.pragmas]
        assert by_word(w, "omp").text == "#pragma omp parallel for#pragma extra"


def test_woven_pragmas_get_next_and_scope(ast):
    with ast.clone() as w:
        loop = first(w, "ForStmt")
        loop.weave("before", "#pragma omp simd")
        loop.weave("begin", "#pragma HLS UNROLL")
        w.commit()
        loop = first(w, "ForStmt")
        assert by_word(w, "simd").next is loop and by_word(w, "simd").scope is first(w, "FunctionDecl")
        assert by_word(w, "UNROLL").scope is loop
        assert [p.words[-1] for p in loop.pragmas] == ["for", "ivdep", "simd"]


def test_old_pragma_objects_are_stale_after_commit(ast):
    with ast.clone() as w:
        p = by_word(w, "PIPELINE")
        old_id, old_text = p.id, p.text
        assert not p.is_stale
        first(w, "ForStmt").weave("before", "int t = 0;")
        w.commit()
        assert p.is_stale and "(stale)" in repr(p)
        assert w[old_id] is not p and w[old_id].text == old_text and not w[old_id].is_stale
        with pytest.raises(StateError, match="stale"):
            p.text                     # its offsets point into the old code
        with pytest.raises(StateError, match="stale"):
            p.weave("replace", "")


def test_tree_depth_limits_pragmas(ast, capsys):
    ast.tree(depth=1)
    out = capsys.readouterr().out
    m = ast.module.id
    assert f"p0@{m}:" in out and f"p7@{m}:" in out              # file level
    assert by_word(ast, "PIPELINE").id not in out                # nested
    struct = first(ast, "StructDecl")
    struct.tree()
    assert by_word(ast, "pack_member").id in capsys.readouterr().out


def test_tree_on_a_clone_shows_committed_pragmas(ast, capsys):
    import re
    with ast.clone() as w:
        first(w, "ForStmt").weave("begin", "#pragma HLS woven")
        w.tree()
        assert "#pragma HLS woven" not in capsys.readouterr().out   # still pending
        w.commit()
        w.tree()
        out = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
        assert f"{by_word(w, 'woven').id}:Pragma p.cpp:" in out and "#pragma HLS woven" in out
