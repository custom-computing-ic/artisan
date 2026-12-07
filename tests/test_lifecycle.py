"""Originals and clones: read-only originals, clone/with/keep/open, export, discard and
state errors."""
import json
import os
import shutil

import pytest

from artisan import Ast, StateError, WeaveError
from conftest import first


CODE = {
    "main.cpp": '#include "k.h"\nint f(int n) { int s = 0; for (int i = 0; i < n; i++) s += K; return s; }\n',
    "inc/k.h": "#define K 2\n",
    "artisan.make": "all:\n\t@echo built\n",
    "data/input.txt": "42\n",
}


@pytest.fixture
def root(project):
    return project(CODE)


@pytest.fixture
def ast(root):
    return Ast("main.cpp", flags=["-Iinc"])


# ------------------------------------------------------------ originals
def test_original_is_read_only(ast):
    assert not ast.is_clone
    loop = first(ast, "ForStmt")
    for pos in ("before", "after", "begin", "end", "replace"):
        with pytest.raises(WeaveError, match="read-only"):
            loop.weave(pos, "x")
    assert not ast.has_changes


def test_original_cannot_commit_exec_or_discard(ast):
    with pytest.raises(WeaveError):
        ast.commit()
    with pytest.raises(StateError):
        ast.exec()
    with pytest.raises(StateError):
        ast.discard()


def test_original_with_block_does_nothing(ast, root):
    with ast as a:
        assert a is ast
    assert (root / "main.cpp").exists()


# ------------------------------------------------------------ clone
def test_clone_in_a_temporary_folder_is_deleted_after_with(ast, root):
    with ast.clone() as w:
        folder = w.workdir
        assert w.is_clone and folder != ast.workdir and os.path.isdir(folder)
        assert os.path.isfile(os.path.join(folder, "data", "input.txt"))   # whole workdir copied
        assert os.path.isfile(os.path.join(folder, "inc", "k.h"))
    assert not os.path.exists(folder)
    assert (root / "main.cpp").exists()


def test_clone_folder_is_deleted_when_the_block_raises(ast):
    with pytest.raises(RuntimeError):
        with ast.clone() as w:
            folder = w.workdir
            raise RuntimeError("boom")
    assert not os.path.exists(folder)


def test_clone_without_with_stays_until_discarded(ast):
    w = ast.clone()
    assert os.path.isdir(w.workdir)
    w.discard()
    assert not os.path.exists(w.workdir)
    w.discard()      # idempotent


def test_clone_is_formatted_with_braces(ast):
    assert "s += K;" in ast.unparse() and "{" not in first(ast, "ForStmt").body.unparse()
    with ast.clone() as w:
        loop = first(w, "ForStmt")
        assert loop.body.entity == "CompoundStmt"
        text = open(os.path.join(w.workdir, "main.cpp")).read()
        assert text == w.unparse()
        assert "for (int i = 0; i < n; i++)\n  {" in text


def test_clone_remaps_include_paths(ast, root):
    with ast.clone() as w:
        assert w.flags == [f"-I{w.workdir}/inc"]
        # the clone's own header is used, not the original's
        with open(os.path.join(w.workdir, "inc", "k.h"), "w") as f:
            f.write("#define K 5\n")
        w.module.weave("before", "// re-read\n")
        w.commit()
        assert first(w, "CompoundAssignmentOperator").children[1].value == 5
    assert first(ast, "CompoundAssignmentOperator").children[1].value == 2


def test_named_clone_and_overwrite(ast, tmp_path):
    target = tmp_path / "v1"
    with ast.clone(target) as w:
        assert w.workdir == str(target)
    assert not target.exists()
    target.mkdir()
    with pytest.raises(FileExistsError):
        ast.clone(target)
    (target / "old.txt").write_text("old")
    with ast.clone(target, overwrite=True) as w:
        assert not (target / "old.txt").exists()
    (tmp_path / "afile").write_text("x")
    with pytest.raises(FileExistsError):
        ast.clone(tmp_path / "afile", overwrite=True)


def test_clone_into_own_workdir_is_refused(ast, root):
    with pytest.raises(ValueError):
        ast.clone(root)


