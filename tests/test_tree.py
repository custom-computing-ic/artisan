"""The node tree: entities, navigation, extents, statements, unparse, tokens and the
index/duplication fixes."""
import clang.cindex as ci
import pytest

from artisan import Ast
from conftest import first, all_of


CODE = """
int g(int);
// a comment that unparse keeps
int f(int n) {
  int s = 0;
  s = g(n) + 1;
  for (int i = 0; i < n; i++) s += i;
  while (n--) { s--; }
  do s++; while (s < 3);
  if (s) return s; else s = 2;
  struct P { int x; };
  return s;
}
int global = 4;
struct Q { int a; float b; };
"""


@pytest.fixture
def ast(project):
    project({"main.cpp": CODE})
    return Ast("main.cpp")


# ------------------------------------------------------------ entities and navigation
def test_module_and_entities(ast):
    m = ast.module
    assert m.entity == "Module" and m.parent is None
    loop = first(ast, "ForStmt")
    assert loop.ancestry[:2] == ["ForStmt", "loop"]
    assert loop.isentity("loop") and loop.isentity("stmt") and loop.isentity("node")
    assert not loop.isentity("expr")
    assert {n.entity for n in all_of(ast, "loop")} == {"ForStmt", "WhileStmt", "DoStmt"}


def test_ids_are_unique_and_indexable(ast):
    ids = [n.id for n in ast.sources[0].cnodes]
    assert len(ids) == len(set(ids))
    for n in ast.sources[0].cnodes:
        assert ast[n.id] is n


def test_navigation(ast):
    f = first(ast, "FunctionDecl", where=lambda n: n.name == "f")
    body = f.body
    assert body.entity == "CompoundStmt" and body.parent is f
    assert body in f.children and f.child(f.children.index(body)) is body
    assert f in body.ancestors and ast.module in body.ancestors
    loop = first(ast, "ForStmt")
    assert loop in f.descendants
    with pytest.raises(IndexError):
        f.child(100)


def test_construct_properties(ast):
    f = first(ast, "FunctionDecl", where=lambda n: n.name == "f")
    assert [p[1] for p in f.signature.params] == ["n"]
    assert first(ast, "FunctionDecl", where=lambda n: n.name == "g").body is None
    loop = first(ast, "ForStmt")
    assert loop.init.entity == "DeclStmt"
    assert loop.condition.unparse() == "i < n"
    assert loop.increment.unparse() == "i++"
    ifs = first(ast, "IfStmt")
    assert ifs.body.entity == "ReturnStmt" and ifs.elsebody is not None
    call = first(ast, "CallExpr")
    assert call.name == "g" and [a.unparse() for a in call.args] == ["n"]
    assert first(ast, "BinaryOperator", where=lambda n: n.unparse() == "i < n").symbol == "<"


def test_decl_ref_resolves_declaration(ast):
    refs = all_of(ast, "DeclRefExpr", where=lambda n: n.name == "n")
    assert refs and all(r.decl is not None and r.decl.entity == "ParmDecl" for r in refs)


def test_rank_innermost_outermost(project):
    project({"m.cpp": "void f(){ for(;;){ for(;;){} } for(;;){} }\n"})
    ast = Ast("m.cpp")
    loops = sorted(all_of(ast, "ForStmt"), key=lambda l: l.start)
    assert [l.is_outermost() for l in loops] == [True, False, True]
    assert [l.is_innermost() for l in loops] == [False, True, True]


