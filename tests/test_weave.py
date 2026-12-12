"""Weaving: positions, the statement rule, conflicts, preview, commit (atomic), stale
nodes and tracking."""
import os

import pytest

import artisan
import artisan.weaver as weaver
from artisan import Ast, ParseError, StateError, Weave, WeaveError
from artisan.weaver import *
from conftest import first, all_of


CODE = """
int g(int);
void log_it();
int f(int n) {
  int s = 0;
  s = g(n) + 1;
  for (int i = 0; i < n; i++) {
    s += i;
  }
  while (n--) s--;
  if (s) {
    return s;
  } else {
    s = 2;
  }
  return s;
}
"""


@pytest.fixture
def w(project):
    project({"main.cpp": CODE})
    with Ast("main.cpp").clone() as clone:
        yield clone


def fn(ast):
    return first(ast, "FunctionDecl", where=lambda n: n.name == "f")


def last_return(ast):
    return max(all_of(ast, "ReturnStmt"), key=lambda n: n.start)


def lines(text):
    return [l.strip() for l in text.splitlines() if l.strip()]


# ------------------------------------------------------------ positions
def test_weave_enum_is_a_string():
    assert Weave.BEFORE == "before" and Weave("after") is Weave.AFTER
    assert [p.value for p in Weave] == ["before", "after", "begin", "end", "replace"]


def test_weaver_module_exports_the_positions():
    assert weaver.__all__ == ["BEFORE", "AFTER", "BEGIN", "END", "REPLACE"]
    assert (BEFORE, AFTER, BEGIN, END, REPLACE) == tuple(Weave)
    assert weaver.BEGIN is Weave.BEGIN is BEGIN and BEGIN == "begin"
    star = {}
    exec("from artisan.weaver import *", star)
    assert set(star) - {"__builtins__"} == set(weaver.__all__)   # not Weave, not internals


def test_artisan_exports_weave_but_not_the_bare_positions():
    assert artisan.Weave is Weave and "Weave" in artisan.__all__
    star = {}
    exec("from artisan import *", star)
    assert "Weave" in star
    assert not {"BEFORE", "AFTER", "BEGIN", "END", "REPLACE"} & set(star)


def test_the_three_import_styles_weave_alike(w):
    from artisan.weaver import END as end_pos
    loop = first(w, "ForStmt")
    loop.weave(BEGIN, "/*1*/", inline=True)
    loop.weave(weaver.BEGIN, "/*2*/", inline=True)
    loop.weave("begin", "/*3*/", inline=True)
    loop.weave(end_pos, "/*4*/", inline=True)
    out = w.unparse(changes=True)
    assert "{/*1*//*2*//*3*/" in out and "/*4*/}" in out


def test_invalid_position(w):
    with pytest.raises(WeaveError, match="'around'"):
        fn(w).weave("around", "x")


def test_five_positions_on_a_function(w):
    f = fn(w)
    f.weave(BEFORE, "// before\n")
    f.weave(AFTER, "\n// after")
    f.weave(BEGIN, "\n// begin\n")
    f.weave(END, "// end\n")
    w.commit()
    out = lines(w.unparse())
    i = out.index("// before")
    assert out[i + 1].startswith("int f(int n)") and out[i + 2] == "{" and out[i + 3] == "// begin"
    assert out[-3:] == ["// end", "}", "// after"]


def test_strings_and_enum_values_are_interchangeable(w):
    loop = first(w, "ForStmt")
    loop.weave("before", "/*a*/", inline=True)
    loop.weave(BEFORE, "/*b*/", inline=True)
    assert "/*a*//*b*/for" in w.unparse(changes=True)


def test_begin_end_on_block_loop_and_function(w):
    loop = first(w, "ForStmt")
    loop.weave("begin", "/*lb*/", inline=True)
    loop.body.weave("end", "/*be*/", inline=True)
    fn(w).body.weave("begin", "/*fb*/", inline=True)
    out = w.unparse(changes=True)
    assert "{/*lb*/" in out and "/*be*/}" in out and "{/*fb*/" in out


