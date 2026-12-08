"""Loading code: constructor, command lines, flags, languages and parse errors."""
import os

import pytest

from artisan import Ast, ParseError
from artisan import cmdline
from conftest import first, all_of


# ------------------------------------------------------------ command line helpers
def test_split_cmdline_separates_sources_and_flags():
    sources, flags = cmdline.split_cmdline('a.cpp "dir with space/b.cpp" -Iinc -I other -DN=4 -D M=2 -x c++ -std=c++20')
    assert sources == ["a.cpp", "dir with space/b.cpp"]
    assert flags == ["-Iinc", "-I", "other", "-DN=4", "-D", "M=2", "-x", "c++", "-std=c++20"]


def test_split_cmdline_does_not_sniff_extensions():
    sources, flags = cmdline.split_cmdline("kernel.hip main.weird")
    assert sources == ["kernel.hip", "main.weird"]
    assert flags == []


def test_split_cmdline_value_flag_without_value():
    with pytest.raises(ValueError):
        cmdline.split_cmdline("a.cpp -I")


def test_absolute_paths_for_separate_and_joined_flags(tmp_path):
    flags = cmdline.absolute_paths(["-Iinc", "-I", "x", "-isystem", "sys", "-include", "h.h",
                                    "-isystemjoined", "-DN=1", "-I/abs"], str(tmp_path))
    assert flags == [f"-I{tmp_path}/inc", "-I", f"{tmp_path}/x", "-isystem", f"{tmp_path}/sys",
                     "-include", f"{tmp_path}/h.h", f"-isystem{tmp_path}/joined", "-DN=1", "-I/abs"]


def test_remap_and_relative_paths():
    flags = ["-I/p/inc", "-I", "/p/a/b", "-I/elsewhere", "-DX=/p/inc"]
    assert cmdline.remap_paths(flags, "/p", "/q") == ["-I/q/inc", "-I", "/q/a/b", "-I/elsewhere", "-DX=/p/inc"]
    assert cmdline.relative_paths(flags, "/p") == ["-Iinc", "-I", "a/b", "-I/elsewhere", "-DX=/p/inc"]


def test_paths_with_common_prefix_are_not_remapped():
    assert cmdline.remap_paths(["-I/p2/inc"], "/p", "/q") == ["-I/p2/inc"]


# ------------------------------------------------------------ constructor
SIMPLE = {"main.cpp": "int main() { return N; }\n"}


def test_no_arguments_is_an_error():
    with pytest.raises(TypeError):
        Ast()


def test_empty_sources_is_an_error():
    with pytest.raises(ValueError):
        Ast([])


def test_sources_string_list_and_pathlike(project):
    root = project({"a.cpp": "int a();\n", "b.cpp": "int b();\n"})
    assert [s.name for s in Ast("a.cpp").sources] == ["a.cpp"]
    assert [s.name for s in Ast(["a.cpp", "b.cpp"]).sources] == ["a.cpp", "b.cpp"]
    assert [s.name for s in Ast(root / "b.cpp").sources] == ["b.cpp"]


def test_duplicate_sources_are_loaded_once(project):
    project({"a.cpp": "int a();\n"})
    assert len(Ast(["a.cpp", "./a.cpp"]).sources) == 1


def test_missing_source(project):
    project({"a.cpp": "int a();\n"})
    with pytest.raises(FileNotFoundError):
        Ast("missing.cpp")


def test_flags_define_and_include(project):
    project({"main.cpp": '#include "k.h"\nint main() { return N + K; }\n', "inc/k.h": "#define K 2\n"})
    ast = Ast("main.cpp", flags=["-Iinc", "-DN=3"])
    ret = first(ast, "ReturnStmt")
    assert ret.children[0].value == 5


def test_from_cmdline(project):
    project({"main.cpp": "int main() { return N; }\n", "other.cpp": "int o();\n"})
    ast = Ast.from_cmdline("main.cpp other.cpp -D N=7")
    assert [s.name for s in ast.sources] == ["main.cpp", "other.cpp"]
    assert ast.flags == ["-D", "N=7"]
    assert first(ast, "ReturnStmt").children[0].value == 7


def test_from_cmdline_rejects_non_strings():
    with pytest.raises(TypeError):
        Ast.from_cmdline(["main.cpp"])


def test_relative_include_paths_follow_the_current_directory(project, monkeypatch):
    root = project({"src/main.cpp": '#include "k.h"\nint v = K;\n', "src/inc/k.h": "#define K 1\n"})
    ast = Ast("src/main.cpp", flags=["-Isrc/inc"])
    assert ast.flags == [f"-I{root}/src/inc"]
    monkeypatch.chdir(root / "src")          # flags were made absolute at load time
    assert Ast(root / "src/main.cpp", flags=ast.flags).sources[0].module is not None


def test_parse_error_has_diagnostics(project):
    project({"bad.cpp": "int main() { return undefined_symbol; }\n"})
    with pytest.raises(ParseError) as info:
        Ast("bad.cpp")
    assert info.value.srcname == "bad.cpp"
    assert any("undefined_symbol" in d and ":1:" in d for d in info.value.diagnostics)


def test_parse_error_paths_are_relative_to_the_workdir(project):
    project({"src/bad.cpp": '#include "k.h"\nint v = K + undefined_symbol;\n', "src/k.h": "#define K 1\nint h = nope;\n"})
    with pytest.raises(ParseError) as info:
        Ast("src/bad.cpp", workdir=".")
    assert info.value.srcname == "src/bad.cpp"
    assert any(d.startswith("src/bad.cpp:2:") for d in info.value.diagnostics)
    assert any(d.startswith("src/k.h:2:") for d in info.value.diagnostics)   # headers too


