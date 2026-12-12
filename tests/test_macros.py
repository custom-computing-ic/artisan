"""Macros: Clang preprocesses; Artisan keeps macro-expanded nodes, gives their values and
refuses to weave inside an expansion."""
import pytest

from artisan import Ast, WeaveError
from conftest import first, all_of


CODE = """
#define N 3
#define M (N * 2 + 1)
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define PI 3.5
#define NAME "artisan"
constexpr int K = 5;
const unsigned U = 4000000000u;
int f(int x) {
  int s = 0;
  for (int i = 0; i < N; i++) s += i;
  for (int j = 0; j < M; j++) s += MAX(j, x);
  for (int k = 0; k < 3; k++) s += k;
  for (int l = 0; l < K; l++) s += l;
  for (int m = 0; m < x; m++) s += m;
  double p = PI;
  const char *n = NAME;
  return s + sizeof(int);
}
"""


@pytest.fixture
def ast(project):
    project({"m.cpp": CODE})
    return Ast("m.cpp")


def bounds(ast):
    loops = sorted(all_of(ast, "ForStmt"), key=lambda l: l.start)
    return [l.condition.children[1] for l in loops]


def test_macro_bound_is_kept_as_a_child(ast):
    # regression: the right-hand side of 'i < N' used to be dropped
    loops = sorted(all_of(ast, "ForStmt"), key=lambda l: l.start)
    assert all(l.condition.num_children == 2 for l in loops)


def test_values_through_macros_and_constants(ast):
    assert [b.value for b in bounds(ast)] == [3, 7, 3, 5, None]


def test_macro_names(ast):
    assert [b.macro for b in bounds(ast)] == ["N", "M", None, None, None]


def test_macro_nodes_unparse_as_written(ast):
    assert [b.unparse() for b in bounds(ast)] == ["N", "M", "3", "K", "x"]


def test_function_like_macro_nodes_are_kept(ast):
    cond = first(ast, "ConditionalOperator")
    assert cond.macro == "MAX"
    assert cond.unparse() == "MAX(j, x)"


def test_other_value_kinds(ast):
    assert first(ast, "VarDecl", where=lambda n: n.name == "p").value == 3.5
    assert first(ast, "VarDecl", where=lambda n: n.name == "U").value == 4000000000
    assert first(ast, "VarDecl", where=lambda n: n.name == "K").value == 5
    assert first(ast, "StringLiteral").value == "artisan"
    ret = first(ast, "ReturnStmt")
    sizeof = first(ret, "UnaryExpr") if ret.query("n{UnaryExpr}") else None
    if sizeof is not None:
        assert sizeof.value == 4
    assert first(ast, "FunctionDecl").value is None


def test_define_flags_are_macros_too(project):
    project({"m.cpp": "int f() { int s = 0; for (int i = 0; i < SIZE; i++) s++; return s; }\n"})
    ast = Ast("m.cpp", flags=["-DSIZE=12"])
    b = first(ast, "ForStmt").condition.children[1]
    assert b.value == 12 and b.macro == "SIZE"


def test_inactive_branches_are_not_in_the_tree(project):
    project({"m.cpp": "#if USE_A\nint a;\n#else\nint b;\n#endif\n"})
    names = {d.name for d in all_of(Ast("m.cpp"), "VarDecl")}
    assert names == {"b"}
    names = {d.name for d in all_of(Ast("m.cpp", flags=["-DUSE_A=1"]), "VarDecl")}
    assert names == {"a"}


def test_preprocessing_records_are_module_children(ast):
    kids = ast.module.children
    assert {k.entity for k in kids} >= {"MacroDefinition", "MacroInstantiation"}
    assert not any(k.is_stmt for k in kids if k.entity.startswith("Macro"))


def test_macros_from_headers(project):
    project({"m.cpp": '#include "k.h"\nint v[SIZE];\nint f() { return SIZE; }\n', "k.h": "#define SIZE 9\n"})
    ast = Ast("m.cpp")
    lit = first(ast, "ReturnStmt").children[0]
    assert lit.value == 9 and lit.macro == "SIZE"


