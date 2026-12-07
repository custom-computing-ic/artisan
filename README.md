# Artisan

**Python metaprogramming for C and C++.** Artisan uses Clang to parse your
code into a graph you can query, rewrites it with plain text edits that Clang
checks again, and builds and runs the result so you can measure it.
All of this from short Python scripts.

```python
from artisan import Ast
import artisan.weaver as weaver

ast = Ast("main.cpp")

# query: find every loop, and the function it is in
for row in ast.query("fn{FunctionDecl} => loop{ForStmt}"):
    print(row.fn.name, row.loop.location)

# instrument: print each function's name when it is called
with ast.clone() as w:                      # changes are made on a copy
    for row in w.query("fn{FunctionDecl}", where=lambda fn: fn.body):
        row.fn.body.weave(weaver.BEGIN, f'printf("{row.fn.name}\\n");')
    w.commit()                              # apply the changes; Clang checks them
    print(w.unparse())
```

```cpp
void init()
{
  printf("init\n");
  for (int i = 0; i < N; i++)
  ...
```

Your files are never touched: changes happen in a clone, a formatted copy of
the project.

Used for performance analysis and tuning, source-to-source transformation,
instrumentation and tracing, hardware design flows (e.g. HLS), and compiler
and program analysis research.

---

## Why Artisan

### Query code like a graph

Describe the pattern you want and get a table of matches. You can follow
nesting (`=>`), limit distance, and filter with Python predicates.

```python
rows = ast.query("fn{FunctionDecl} => outer{ForStmt} => inner{ForStmt}",
                 where=lambda outer: outer.is_outermost())
for row in rows:
    print(row.fn.name, row.outer.location, row.inner.location)
```

Nodes know their construct: `loop.body`, `loop.condition`, `call.name`,
`ref.decl`, `ref.shape`, `fn.signature`, `node.enclosing_stmt` and more.

### Rewrite safely

- **Originals are read-only.** Analysis can never damage your sources.
- **Clones** are formatted copies of the whole project. Use them in a
  `with` block, keep them as versions, or export them.
- **One weave method** with five positions: `BEFORE`, `AFTER`, `BEGIN`, `END`
  and `REPLACE`. A statement includes its `;`. Conflicting edits are refused.
- **Atomic commits.** Edits are applied, formatted and re-parsed by Clang. If
  any file fails to parse, nothing is written. Nodes can be tracked across
  commits.

### See through macros

Clang preprocesses the code, so the tree is what the compiler compiles. Artisan
also remembers what you wrote:

```python
# for (int i = 0; i < N; i++)   with   #define N 1000
bound = loop.condition.children[1]
bound.unparse(), bound.value, bound.macro      # ('N', 1000, 'N')
```

Constant values come through macros, `constexpr` and `sizeof`. Macro uses can
be found (`node.is_macro_use`), woven or redefined.

### Any pragma, including the ones Clang ignores

HLS, OpenMP or your own: every `#pragma` is collected from the source with
its exact text and linked to the code it applies to.

```python
for p in ast.pragmas:
    print(p.text, p.words, p.next, p.scope)    # e.g. '#pragma HLS PIPELINE II=1'
loop.inner_pragmas                             # pragmas inside the loop's body
```

Pragmas can be replaced, removed or added like any other code.

### Measure, then decide

`exec()` builds and runs a clone with `make`. A standard-library-only C++
header (`#include <artisan>`) records events, timers and memory sizes. They
come back to Python as a list of dicts, so a metaprogram can instrument the
code, run it, read the results and transform the code again.

This script times every outermost loop:

```python
from artisan import Ast
import artisan.weaver as weaver

ast = Ast("main.cpp")

with ast.clone() as w: # work on a formatted copy of the project
    w.module.weave(weaver.BEFORE, "#include <artisan>\n")
    for row in w.query("fn{FunctionDecl} => loop{ForStmt}",
                       where=lambda loop: loop.is_outermost()):
        row.loop.weave(weaver.BEFORE, "{ double ms; { artisan::Timer t(ms);\n")
        row.loop.weave(weaver.AFTER, '\n} artisan::trace("loop", {{"fn", "%s"}, {"ms", ms}}); }\n'
                                     % row.fn.name)
    w.commit()  # apply, format and re-parse: still valid C++
    result = w.exec()  # build and run with make

print(result.trace)
# [{'event': 'loop', 'fn': 'init', 'ms': 1.13}, {'event': 'loop', 'fn': 'reduce', 'ms': 0.63}]
```

### Any language Clang parses