# ------------------------------------------------------------ statements and extents
@pytest.mark.parametrize("entity,where,text", [
    ("DeclStmt", lambda n: n.unparse().startswith("int s"), "int s = 0;"),
    ("BinaryOperator", lambda n: n.is_stmt and n.unparse().startswith("s = g"), "s = g(n) + 1;"),
    ("CompoundAssignmentOperator", lambda n: n.unparse().startswith("s += i"), "s += i;"),
    ("ReturnStmt", lambda n: n.location.line == 9, "return s;"),
    ("BinaryOperator", lambda n: n.unparse().startswith("s = 2"), "s = 2;"),
    ("DoStmt", None, "do s++; while (s < 3);"),
    ("DeclStmt", lambda n: n.unparse().startswith("struct P"), "struct P { int x; };"),
    ("VarDecl", lambda n: n.name == "global", "int global = 4;"),
    ("StructDecl", lambda n: n.name == "Q", "struct Q { int a; float b; };"),
    ("FieldDecl", lambda n: n.name == "a", "int a;"),
])
def test_statements_include_their_semicolon(ast, entity, where, text):
    node = first(ast, entity, where=where)
    assert node.is_stmt
    assert node.unparse() == text


def test_local_struct_statement_is_its_declstmt(ast):
    struct = first(ast, "StructDecl", where=lambda n: n.name == "P")
    assert not struct.is_stmt
    assert struct.enclosing_stmt.entity == "DeclStmt"
    assert struct.enclosing_stmt.unparse() == "struct P { int x; };"


@pytest.mark.parametrize("entity,where,text", [
    ("CallExpr", None, "g(n)"),
    ("BinaryOperator", lambda n: n.unparse().startswith("g(n) +"), "g(n) + 1"),
    ("BinaryOperator", lambda n: n.unparse() == "i < n", "i < n"),
    ("DeclRefExpr", lambda n: n.name == "s" and n.parent.entity == "IfStmt", "s"),
])
def test_expressions_keep_their_exact_extent(ast, entity, where, text):
    node = first(ast, entity, where=where)
    assert not node.is_stmt
    assert node.unparse() == text


def test_blocks_and_braced_statements_do_not_swallow_a_following_empty_statement(project):
    project({"m.cpp": "void f(int x) { if (x) { x++; }; for (;;) { break; } ; }\n"})
    ast = Ast("m.cpp")
    assert first(ast, "IfStmt").unparse() == "if (x) { x++; }"
    assert first(ast, "ForStmt").unparse() == "for (;;) { break; }"
    assert len(all_of(ast, "NullStmt")) == 2


def test_for_init_is_not_a_statement(ast):
    loop = first(ast, "ForStmt")
    assert not loop.init.is_stmt
    assert not loop.condition.is_stmt
    assert loop.body.is_stmt


def test_enclosing_stmt_and_block(ast):
    call = first(ast, "CallExpr")
    assert call.enclosing_stmt.unparse() == "s = g(n) + 1;"
    stmt = call.enclosing_stmt
    assert stmt.enclosing_stmt is stmt
    assert call.enclosing_block is first(ast, "FunctionDecl", where=lambda n: n.name == "f").body
    block = call.enclosing_block
    assert block.enclosing_block is block
    glob = first(ast, "VarDecl", where=lambda n: n.name == "global")
    assert glob.enclosing_block is None
    assert ast.module.enclosing_stmt is None


def test_unparse_keeps_comments_and_spacing(project):
    code = "int   f( int a ) {\n  // keep me\n  return  a;   /* and me */\n}\n"
    project({"m.cpp": code})
    ast = Ast("m.cpp")
    assert ast.unparse() == code
    assert "// keep me" in first(ast, "FunctionDecl").unparse()


def test_unparse_align_formats(ast):
    assert first(ast, "ForStmt").unparse(align=True).strip().startswith("for (int i = 0; i < n; i++)")


def test_unparse_multiple_sources(project):
    project({"a.cpp": "int a;\n", "b.cpp": "int b;\n"})
    out = Ast(["a.cpp", "b.cpp"]).unparse()
    assert "[a.cpp]" in out and "[b.cpp]" in out and "int a;" in out and "int b;" in out


def test_tokens(ast):
    stmt = first(ast, "ReturnStmt", where=lambda n: n.location.line == 11)
    assert [t.spelling for t in stmt.tokens] == ["return", "s", ";"]
    assert [t.spelling for t in first(ast, "CallExpr").tokens] == ["g", "(", "n", ")"]