def test_begin_on_if_is_ambiguous(w):
    ifs = first(w, "IfStmt")
    with pytest.raises(WeaveError, match="braced body"):
        ifs.weave("begin", "x", inline=True)
    ifs.body.weave("begin", "/*then*/", inline=True)
    ifs.elsebody.weave("begin", "/*else*/", inline=True)
    out = w.unparse(changes=True)
    assert "{/*then*/" in out and "{/*else*/" in out


def test_begin_on_a_node_without_block(w):
    with pytest.raises(WeaveError):
        first(w, "CallExpr").weave("begin", "x")
    with pytest.raises(WeaveError):
        first(w, "FunctionDecl", where=lambda n: n.name == "g").weave("end", "x")


def test_module_before_and_after(w):
    w.module.weave("before", "// top\n", inline=True)
    w.module.weave("after", "// bottom\n", inline=True)
    out = w.unparse(changes=True)
    assert out.startswith("// top\n") and out.endswith("// bottom\n")


# ------------------------------------------------------------ the statement rule
def test_after_a_statement_lands_after_its_semicolon(w):
    for node in [last_return(w),
                 first(w, "DeclStmt", where=lambda n: n.unparse().startswith("int s")),
                 first(w, "BinaryOperator", where=lambda n: n.is_stmt and n.unparse().startswith("s = g"))]:
        node.weave("after", "/*A*/", inline=True)
    out = w.unparse(changes=True)
    assert "return s;/*A*/" in out
    assert "int s = 0;/*A*/" in out
    assert "s = g(n) + 1;/*A*/" in out


def test_after_an_expression_is_inline(w):
    call = first(w, "CallExpr")
    call.weave("after", "/*inline*/", inline=True)
    call.enclosing_stmt.weave("after", " log_it();", inline=True)
    w.commit()
    assert "s = g(n) /*inline*/ + 1;" in w.unparse()
    assert "log_it();" in lines(w.unparse())


def test_unbraced_bodies_become_blocks_in_clones(w):
    loop = first(w, "WhileStmt")
    assert loop.body.entity == "CompoundStmt"
    loop.weave("begin", "/*x*/")


def test_replace_and_remove(w):
    ret = last_return(w)
    ret.weave("replace", "return 0;")
    assign = first(w, "BinaryOperator", where=lambda n: n.is_stmt and n.unparse().startswith("s = g"))
    assign.weave("replace", "")             # removes the whole statement, ';' included
    w.commit()
    out = w.unparse()
    assert "return 0;" in out and "g(n)" not in out and ";;" not in out


def test_weave_returns_nothing_and_accepts_non_strings(w):
    assert first(w, "ForStmt").weave("before", 123, inline=True) is None
    assert "123for" in w.unparse(changes=True)


# ------------------------------------------------------------ order and conflicts
def test_insertions_at_one_position_keep_call_order(w):
    f = fn(w)
    for i in range(3):
        f.weave("begin", f"/*{i}*/", inline=True)
    f.weave("before", "/*b1*/", inline=True)
    f.weave("before", "/*b2*/", inline=True)
    out = w.unparse(changes=True)
    assert "{/*0*//*1*//*2*/" in out and "/*b1*//*b2*/int f" in out


def test_replace_twice_conflicts(w):
    loop = first(w, "ForStmt")
    loop.weave("replace", "a;")
    with pytest.raises(WeaveError, match="overlaps"):
        loop.weave("replace", "b;")


def test_replace_parent_after_weaving_a_child_conflicts(w):
    first(w, "ForStmt").body.weave("begin", "x;")
    with pytest.raises(WeaveError, match="already woven inside"):
        fn(w).body.weave("replace", "{}")


def test_weave_inside_a_replaced_node_conflicts(w):
    fn(w).body.weave("replace", "{}")
    with pytest.raises(WeaveError, match="already replaced"):
        first(w, "ForStmt").weave("before", "x;")
    with pytest.raises(WeaveError, match="overlaps"):
        first(w, "ForStmt").weave("replace", "x;")


