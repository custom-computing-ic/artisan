"""Tests derived from the intermediate and advanced examples."""
from artisan import Ast
from artisan.weaver import *


def fib(ast):
    return ast.query("fn{FunctionDecl}", where=lambda fn: fn.name == "fib")[0].fn


def test_unparse_function(example_project):
    example_project("intermediate/unparse")
    code = fib(Ast("fib.cpp")).unparse()
    assert "fib" in code and "return" in code


def test_instrumentation_pending_changes(example_project):
    example_project("intermediate/instrumentation")
    with Ast("fib.cpp").clone() as w:
        fn = fib(w)
        fn.weave(BEFORE, "// before fib\n")
        fn.weave(BEGIN, "\n// begin fib\n")
        assert "// before fib" not in fn.unparse()
        changed = fn.unparse(changes=True)
        assert "// before fib" in changed and "// begin fib" in changed
        w.commit()
        assert "// begin fib" in fib(w).unparse()


def test_property_maps_survive_copy(example_project):
    example_project("intermediate/pmaps")
    ast = Ast("fib.cpp")
    ast.pmap = {"x": 2, "y": 3}
    fn = fib(ast)
    ast.pmap[fn.id]["name"] = fn.name
    child = next(iter(fn.children))
    ast.pmap[(fn.id, child.id)]["parent"] = fn.id
    copy = ast.copy()
    assert copy.pmap["x"] == 2
    assert copy.pmap[fn.id]["name"] == "fib"
    assert copy.pmap[(fn.id, child.id)]["parent"] == fn.id


def test_pragmas_collect_and_replace(example_project):
    example_project("intermediate/pragmas")
    ast = Ast("main.cpp")
    assert all(p.words[0] == "artisan" for p in ast.pragmas)
    assert len(ast.pragmas) == 4
    loop = ast.query("loop{ForStmt}", where=lambda loop: loop.is_outermost())
    foo_loop = min((r.loop for r in loop), key=lambda n: n.start)
    assert [p.words[1] for p in foo_loop.pragmas] == ["loop"]
    with ast.clone() as w:
        for p in w.pragmas:
            if p.words[1] == "loop":
                p.weave(REPLACE, "#pragma HLS loop")
            elif p.words[1] == "another":
                p.weave(REPLACE, "")
        w.commit()
        out = w.unparse()
        assert "#pragma HLS loop" in out
        assert "#pragma artisan another" not in out
        assert len(w.pragmas) == 3



def test_pragma_ids_and_tree(example_project, capsys):
    # pragmas4.py
    example_project("intermediate/pragmas")
    ast = Ast("main.cpp")
    m = ast.module.id
    assert [p.id for p in ast.pragmas] == [f"p{k}@{m}" for k in range(4)]
    assert all(ast[p.id] is p for p in ast.pragmas)
    foo = ast.query("fn{FunctionDecl}", where=lambda fn: fn.name == "foo")[0].fn
    foo.tree(depth=2)
    out = capsys.readouterr().out
    assert f"p1@{m}:" in out and "#pragma artisan loop" in out
    assert f"p0@{m}:" not in out                 # file level: not inside foo


def test_pragmas_added_as_code(example_project):
    # pragmas5.py
    example_project("intermediate/pragmas")
    with Ast("main.cpp").clone() as w:
        for row in w.query("loop{ForStmt}", where=lambda loop: loop.is_outermost()):
            row.loop.weave(BEFORE, "#pragma omp parallel for reduction(+:k)")
        for row in w.query("loop{ForStmt}", where=lambda loop: loop.is_innermost()):
            row.loop.weave(BEGIN, "#pragma HLS PIPELINE II=1")
        for p in w.pragmas:
            if p.words[1] == "another":
                p.weave(AFTER, " (reviewed)", inline=True)
        w.commit()
        texts = [p.text for p in w.pragmas]
        assert texts.count("#pragma omp parallel for reduction(+:k)") == 2
        assert "#pragma artisan another pragma (reviewed)" in texts
        for row in w.query("loop{ForStmt}", where=lambda loop: loop.is_outermost()):
            assert row.loop.pragmas[-1].words[:2] == ["omp", "parallel"]
        for row in w.query("loop{ForStmt}", where=lambda loop: loop.is_innermost()):
            assert [p.text for p in row.loop.inner_pragmas] == ["#pragma HLS PIPELINE II=1"]

def test_function_tokens(example_project):
    example_project("advanced/tokens")
    fn = Ast("main.cpp").query("fn{FunctionDecl}")[0].fn
    spellings = [token.spelling for token in fn.tokens]
    assert {"foo", "for", "return"} <= set(spellings)


def test_track_nodes_across_commit(example_project):
    example_project("advanced/tracking")
    with Ast("main.cpp").clone() as w:
        rows = w.query("fn{FunctionDecl} => loop{ForStmt} ={1}> body{CompoundStmt}",
                       where=lambda loop: loop.is_outermost())
        assert rows
        loops = [row.loop for row in rows]
        for row in rows:
            row.body.weave(REPLACE, "{ /* removed */ }")
        tracked = w.commit(track=loops)
        assert len(tracked) == len(loops)
        assert all(node.entity == "ForStmt" and not node.is_stale for node in tracked)
        assert "removed" in w.unparse()


def test_stats_annotate_versus_regenerate(example_project):
    example_project("advanced/stats")
    with Ast("kernel.cpp").clone() as w:
        loop = w.query("l{ForStmt}")[0].l
        loop.body.weave(BEGIN, "#pragma HLS PIPELINE II=1")
        w.commit()
        annotated = w.stats()
    with Ast("kernel.cpp").clone() as w:
        fn = w.query("fn{FunctionDecl}")[0].fn
        fn.body.weave(REPLACE, "{ for (int i = 0; i < N; i++) {\n#pragma HLS PIPELINE II=1\n"
                               "out[i] = a[i] * b[i]; } }")
        w.commit()
        regenerated = w.stats()
    assert annotated == {"original": 58, "woven": 7, "deleted": 0, "retyped": 0}
    assert regenerated == {"original": 58, "woven": 40, "deleted": 33, "retyped": 33}
