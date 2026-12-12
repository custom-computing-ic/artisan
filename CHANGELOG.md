# Changelog

## 2.2

- Edit tracking: `clone.stats()` returns token counts from code 0 (the clone as `clone()` first wrote it) to the latest commit: `original` (tokens of code 0), `woven` (tokens of the current code that weaves wrote and that survive), `deleted` (code-0 tokens that a replacement removed) and `retyped` (woven tokens that reproduce the code-0 tokens they replaced, aligned within each replacement by longest common subsequence). Tokens are libclang's, without comments. Counts are taken at `commit()`, follow the code through the edits and clang-format exactly (as `commit(track=)` does for nodes), carry over to a clone of a clone, and are saved in `.artisan/`. `stats()` on an original raises `StateError`.
- `.artisan/ast.json` is version 3 (adds the tracking). `Ast.open()` still opens a 2.1 clone, whose `stats()` raises `StateError`; it refuses a clone written by a newer Artisan.
- Example `examples/advanced/stats`: annotating a loop versus retyping its function body.

## 2.1

- `commit()` renumbers the nodes from 0 in source order, as loading the files does: the same code always has the same node IDs. Every node queried before a commit is stale, including nodes of unchanged sources (`commit(track=...)` follows them). Graph-level properties (`ast.pmap[key]`) are kept.
- `ParseError` diagnostics give file names relative to the workdir; files outside it keep their absolute path.
- Woven code goes on its own lines by default (a newline before and after it; the commit formats them): a woven `#pragma` or `// comment` can no longer absorb the code that follows it, which before could happen silently. `weave(pos, code, inline=True)` (nodes and pragmas) inserts exactly as given, as 2.0 did. No newlines are added to a `MacroDefinition` replacement or to a removal.
- Pragma IDs: `p.id` is `'p<k>@<module id>'` (the k-th pragma of the source whose module node has that ID), and `ast['p2@0']` returns the pragma. Like node IDs, pragma IDs depend only on the code and the source order, and `commit()` renumbers them.
- Stale pragmas: `p.is_stale`; after a commit, `p.text` and `p.weave` on a pragma from before it raise `StateError` (in 2.0, `p.text` silently read the new code at the old offsets).
- `ast.tree()` / `node.tree()` list pragmas in the block that contains them, in source order (`p2@0:Pragma p.cpp:6 #pragma ...`).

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
