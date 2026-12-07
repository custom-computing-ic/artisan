# Changelog

## 2.0

- `Ast(sources, flags=[...], std=..., defaults=True, workdir=...)` and `Ast.from_cmdline(str)`. No implicit `sys.argv`; any language libclang supports.
- Requires heterograph 2.2 (queries can nest inside predicates).
- Only `ARTISAN_CXXFLAGS` is read from the environment (as defaults; `defaults=False` turns it off).
- Originals are read-only; changes are made on clones (`with ast.clone() as w:`). `clone(name=, keep=, overwrite=False)`, `Ast.open(dir)`, `export(dir)`, `discard()`.
- Clones are formatted with clang-format (braces added to every body); pragma text is kept as written.
- `commit()` re-parses and writes the clone's files atomically; `commit(track=nodes)` follows nodes using exact offset maps.
- Weaving: `node.weave(pos, code)` with positions `BEFORE`, `AFTER`, `BEGIN`, `END`, `REPLACE` from `artisan.weaver` (or plain strings). A statement's extent includes its `;`. Overlapping edits raise `WeaveError`.
- `node.enclosing_stmt`, `node.enclosing_block`, `node.is_stmt`, `node.start`, `node.end`.
- Macros: Clang does all preprocessing; nodes from macros are kept, with `node.value`, `node.macro` and `node.is_macro_use`; nodes inside an expansion unparse as the macro use, and `ast.find` returns the macro use.
- Pragmas: always collected; `p.text`, `p.words`, `p.next`, `p.scope`, `node.pragmas`, `node.inner_pragmas`.
- `exec(cmd=None)` returns an `ExecResult` (`returncode`, `output`, `trace`); the C++ runtime writes JSON lines with `artisan::trace(...)`. The runtime needs only the standard library.
- Messages go through the `artisan` logger, quiet by default (`artisan.verbose()`).
- `node.range` is computed from `node.start`/`node.end`: one extent, including a statement's `;`.
- Fixed: duplicated nodes (e.g. `struct X {...} x;`), wrong lookups from cursor hash collisions, dropped macro-expanded nodes, parse errors exiting the process, `os.chdir` during parsing, and queries failing when a predicate used `fn.body`, `fn.signature` or another query (queries now nest).
- Removed: `Action`, `instrument()`, `sync()`, `align`, `parse=False`, `export_to`, the pcpp preprocessor, attribute parsing, zmq reporting, `ARTISAN_CXXSTD` and `ARTISAN_CXXFLAGS_FE`.

## 1.5

- Added Linux and Apple Silicon macOS support with Conda Clang 21.1.8.
- Updated the development environment to Heterograph 2.1 and Python 3.11 or newer.
- Adapted the Conda recipe to build a single noarch package and added an environment creation script.
- Fixed profiler compilation, runtime library lookup, and report handling when a program fails.
- Updated token and attribute handling for Clang 21.
- Renamed `tutorial/` to `examples/` and added a configurable example runner.

## 1.0

- Initial commit