def test_weaving_at_the_boundary_of_a_replacement_is_allowed(w):
    loop = first(w, "ForStmt")
    loop.weave("replace", "/*R*/", inline=True)
    loop.weave("before", "/*B*/", inline=True)
    loop.weave("after", "/*A*/", inline=True)
    assert "/*B*//*R*//*A*/" in w.unparse(changes=True)


def test_overlapping_sibling_replacements_do_not_conflict(w):
    first(w, "ForStmt").weave("replace", ";")
    first(w, "WhileStmt").weave("replace", ";")
    w.commit()


# ------------------------------------------------------------ preview and reset
def test_preview_without_committing(w):
    loop = first(w, "ForStmt")
    loop.weave("before", "// hot\n")
    assert w.has_changes
    assert "// hot" not in loop.unparse()
    assert "// hot" in loop.unparse(changes=True)
    assert "// hot" in w.unparse(changes=True)
    assert "// hot" not in open(os.path.join(w.workdir, "main.cpp")).read()
    w.reset()
    assert not w.has_changes and "// hot" not in w.unparse(changes=True)


def test_preview_replacements(w):
    loop = first(w, "ForStmt")
    f = fn(w)
    out = f.unparse(replace={loop: "/* gone */"})
    assert "/* gone */" in out and "for (" not in out
    assert not w.has_changes


# ------------------------------------------------------------ commit
def test_commit_writes_the_files_and_formats(w):
    first(w, "ForStmt").weave("before", "int   unformatted   =   1;")
    w.commit()
    text = open(os.path.join(w.workdir, "main.cpp")).read()
    assert "int unformatted = 1;" in text and text == w.unparse()
    assert not w.has_changes


def test_commit_without_changes(w):
    assert w.commit() is None
    loop = first(w, "ForStmt")
    assert w.commit(track=[loop]) == [loop]


def test_commit_is_atomic_on_parse_errors(project):
    project({"a.cpp": "int a() { return 1; }\n", "b.cpp": "int b() { return 2; }\n"})
    with Ast(["a.cpp", "b.cpp"]).clone() as w:
        before = {s.name: open(s.path).read() for s in w.sources}
        a_ret = first(w.sources["a.cpp"].module, "ReturnStmt")
        b_ret = first(w.sources["b.cpp"].module, "ReturnStmt")
        a_ret.weave("before", "int ok = 0;")
        b_ret.weave("before", "this is not C++;")
        with pytest.raises(ParseError) as info:
            w.commit()
        assert info.value.srcname == "b.cpp"
        assert {s.name: open(s.path).read() for s in w.sources} == before
        assert w.has_changes                         # edits are kept
        assert not a_ret.is_stale                    # trees are unchanged
        w.reset()
        b_ret.weave("before", "int fine = 1;")
        w.commit()


def test_commit_only_reparses_changed_sources(project):
    project({"a.cpp": "int a() { return 1; }\n", "b.cpp": "int b() { return 2; }\n"})
    with Ast(["a.cpp", "b.cpp"]).clone() as w:
        b_tu = w.sources["b.cpp"].translation_unit
        a_ret = first(w.sources["a.cpp"].module, "ReturnStmt")
        b_ret = first(w.sources["b.cpp"].module, "ReturnStmt")
        a_ret.weave("before", "int x = 0;")
        w.commit()
        assert w.sources["b.cpp"].translation_unit is b_tu     # not re-parsed
        # but every node is renumbered, so nodes of unchanged sources are stale too
        assert a_ret.is_stale and b_ret.is_stale


# ------------------------------------------------------------ node IDs
def _ids(ast):
    return [(n.id, n.entity, n.srcname, n.start) for s in ast.sources for n in s.cnodes]


def test_commit_renumbers_nodes_like_a_fresh_load(project):
    project({"a.cpp": "int a(int n) { for (int i = 0; i < n; i++) n--; return n; }\n",
             "b.cpp": "int b() { return 2; }\n"})
    with Ast(["a.cpp", "b.cpp"]).clone() as w:
        for _ in range(2):
            first(w.sources["a.cpp"].module, "ForStmt").weave("begin", "\n#pragma HLS PIPELINE\n")
            w.commit()
            ids = _ids(w)
            assert ids == _ids(Ast.open(w.workdir))     # same code, same IDs
            assert [i for (i, *_) in ids] == list(range(len(ids)))
            assert w[0].entity == "Module" and w[0].srcname == "a.cpp"


