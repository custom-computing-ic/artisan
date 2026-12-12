# Tests

Run inside the activated Artisan environment (libclang, `clang-format`, compiler flags):

```bash
python -m pip install pytest
python -m pytest tests
```

Each test works in its own temporary project folder (`project` and `example_project`
fixtures in `conftest.py`), so files in the repository are never touched.

| File | Covers |
|------|--------|
| `test_loading.py` | `Ast(...)`, `Ast.from_cmdline`, flags, `std=`, `ARTISAN_CXXFLAGS`, include paths, languages, `ParseError` |
| `test_tree.py` | node index (templates, inline structs, unexposed nodes), queries, `find`, statements, `enclosing_stmt`/`enclosing_block`, tokens |
| `test_macros.py` | macro-expanded nodes, `node.value`, `node.macro`, weaving around and inside expansions |
| `test_lifecycle.py` | read-only originals, `clone`/`with`/`keep`/`Ast.open`, include remapping, `export`, `discard`, state errors |
| `test_weave.py` | the five positions, the statement rule, conflicts, preview, atomic `commit`, stale nodes, tracking |
| `test_pragmas.py` | token-based collection (unknown pragmas), `next`/`scope`, node views, IDs and `ast[id]`, `tree()`, weaving (own lines and `inline=True`), staleness after commit, formatting |
| `test_stats.py` | `stats()`: edit tracking from code 0 (inserts, replacements, retyping, deletion, overwritten weaves, clones of clones, `Ast.open`, 2.1 clones) |
| `test_exec.py` | `exec`, environment, `ExecResult`, the trace file, the C++ runtime header |
| `test_misc.py` | public API, logging, no `chdir`, repr/help |
| `test_examples_*.py` | behaviour exercised by the examples in `examples/` |

Tests that need `make` or a compiler (`ARTISAN_CXX`) are skipped when those are unavailable.
