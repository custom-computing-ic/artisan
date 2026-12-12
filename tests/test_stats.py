"""ast.stats(): edit tracking from code 0, as token counts."""
import json

import pytest

from artisan import Ast
from artisan.errors import StateError
from artisan.tracking import tokens
from artisan.weaver import *
from conftest import first

SUM = """
int sum(int *a, int n) {
  int s = 0;
  for (int i = 0; i < n; i++) {
    s += a[i];
  }
  return s;
}
"""
PRAGMA = "#pragma HLS PIPELINE II=1"     # 7 tokens: # pragma HLS PIPELINE II = 1
ZERO = {"woven": 0, "deleted": 0, "retyped": 0}


def ntokens(ast):
    return sum(len(tokens(s)) for s in ast.sources)


def stats(ast):
    """stats(), checked against the code: every token is original or woven."""
    st = ast.stats()
    assert ntokens(ast) == st["original"] - st["deleted"] + st["woven"]
    assert 0 <= st["retyped"] <= min(st["woven"], st["deleted"])
    assert st["deleted"] <= st["original"]
    return st


def loop_body(ast):
    return first(ast, "ForStmt").body


def without(st, *keys):
    return {k: v for k, v in st.items() if k not in keys}


def test_no_change(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        st = stats(w)
        assert st["original"] == ntokens(w) == 43
        assert without(st, "original") == ZERO
        w.commit()
        assert stats(w) == st


def test_original_is_code_0(project):
    # clone() adds braces: code 0 has more tokens than the file it was loaded from
    project({"f.cpp": "int f(int n) { if (n) return 1; return 0; }\n"})
    ast = Ast("f.cpp")
    with ast.clone() as w:
        assert stats(w)["original"] == ntokens(ast) + 2


def test_original_raises(project):
    project({"sum.cpp": SUM})
    with pytest.raises(StateError):
        Ast("sum.cpp").stats()


def test_insert(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        loop_body(w).weave(BEGIN, PRAGMA)
        w.commit()
        assert stats(w) == {"original": 43, "woven": 7, "deleted": 0, "retyped": 0}


def test_pending_weaves_do_not_count(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        loop_body(w).weave(BEGIN, PRAGMA)
        assert without(stats(w), "original") == ZERO
        w.reset()
        w.commit()
        assert without(stats(w), "original") == ZERO


def test_replace_identical_is_retyped(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        fn = first(w, "FunctionDecl")
        n = len(list(fn.body.tokens))
        fn.body.weave(REPLACE, fn.body.unparse())
        w.commit()
        assert stats(w) == {"original": 43, "woven": n, "deleted": n, "retyped": n}
        # retyping it again: still the original tokens, retyped
        fn = first(w, "FunctionDecl")
        fn.body.weave(REPLACE, fn.body.unparse())
        w.commit()
        assert stats(w) == {"original": 43, "woven": n, "deleted": n, "retyped": n}


def test_replace_aligns_changed_code(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        # 's += a[i];' (7 tokens) -> 's += 2 * a[i];' (9 tokens): 7 retyped
        first(w, "CompoundAssignmentOperator").enclosing_stmt.weave(REPLACE, "s += 2 * a[i];")
        w.commit()
        assert stats(w) == {"original": 43, "woven": 9, "deleted": 7, "retyped": 7}


def test_delete(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        first(w, "CompoundAssignmentOperator").enclosing_stmt.weave(REPLACE, "")
        w.commit()
        assert stats(w) == {"original": 43, "woven": 0, "deleted": 7, "retyped": 0}


def test_delete_everything(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        first(w, "FunctionDecl").weave(REPLACE, "")
        w.commit()
        assert stats(w) == {"original": 43, "woven": 0, "deleted": 43, "retyped": 0}


def test_braces_added_by_format_belong_to_the_weave(project):
    # the loop body '{ s += a[i]; }' replaced by a bare statement: clang-format puts the
    # braces back, and they reproduce the braces the replacement removed
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        loop_body(w).weave(REPLACE, "s += a[i];")
        w.commit()
        assert "{" in loop_body(w).unparse()
        assert stats(w) == {"original": 43, "woven": 9, "deleted": 9, "retyped": 9}


def test_overwritten_weave_is_not_double_counted(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        loop_body(w).weave(BEGIN, PRAGMA)
        w.commit()
        w.pragmas[0].weave(REPLACE, "#pragma HLS UNROLL")       # 4 tokens
        w.commit()
        # replacing woven code removes woven tokens, not original ones
        assert stats(w) == {"original": 43, "woven": 4, "deleted": 0, "retyped": 0}

        # a body woven over and over: only what survives counts
        for k in range(3):
            loop_body(w).weave(REPLACE, f"{{\n{PRAGMA}\ns += {k} * a[i];\n}}")
            w.commit()
        st = stats(w)
        # '{' '}' 's += a[i];' and nothing else is original; the woven pragma was replaced
        assert st == {"original": 43, "woven": 18, "deleted": 9, "retyped": 9}
        touched = (st["woven"] + st["deleted"]) / (st["original"] + st["woven"])
        assert touched <= 1


def test_weaves_around_a_replacement(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        stmt = first(w, "CompoundAssignmentOperator").enclosing_stmt
        stmt.weave(BEFORE, PRAGMA)
        stmt.weave(REPLACE, "s += a[i];")
        stmt.weave(AFTER, "s++;")
        w.commit()
        assert stats(w) == {"original": 43, "woven": 7 + 7 + 3, "deleted": 7, "retyped": 7}


def test_comments_do_not_count(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        loop_body(w).weave(BEGIN, "// a comment\n/* another */")
        w.commit()
        assert without(stats(w), "original") == ZERO


def test_several_sources(project):
    project({"a.cpp": "int a() { return 1; }\n", "b.cpp": "int b() { return 2; }\n"})
    with Ast(["a.cpp", "b.cpp"]).clone() as w:
        first(w.sources["b.cpp"].module, "ReturnStmt").weave(BEFORE, "int x = 0;")
        w.commit()
        assert stats(w) == {"original": 18, "woven": 5, "deleted": 0, "retyped": 0}


def test_clone_of_clone_inherits(project):
    project({"sum.cpp": SUM})
    with Ast("sum.cpp").clone() as w:
        loop_body(w).weave(BEGIN, PRAGMA)
        w.commit()
        with w.clone() as w2:
            assert stats(w2) == stats(w)
            first(w2, "CompoundAssignmentOperator").enclosing_stmt.weave(REPLACE, "")
            w2.commit()
            assert stats(w2) == {"original": 43, "woven": 7, "deleted": 7, "retyped": 0}
        assert stats(w)["deleted"] == 0       # the parent is unchanged


def test_open_restores_tracking(project, tmp_path):
    project({"sum.cpp": SUM})
    keep = tmp_path / "kept"
    with Ast("sum.cpp").clone(keep, keep=True) as w:
        loop_body(w).weave(REPLACE, "s += a[i];")
        w.commit()
        st = stats(w)
    reopened = Ast.open(keep)
    assert stats(reopened) == st
    first(reopened, "ReturnStmt").weave(BEFORE, PRAGMA)
    reopened.commit()
    assert stats(Ast.open(keep)) == dict(st, woven=st["woven"] + 7)
    with Ast.open(keep).clone() as w2:
        assert stats(w2) == dict(st, woven=st["woven"] + 7)


def test_clone_from_artisan_2_1_has_no_tracking(project, tmp_path):
    project({"sum.cpp": SUM})
    keep = tmp_path / "kept"
    Ast("sum.cpp").clone(keep, keep=True)
    meta_path = keep / ".artisan" / "ast.json"
    meta = json.loads(meta_path.read_text())
    meta["version"] = 2
    del meta["tracking"]
    meta_path.write_text(json.dumps(meta))
    old = Ast.open(keep)
    with pytest.raises(StateError, match="no edit tracking"):
        old.stats()
    loop_body(old).weave(BEGIN, PRAGMA)
    old.commit()                              # still works, still untracked
    with pytest.raises(StateError):
        Ast.open(keep).stats()
    with old.clone() as w2:
        with pytest.raises(StateError):
            w2.stats()


def test_open_refuses_newer_format(project, tmp_path):
    project({"sum.cpp": SUM})
    keep = tmp_path / "kept"
    Ast("sum.cpp").clone(keep, keep=True)
    meta_path = keep / ".artisan" / "ast.json"
    meta = json.loads(meta_path.read_text())
    meta["version"] = 99
    meta_path.write_text(json.dumps(meta))
    with pytest.raises(StateError, match="newer Artisan"):
        Ast.open(keep)