def test_commit_keeps_graph_properties(w):
    w.pmap["experiment"] = "baseline"
    w.module.weave("before", "// x\n")
    w.commit()
    assert w.pmap["experiment"] == "baseline"
    assert w.vstyle["label"] == Ast.label_vx


def test_track_nodes_of_unchanged_sources(project):
    project({"a.cpp": "int a() { return 1; }\n", "b.cpp": "int b() { return 2; }\n"})
    with Ast(["a.cpp", "b.cpp"]).clone() as w:
        b_ret = first(w.sources["b.cpp"].module, "ReturnStmt")
        first(w.sources["a.cpp"].module, "ReturnStmt").weave("before", "int x = 0;")
        [new] = w.commit(track=[b_ret])
        assert not new.is_stale and new.unparse() == b_ret_text(w) and new.id != b_ret.id


def b_ret_text(w):
    return first(w.sources["b.cpp"].module, "ReturnStmt").unparse()


# ------------------------------------------------------------ stale nodes
def test_nodes_are_stale_after_commit(w):
    loop = first(w, "ForStmt")
    w.module.weave("before", "// x\n")
    w.commit()
    assert loop.is_stale
    with pytest.raises(StateError, match="stale"):
        loop.weave("before", "x")
    with pytest.raises(StateError, match="stale"):
        loop.unparse()
    assert not first(w, "ForStmt").is_stale


# ------------------------------------------------------------ tracking
def test_track_nodes_across_insertions_and_formatting(w):
    loops = [first(w, "ForStmt"), first(w, "WhileStmt")]
    ifs = first(w, "IfStmt")
    w.module.weave("before", "// header\n// more\n")
    loops[0].weave("before", "int   t0=0 ;")
    loops[0].weave("begin", "t0++;")
    ifs.weave("replace", "if (s)   { s = 3; }")
    tracked = w.commit(track=loops + [fn(w)])
    assert [n.entity for n in tracked] == ["ForStmt", "WhileStmt", "FunctionDecl"]
    assert not any(n.is_stale for n in tracked)
    assert tracked[0].unparse().startswith("for (int i = 0; i < n; i++)")
    assert "t0++;" in tracked[0].unparse()
    assert tracked[1].unparse().startswith("while (n--)")
    assert tracked[2].name == "f"


def test_track_a_node_whose_body_gets_braces(w):
    loop = first(w, "ForStmt")
    loop.body.weave("replace", "s++;")            # an unbraced body again
    [new] = w.commit(track=[loop])
    assert new.entity == "ForStmt" and new.body.entity == "CompoundStmt"


def test_track_a_replaced_node_fails_before_committing(w):
    loop = first(w, "ForStmt")
    loop.weave("replace", ";")
    with pytest.raises(WeaveError, match="tracked node"):
        w.commit(track=[loop])
    assert w.has_changes and not loop.is_stale


def test_track_a_node_inside_a_replacement_fails(w):
    inner = first(w, "CompoundAssignmentOperator")
    first(w, "ForStmt").weave("replace", ";")
    with pytest.raises(WeaveError):
        w.commit(track=[inner])


def test_track_requires_nodes_of_this_ast(w, project):
    other = Ast("main.cpp")
    first(w, "ForStmt").weave("before", "x;")
    with pytest.raises(ValueError):
        w.commit(track=[first(other, "ForStmt")])


def test_track_across_two_commits(w):
    loop = first(w, "ForStmt")
    for i in range(2):
        loop.weave("before", f"// round {i}\n")
        [loop] = w.commit(track=[loop])
    assert lines(w.unparse()).count("// round 0") == 1 and loop.entity == "ForStmt"


# ------------------------------------------------------------ own lines (default) vs inline
LINES = """
#define N 8
void g(int *a, int n) {
  int s = 0;
  for (int i = 0; i < N; i++) {
    a[i] = i;
  }
  s = n;
}
"""