def test_find(ast):
    node = ast.find("main.cpp", 5, 7)          # the 'g' in s = g(n) + 1
    assert node.entity == "DeclRefExpr" and node.name == "g"
    assert ast.find("main.cpp", 5, 3).unparse() == "s"
    assert ast.find("main.cpp", 6, 3).entity == "ForStmt"
    assert ast.find("main.cpp", 2, 1) is None or ast.find("main.cpp", 2, 1).entity != "Module"


def test_tree_prints(ast, capsys):
    ast.tree()
    out = capsys.readouterr().out
    assert "FunctionDecl" in out and "ForStmt" in out


def test_pmaps_survive_copy(ast):
    ast.pmap = {"x": 2}
    f = first(ast, "FunctionDecl", where=lambda n: n.name == "f")
    ast.pmap[f.id]["name"] = f.name
    copy = ast.copy()
    assert copy.pmap["x"] == 2 and copy.pmap[f.id]["name"] == "f"


# ------------------------------------------------------------ bug fixes: index and duplicates
def test_inline_struct_declared_with_a_field_appears_once(project):
    # 'struct X {...} x;' is listed by Clang under the record and under the field
    project({"m.cpp": "struct S { int a; struct X { int c[20]; int *d; } x; };\n"})
    ast = Ast("m.cpp")
    assert len(all_of(ast, "StructDecl", where=lambda n: n.name == "X")) == 1
    assert len(all_of(ast, "FieldDecl", where=lambda n: n.name == "c")) == 1
    texts = [n.unparse() for n in ast.sources[0].cnodes]
    assert texts.count("int c[20];") == 1


def test_every_cursor_maps_to_its_own_node_despite_hash_collisions(project):
    # the references to T share a Clang cursor hash
    project({"t.cpp": "template <typename T> T add(T a, T b) { return a + b; }\n"
                      "template <typename T> struct Box { T v; T get() const { return v; } };\n"
                      "int main() { Box<int> b{3}; return add(1, 2) + b.get(); }\n"})
    ast = Ast("t.cpp")
    sm = ast.source_manager
    nodes = ast.sources[0].cnodes
    refs = [n for n in nodes if n.entity == "TypeRef" and n.spelling.endswith("T")]
    assert len(refs) >= 5
    assert len({ref.__cursor__.hash for ref in refs}) < len(refs)   # collisions exist
    for n in nodes:
        assert sm.get_cnode(n.__cursor__) is n
    assert len(sm.sources[0]._cursor_index) == len(nodes)


def test_unexposed_wrappers_are_transparent(project):
    # '#pragma unroll' and '[[likely]]' wrap statements in Clang's AttributedStmt
    project({"m.cpp": "void f(int n) {\n#pragma unroll 4\n  for (int i = 0; i < n; i++) {}\n"
                      "  if (n) [[likely]] { n++; }\n}\n"})
    ast = Ast("m.cpp", std="c++20")
    loop = first(ast, "ForStmt")
    assert loop.parent.entity == "CompoundStmt" and loop.is_stmt
    assert not all_of(ast, "UnexposedExpr")


# ------------------------------------------------------------ range
RANGE_CODE = """#define SQUARE(x) ((x) * (x))
int f(int *x, int n) {
  int s = 0;
  s += SQUARE(x[n]);
  for (int i = 0;
       i < n; i++) {
    s += i;
  }
  return s;
}
"""


@pytest.fixture
def ranged(project):
    project({"r.cpp": RANGE_CODE})
    return Ast("r.cpp")


def _offset(text, line, column):
    lines = text.encode().split(b"\n")
    return sum(len(l) + 1 for l in lines[:line - 1]) + column - 1