def test_weave_around_and_on_a_macro_use(ast):
    with ast.clone() as w:
        b = bounds(w)[0]
        b.weave("replace", "16")
        w.commit()
        assert "i < 16" in w.unparse()
        assert "#define N 3" in w.unparse()


def test_weave_inside_an_expansion_is_refused(ast):
    with ast.clone() as w:
        m = bounds(w)[1]                 # the use of M: '(N * 2 + 1)'
        inner = m.descendants
        assert inner and all(n.macro == "M" for n in inner)
        with pytest.raises(WeaveError, match="macro 'M'"):
            inner[0].weave("replace", "0", inline=True)
        m.weave("before", "/*bound*/", inline=True)   # the macro use itself is fine
        assert "j < /*bound*/M" in w.unparse(changes=True)


def test_weave_statement_containing_a_macro(ast):
    with ast.clone() as w:
        loop = sorted(all_of(w, "ForStmt"), key=lambda l: l.start)[0]
        loop.weave("before", "// N loop\n")
        w.commit()
        assert "// N loop" in w.unparse()


def test_nodes_inside_an_expansion_unparse_as_the_macro_use(ast):
    # regression: tokens from macro arguments (j, x) used to unparse as ''
    cond = first(ast, "ConditionalOperator")
    use = cond.parent
    assert use.macro == "MAX" and use.parent.macro is None      # the macro use
    inner = use.descendants
    assert inner and {n.unparse() for n in inner} == {"MAX(j, x)"}
    assert all(n.start == use.start and n.end == use.end for n in inner)


def test_find_returns_the_macro_use_and_prefers_code(ast):
    line = next(i for i, l in enumerate(CODE.splitlines()) if "MAX(j, x)" in l)
    col = CODE.splitlines()[line].index("MAX(j, x)") + 5          # on 'j'
    node = ast.find("m.cpp", line, col)
    assert node.entity != "MacroInstantiation"
    assert node.macro == "MAX" and node.parent.macro is None
    assert node.unparse() == "MAX(j, x)"
    # on a #define line there is no code: the record is returned
    assert ast.find("m.cpp", 2, 9).entity == "MacroDefinition"


def test_changing_a_definition_changes_every_use(ast):
    with ast.clone() as w:
        d = next(n for n in all_of(w, "MacroDefinition") if n.unparse().startswith("N "))
        d.weave("replace", "N 10")
        w.commit()
        assert [b.value for b in bounds(w)][:2] == [10, 21]


def test_is_macro_use_marks_one_node_per_use(ast):
    uses = sorted((r.n for r in ast.query("n{node}", where=lambda n: n.is_macro_use)),
                  key=lambda n: n.start)
    assert [u.macro for u in uses] == ["N", "M", "MAX", "PI", "NAME"]
    assert [u.unparse() for u in uses] == ["N", "M", "MAX(j, x)", "PI", "NAME"]
    for u in uses:
        assert u.descendants == [] or all(d.macro == u.macro and not d.is_macro_use
                                          for d in u.descendants)
    plain = first(ast, "ReturnStmt")
    assert plain.macro is None and not plain.is_macro_use
    # records are not code: they are never macro uses
    assert not any(n.is_macro_use for n in all_of(ast, "MacroInstantiation"))


def test_nested_macro_is_one_use(ast):
    m = bounds(ast)[1]
    assert m.is_macro_use and m.macro == "M" and m.value == 7
    assert not any(n.is_macro_use for n in m.descendants)     # the N inside belongs to M


def test_weave_follows_is_macro_use(ast):
    with ast.clone() as w:
        use = next(r.n for r in w.query("n{node}", where=lambda n: n.is_macro_use and n.macro == "MAX"))
        with pytest.raises(WeaveError):
            use.descendants[0].weave("before", "x")
        use.weave("replace", "(j > x ? j : x)")
        d = next(r.d for r in w.query("d{MacroDefinition}") if r.d.spelling == "N")
        d.weave("replace", "N 16")
        w.commit()
        assert "s += (j > x ? j : x);" in w.unparse()
        assert [b.value for b in bounds(w)][:2] == [16, 33]