@pytest.fixture
def lw(project):
    project({"g.cpp": LINES})
    with Ast("g.cpp").clone() as clone:
        yield clone


def _kept(w):
    code = w.unparse()
    for stmt in ("int s = 0;", "a[i] = i;", "s = n;"):
        assert stmt in code, stmt
    for line in code.splitlines():
        if "#pragma" in line:
            assert line.lstrip().startswith("#pragma") and line.count("#pragma") == 1, line
    return code


def test_directives_and_line_comments_get_their_own_lines(lw):
    loop = first(lw, "ForStmt")
    loop.weave("begin", "#pragma HLS PIPELINE II=1")         # no newlines given
    loop.weave("begin", "#pragma HLS UNROLL factor=2")       # same position: call order
    loop.weave("begin", "s++;")                              # code after a woven pragma
    loop.weave("before", "// hot loop")
    loop.weave("after", "#pragma after_loop")
    loop.weave("end", "// end of body")
    preview = lw.unparse(changes=True, align=True)
    lw.commit()
    code = _kept(lw)
    assert code == preview
    loop = first(lw, "ForStmt")
    assert [p.text for p in loop.inner_pragmas] == ["#pragma HLS PIPELINE II=1", "#pragma HLS UNROLL factor=2"]
    assert any(n.unparse() == "s++;" for n in loop.body.children)
    assert "// hot loop\n  for (int i" in code and "// end of body\n  }" in code


def test_inline_inserts_exactly(lw):
    loop = first(lw, "ForStmt")
    loop.weave("before", "/*x*/", inline=True)
    assert "/*x*/for (int i" in lw.unparse(changes=True)
    lw.reset()
    loop.weave("before", "// v1", inline=True)               # the caller's responsibility
    with pytest.raises(ParseError):
        lw.commit()                                          # the loop header became a comment


def test_no_newlines_inside_a_macro_definition(lw):
    n_def = first(lw, "MacroDefinition", where=lambda n: n.spelling == "N")
    n_def.weave("replace", "N 16")
    lw.commit()
    assert "#define N 16\n" in lw.unparse()
    assert first(lw, "ForStmt").condition.children[1].value == 16


def test_removal_adds_no_lines(lw):
    stmt = first(lw, "BinaryOperator", where=lambda n: n.unparse() == "s = n;")
    stmt.weave("replace", "")
    lw.commit()
    assert "s = n" not in lw.unparse()


def test_expression_weaves_keep_their_meaning(lw):
    ref = first(lw, "DeclRefExpr", where=lambda n: n.name == "n" and n.parent.entity == "BinaryOperator")
    ref.weave("replace", "n + 1")
    ref.weave("after", "/*c*/")
    lw.commit()
    # the same statement (clang-format keeps the line breaks around the comment)
    assert "s = n + 1 /*c*/ ;" in " ".join(lw.unparse().split())


def test_pragma_weaves_get_their_own_lines(project):
    project({"p.cpp": "void f(int *a) {\n  #pragma HLS INLINE\n  a[0] = 1;\n}\n"})
    with Ast("p.cpp").clone() as w:
        p = w.pragmas[0]
        p.weave("after", "#pragma HLS extra")
        p.weave("before", "// note")
        w.commit()
        assert [q.text for q in w.pragmas] == ["#pragma HLS INLINE", "#pragma HLS extra"]
        assert "a[0] = 1;" in w.unparse() and "// note\n" in w.unparse()


def test_replace_preview_matches_the_weave(lw):
    loop = first(lw, "ForStmt")
    preview = loop.unparse(replace={loop: "// gone"})
    loop.weave("replace", "// gone")
    assert preview == loop.unparse(changes=True)


def test_tracking_with_own_lines(lw):
    loop = first(lw, "ForStmt")
    stmt = first(lw, "BinaryOperator", where=lambda n: n.unparse() == "s = n;")
    loop.weave("before", "#pragma a")
    loop.weave("begin", "#pragma b")
    new_loop, new_stmt = lw.commit(track=[loop, stmt])
    assert new_loop.unparse().startswith("for (int i") and new_stmt.unparse() == "s = n;"