C, C++, CUDA, OpenCL and HIP, configured with ordinary compiler flags:
`Ast("main.cpp", flags=["-Iinclude", "-DN=64"], std="c++17")` or
`Ast.from_cmdline("main.cpp -Iinclude -DN=64")`.

---

## Learn Artisan

- **[The Artisan primer](artisan-primer.md)** is the complete guide, from a
  first metaprogram to a worked profiling example. Jump to:
  [querying](artisan-primer.md#4-querying) ·
  [originals and clones](artisan-primer.md#5-originals-and-clones) ·
  [weaving](artisan-primer.md#6-weaving) ·
  [macros](artisan-primer.md#7-macros) ·
  [pragmas](artisan-primer.md#8-pragmas) ·
  [running code](artisan-primer.md#9-running-code) ·
  [pitfalls](artisan-primer.md#11-pitfalls) ·
  [quick reference](artisan-primer.md#12-quick-reference)
- **[Examples](examples/README.md)** are small runnable scripts, from first
  queries to instrumentation, macros, pragmas and profiling. Run them all with
  `python examples/run_examples.py`.
- **[CHANGELOG](CHANGELOG.md)** lists what is new in 2.0.

---

## Installation

### Development environment

From the repository root, create a Conda development environment:

```bash
bash conda/create-conda-env.sh
```

To activate the environment:

```bash
conda activate artisan
```

The script installs Artisan in editable mode. Pass a name to use a different
environment, for example `bash conda/create-conda-env.sh artisan-dev`.

Alternatively, create the environment and install its activation scripts in
two steps:

```bash
conda env create -f environment.yml
bash conda/recipe/post-install.sh artisan
```

Then activate it with `conda activate artisan`.

### Use the published Conda package

For a published build, create an environment with the package:

```bash
conda create -n my-artisan -c ckiddo74 -c conda-forge python=3.12 artisan=2.0
conda activate my-artisan
```

Alternatively, add `artisan` to your project's `environment.yml` with the
`ckiddo74` and `conda-forge` channels. Choose a Python version supported by
the published builds.

---

## Try it

With the environment activated, from the repository root:

**1. Run the tests** (about 20 seconds):

```bash
python -m pip install pytest
python -m pytest tests                    # everything
python -m pytest tests/test_macros.py     # one feature
python -m pytest tests -k pragma          # tests whose name matches
```

The suite covers loading, the tree, queries, macros, pragmas, weaving,
commits, clones and execution, including the C++ runtime. Tests that need
`make` or a compiler are skipped when those are unavailable. See
[tests/README.md](tests/README.md) for what each file covers.

**2. Run all the examples**. Each one runs in a temporary copy of its folder:

```bash
python examples/run_examples.py
```

Choose which ones to run in `examples/examples.yml` (`include`/`exclude`
patterns such as `intermediate/*`).

**3. Try one example by hand.** Examples read the code next to them, so run
them from their folder:

```bash
cd examples/intro/query
python query1.py                          # find and print loops
```

A suggested path:

| Step | Example | Shows |
|---|---|---|
| 1 | `intro/query/` | finding code patterns |
| 2 | `intro/loop/`, `intro/functions/` | properties of loops and functions |
| 3 | `intermediate/instrumentation/` | weaving code on a clone |
| 4 | `intermediate/macros/` | macros: values, uses, configuration, weaving |
| 5 | `intermediate/pragmas/` | pragmas and the code they apply to |
| 6 | `workflow/` | clones, versions and commits, step by step |
| 7 | `advanced/exec/` | instrument, build, run and read the trace |

Running an example never modifies its folder: changes happen in clones, which
live in temporary folders. [examples/README.md](examples/README.md) lists
every example.

---

## Project Structure

```
artisan/
├── artisan/                  # the Python package
│   ├── ast.py                # Ast: load, query, clone, commit, export, exec
│   ├── cnode.py              # nodes: structure, values, unparse, weave
│   ├── weaver.py             # weave positions and pending edits
│   ├── pragma.py             # pragma collection
│   ├── source_manager.py     # parsing and the node index
│   ├── query.py              # the query language
│   ├── execution.py          # running clones and reading the trace
│   └── assets/cpp/include/   # the C++ runtime header (<artisan>)
├── examples/                 # runnable examples
├── tests/                    # pytest suite
├── conda/                    # Conda build and environment files
├── artisan-primer.md         # the guide
└── CHANGELOG.md
```

---

## License

This project is licensed under the terms of the included [LICENSE](LICENSE) file.

## Contributing

Contributions are welcome. Open an issue or a pull request for bug fixes,
improvements or new ideas.

## Acknowledgements

Artisan is designed as a research-friendly platform, drawing inspiration from
compiler infrastructures and graph-based program analysis tools.