def test_parse_error_paths_outside_the_workdir_stay_absolute(project):
    root = project({"inc/k.h": "int h = nope;\n", "src/a.cpp": '#include "k.h"\n'})
    with pytest.raises(ParseError) as info:
        Ast("src/a.cpp", flags=["-Iinc"])
    assert any(d.startswith(f"{root}/inc/k.h:1:") for d in info.value.diagnostics)


def test_commit_parse_error_paths_are_relative_to_the_clone(project):
    project({"main.cpp": "int f() { return 0; }\n"})
    with Ast("main.cpp").clone() as w:
        first(w, "ReturnStmt").weave("before", "this is not C++;")
        with pytest.raises(ParseError) as info:
            w.commit()
        assert info.value.diagnostics[0].startswith("main.cpp:")


def test_warnings_are_not_errors(project):
    project({"w.cpp": "int f() { int unused; return 0; }\n"})
    Ast("w.cpp", flags=["-Wall"])


# ------------------------------------------------------------ defaults and standard
def test_default_flags_come_from_artisan_cxxflags(project, monkeypatch):
    project({"main.cpp": "int main() { return N; }\n"})
    monkeypatch.setenv("ARTISAN_CXXFLAGS", "-DN=11")
    assert first(Ast("main.cpp"), "ReturnStmt").children[0].value == 11
    with pytest.raises(ParseError):
        Ast("main.cpp", defaults=False)


def test_user_flags_win_over_default_include_paths(project, monkeypatch):
    root = project({"main.cpp": '#include "k.h"\nint v = K;\n', "mine/k.h": "#define K 1\n", "env/k.h": "#define K 2\n"})
    monkeypatch.setenv("ARTISAN_CXXFLAGS", f"-I{root}/env")
    assert first(Ast("main.cpp", flags=["-Imine"]), "VarDecl").value == 1


def test_artisan_cxxstd_is_ignored(project, monkeypatch):
    project({"main.cpp": "int main() { return __cplusplus; }\n"})
    monkeypatch.setenv("ARTISAN_CXXSTD", "c++11")
    assert first(Ast("main.cpp"), "ReturnStmt").children[0].value != 201103


def test_std_option(project):
    project({"main.cpp": "int main() { return __cplusplus; }\n"})
    assert first(Ast("main.cpp", std="c++20"), "ReturnStmt").children[0].value == 202002
    assert first(Ast("main.cpp", std="c++11"), "ReturnStmt").children[0].value == 201103
    assert Ast("main.cpp", std="c++20").std == "c++20"


# ------------------------------------------------------------ languages
def test_c_and_cpp_follow_the_extension(project):
    code = "int class = 1;\n"            # valid C, invalid C++
    project({"a.c": code, "a.cpp": code})
    assert first(Ast("a.c"), "VarDecl").name == "class"
    with pytest.raises(ParseError):
        Ast("a.cpp")


def test_c_default_standard_is_not_forced_to_cpp(project, monkeypatch):
    monkeypatch.setenv("ARTISAN_CXXSTD", "c++17")
    project({"a.c": "int f(void) { return __STDC_VERSION__; }\n"})
    assert first(Ast("a.c"), "ReturnStmt").children[0].value >= 201710


def test_h_sources_are_c_unless_told_otherwise(project):
    project({"k.h": "struct S { int f() { return 1; } };\n"})
    with pytest.raises(ParseError):
        Ast("k.h")
    assert first(Ast("k.h", flags=["-x", "c++"]), "CxxMethod").name == "f"


def test_multiple_languages_in_one_ast(project):
    project({"a.c": "int ca(void) { return 1; }\n", "b.cpp": "namespace n { int cb() { return 2; } }\n"})
    ast = Ast(["a.c", "b.cpp"])
    assert {f.name for f in all_of(ast, "FunctionDecl")} == {"ca", "cb"}


# ------------------------------------------------------------ workdir
def test_workdir_defaults_to_common_folder(project):
    root = project({"src/a/x.cpp": "int x;\n", "src/b/y.cpp": "int y;\n"})
    ast = Ast(["src/a/x.cpp", "src/b/y.cpp"])
    assert ast.workdir == str(root / "src")
    assert [s.name for s in ast.sources] == ["a/x.cpp", "b/y.cpp"]
    assert ast.sources["a/x.cpp"] is ast.sources[0]


def test_explicit_workdir(project):
    root = project({"src/x.cpp": "int x;\n"})
    ast = Ast("src/x.cpp", workdir=".")
    assert ast.workdir == str(root)
    assert ast.sources[0].name == "src/x.cpp"


def test_workdir_must_contain_sources(project, tmp_path):
    project({"x.cpp": "int x;\n"})
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(ValueError):
        Ast("x.cpp", workdir=str(other))
    with pytest.raises(FileNotFoundError):
        Ast("x.cpp", workdir=str(tmp_path / "nope"))


def test_module_property_requires_one_source(project):
    project({"a.cpp": "int a;\n", "b.cpp": "int b;\n"})
    assert Ast("a.cpp").module.entity == "Module"
    with pytest.raises(ValueError):
        Ast(["a.cpp", "b.cpp"]).module


def test_source_lookup_errors(project):
    project({"a.cpp": "int a;\n"})
    ast = Ast("a.cpp")
    with pytest.raises(KeyError):
        ast.sources["b.cpp"]
    with pytest.raises(KeyError):
        ast[10 ** 6]


def test_original_is_never_written(project):
    root = project({"a.cpp": "int   a  ;   // spacing kept\n"})
    before = (root / "a.cpp").read_text()
    ast = Ast("a.cpp")
    with ast.clone() as w:
        w.module.weave("before", "// x\n")
        w.commit()
    assert (root / "a.cpp").read_text() == before
    assert ast.unparse() == before