def test_clone_inside_the_workdir_does_not_copy_itself(ast, root):
    with ast.clone(root / "build" / "v1", keep=True) as w:
        assert not os.path.exists(os.path.join(w.workdir, "build"))
    shutil.rmtree(root / "build")


def test_clone_with_pending_changes_is_refused(ast):
    with ast.clone() as w:
        w.module.weave("before", "// x\n")
        with pytest.raises(StateError, match="uncommitted"):
            w.clone()
        w.reset()
        assert not w.has_changes
        with w.clone() as w2:
            assert w2.is_clone


def test_clone_of_clone_keeps_versions(ast):
    with ast.clone() as v1:
        v1.module.weave("before", "// v1\n")
        v1.commit()
        with v1.clone() as v2:
            v2.module.weave("before", "// v2\n")
            v2.commit()
            assert "// v1" in v2.unparse() and "// v2" in v2.unparse()
        assert "// v2" not in v1.unparse()


def test_failed_clone_leaves_no_folder(ast, tmp_path, monkeypatch):
    import artisan.ast as artisan_ast

    def broken(code, filename=None):
        raise RuntimeError("formatter broke")
    monkeypatch.setattr(artisan_ast, "format_code", broken)
    with pytest.raises(RuntimeError):
        ast.clone(tmp_path / "broken")
    assert not (tmp_path / "broken").exists()


# ------------------------------------------------------------ keep and open
def test_keep_and_open(ast, tmp_path):
    target = tmp_path / "kept"
    with ast.clone(target, keep=True) as w:
        w.module.weave("before", "// kept\n")
        w.commit()
    assert target.is_dir()
    meta = json.loads((target / ".artisan" / "ast.json").read_text())
    assert meta["sources"] == ["main.cpp"] and meta["flags"] == ["-Iinc"]

    w = Ast.open(target)
    assert w.is_clone and "// kept" in w.unparse()
    with w:
        w.module.weave("before", "// again\n")
        w.commit()
    assert target.is_dir()           # opened clones are kept
    w.discard()
    assert not target.exists()


def test_open_a_moved_clone(ast, tmp_path):
    with ast.clone(tmp_path / "a", keep=True):
        pass
    shutil.move(tmp_path / "a", tmp_path / "b")
    w = Ast.open(tmp_path / "b")
    assert w.flags == [f"-I{tmp_path}/b/inc"]
    assert first(w, "CompoundAssignmentOperator").children[1].value == 2


def test_open_requires_a_clone(root):
    with pytest.raises(FileNotFoundError):
        Ast.open(root)


def test_clone_metadata_is_not_copied_into_new_clones(ast, tmp_path):
    with ast.clone(tmp_path / "a", keep=True) as a:
        with a.clone(tmp_path / "b", keep=True) as b:
            meta = json.loads((tmp_path / "b" / ".artisan" / "ast.json").read_text())
            assert meta["flags"] == ["-Iinc"]


# ------------------------------------------------------------ export
def test_export_original_and_clone(ast, tmp_path, root):
    out = ast.export(tmp_path / "out")
    assert open(os.path.join(out, "main.cpp")).read() == (root / "main.cpp").read_text()
    assert os.path.isfile(os.path.join(out, "data", "input.txt"))
    with pytest.raises(FileExistsError):
        ast.export(tmp_path / "out")
    with ast.clone() as w:
        w.module.weave("before", "// exported\n")
        with pytest.raises(StateError):
            w.export(tmp_path / "out2")
        w.commit()
        out2 = w.export(tmp_path / "out2")
    assert "// exported" in open(os.path.join(out2, "main.cpp")).read()
    assert not os.path.exists(os.path.join(out2, ".artisan"))
    ast.export(tmp_path / "out", overwrite=True)


# ------------------------------------------------------------ discarded clones
def test_discarded_clone_refuses_work(ast):
    w = ast.clone()
    w.discard()
    with pytest.raises(StateError):
        w.module.weave("before", "x")
    with pytest.raises(StateError):
        w.clone()
    with pytest.raises(StateError):
        w.exec()


def test_repr(ast):
    assert "original" in repr(ast)
    with ast.clone() as w:
        assert "clone" in repr(w)