def test_range_and_offsets_are_one_extent(ranged):
    for src in ranged.sources:
        for n in src.cnodes:
            r = n.range
            assert _offset(RANGE_CODE, r.line_start, r.column_start) == n.start
            assert _offset(RANGE_CODE, r.line_end, r.column_end) == n.end
            assert r.srcname == "r.cpp"


def test_range_matches_clang_for_plain_nodes(ranged):
    cond = first(ranged, "ForStmt").condition
    e = cond.__cursor__.extent
    r = cond.range
    assert (r.line_start, r.column_start, r.line_end, r.column_end) == \
           (e.start.line, e.start.column, e.end.line, e.end.column)


def test_range_includes_a_statements_semicolon(ranged):
    ret = first(ranged, "ReturnStmt")
    assert ret.unparse() == "return s;"
    assert (ret.range.line_start, ret.range.column_start, ret.range.column_end) == (9, 3, 12)
    assert str(ret.range) == "r.cpp:9:[3➼12]"


def test_range_inside_a_macro_covers_the_use(ranged):
    use = next(r.n for r in ranged.query("n{node}", where=lambda n: n.is_macro_use))
    for n in use.descendants:
        assert (n.range.line_start, n.range.column_start, n.range.column_end) == (4, 8, 20)


def test_multi_line_range(ranged):
    loop = first(ranged, "ForStmt")
    assert (loop.range.line_start, loop.range.line_end) == (5, 8)
    assert "⟼" in str(loop.range)


def test_range_after_a_commit(ranged):
    with ranged.clone() as w:
        w.module.weave("before", "// one\n// two\n")
        [ret] = w.commit(track=[first(w, "ReturnStmt")])
        assert ret.range.line_start == ret.location.line
        assert w.unparse().splitlines()[ret.range.line_start - 1].strip() == "return s;"


def test_range_users_still_work(ranged, capsys):
    ranged.tree()
    first(ranged, "ForStmt").tree()
    assert "r.cpp:" in capsys.readouterr().out
    loop = first(ranged, "ForStmt")
    assert "5:" in Ast.label_vx(ranged, loop.id)
    rows = ranged.query("l{ForStmt}")
    assert "r.cpp:5" in type(rows).label_vx(rows, ranged, loop.id)


# ------------------------------------------------------------ nested queries
NESTED = """
int g(int a);
void f(int *x, int n) {
  for (int i = 0; i < n; i++) x[i] = g(i);
  for (int j = 0; j < n; j++) x[x[j]] = 0;
}
int h() { return 0; }
"""


@pytest.fixture
def nested(project):
    project({"n.cpp": NESTED})
    return Ast("n.cpp")


def test_properties_that_traverse_work_inside_predicates(nested):
    # regression: fn.body and fn.signature ran a query, which broke the outer query
    names = [r.fn.name for r in nested.query("fn{FunctionDecl}", where=lambda fn: fn.body)]
    assert names == ["f", "h"]
    rows = nested.query("fn{FunctionDecl}", where=lambda fn: len(fn.signature.params) == 2)
    assert [r.fn.name for r in rows] == ["f"]
    refs = nested.query("r{DeclRefExpr}", where=lambda r: r.name == "j" and r.access is not None)
    assert refs


def test_queries_nest_inside_predicates(nested):
    rows = nested.query("fn{FunctionDecl}", where=lambda fn: len(fn.query("l{ForStmt}")) == 2)
    assert [r.fn.name for r in rows] == ["f"]
    rows = nested.query("fn{FunctionDecl} => l{ForStmt}",
                        where=lambda fn, l: fn.query("c{CallExpr}") and l.query("c{CallExpr}"))
    assert len(rows) == 1


def test_a_failing_predicate_leaves_no_query_state(nested):
    with pytest.raises(ZeroDivisionError):
        nested.query("fn{FunctionDecl}", where=lambda fn: 1 / 0)
    assert not [k for k in dict.keys(nested.pmap) if str(k).startswith("dfs.")]
    assert len(nested.query("fn{FunctionDecl} => l{ForStmt}")) == 2
