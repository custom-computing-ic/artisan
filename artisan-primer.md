# Writing Artisan Metaprograms

Artisan is a Python framework for analysing and rewriting C and C++ programs
(and any other language libclang parses: CUDA, OpenCL, HIP). It uses Clang to
parse source code into a semantic syntax tree, exposes the tree as a graph of
Python objects, and provides a query language to find code constructs.

Artisan never edits Clang's tree directly. A change is recorded as a text edit
on the source (an insertion, or a replacement of a range). When you commit,
Artisan applies the edits, formats the result, and asks Clang to parse it
again, so the tree is always one Clang produced from real code.

```text
C/C++ files ──parse──▶ original Ast (read-only: query and analyse)
                            │
                          clone()  formatted copy in its own folder
                            ▼
                        clone Ast ──query──▶ nodes ──weave()──▶ pending edits
                            ▲                                        │
                            └───────────── commit() ◀───────────────┘
                                 apply edits, format, re-parse, write files
                            │
                          exec()  build and run; read the trace
                            ▼
                        ExecResult (returncode, output, trace)
```

Contents:

1. A first metaprogram
2. Loading code
3. The tree
4. Querying
5. Originals and clones
6. Weaving
7. Macros
8. Pragmas
9. Running code
10. Worked example: profiling loops
11. Pitfalls
12. Quick reference

---

## 1. A first metaprogram

```cpp
// main.cpp
#define N 16

int sum(int *x) {
  int s = 0;
  for (int i = 0; i < N; i++)
    s += x[i];
  return s;
}
```

```python
from artisan import Ast
from artisan.weaver import *    # BEFORE, AFTER, BEGIN, END, REPLACE

ast = Ast("main.cpp")

# analysis: the original ast is read-only
for row in ast.query("loop{ForStmt}"):
    bound = row.loop.condition.children[1]
    print(row.loop.location, "runs", bound.value, "times")   # main.cpp:6:3 runs 16 times

# transformation: on a clone
with ast.clone() as w:
    loop = w.query("loop{ForStmt}")[0].loop
    loop.weave(BEFORE, "// hot loop\n")
    w.commit()
    print(w.unparse())
```

The clone is a copy of the project folder in a temporary directory. It is
formatted with clang-format, so the loop body above gains braces. When the
`with` block ends, the folder is deleted.

---

## 2. Loading code

### 2.1 Sources and flags

```python
Ast("main.cpp")
Ast(["fib.cpp", "gcd.cpp"], flags=["-Iinclude", "-DN=4"], std="c++20")
Ast.from_cmdline("fib.cpp gcd.cpp -Iinclude -DN=4")
```

| Argument | Meaning |
|---|---|
| `sources` | a path or a list of paths |
| `flags` | compiler flags, as a list. Relative include paths (`-I`, `-isystem`, `-include`, ...) are relative to the current directory |
| `std` | language standard, e.g. `"c++20"`, `"c11"`. Default: Clang's default for the language (`gnu++17` for C++, `gnu17` for C) |
| `defaults` | add the flags in `$ARTISAN_CXXFLAGS` (default `True`) |
| `workdir` | the project folder (default: the folder that contains all sources) |

`Ast.from_cmdline` splits a command line: arguments starting with `-` are
flags (a flag such as `-I`, `-D` or `-x` takes the next argument as its
value when written separately); every other argument is a source.

### 2.2 Languages

Clang chooses the language from each file's extension:

| Extension | Language |
|---|---|
| `.c`, `.h` | C |
| `.cpp`, `.cc`, `.hpp`, `.hh` | C++ |
| `.cu` | CUDA |
| `.cl` | OpenCL |
| `.hip` | HIP |

A `.h` source is parsed as C. To parse it as C++, pass `flags=["-x", "c++"]`.
CUDA, OpenCL and HIP code needs the corresponding toolkit headers and flags
(for example `--cuda-path` or `-nocudalib` for CUDA).

### 2.3 The environment

Activating the Artisan Conda environment sets:

| Variable | Read by Artisan | Used by builds |
|---|---|---|
| `ARTISAN_CXXFLAGS` | yes: default parse flags | yes: compile flags |
| `ARTISAN_CXX` | no | the compiler (Conda's `clang++`) |
| `ARTISAN_LDFLAGS` | no | link flags |

`ARTISAN_CXXFLAGS` holds the include paths of the compiler and of the Artisan
runtime header, so Artisan parses with the same headers the program is built
with. These flags are added after yours, so your `-I` paths take precedence.
Use `defaults=False` to leave them out. It is the only variable Artisan reads:
`ARTISAN_CXX` and `ARTISAN_LDFLAGS` are for build files only (section 9.2).

It also puts two command-line tools on `PATH`:

- `stage <sources> [flags] [--tree] [--view] [--loopback DIR]` parses a
  program and prints its tree, opens the viewer, or writes the parsed sources
  back to `DIR` as a round-trip check.
- `entities [pattern] [-v]` lists the node entities matching a pattern (e.g.
  `"For*"`); `-v` shows their properties.

### 2.4 Errors

If Clang reports an error, the constructor raises `ParseError`:

```python
from artisan import Ast, ParseError

try:
    ast = Ast("broken.cpp")
except ParseError as e:
    print(e.srcname)
    for d in e.diagnostics:      # "file:line:col: error: message"
        print(d)
```

File names in diagnostics are relative to the workdir (like source names);
files outside it, such as headers found through `-I`, keep their absolute path.

A missing source raises `FileNotFoundError`. Warnings are ignored.

### 2.5 Progress messages

Artisan is quiet by default. Its messages (loading, cloning, committing) go
through the standard `logging` logger named `artisan`:

```python
import artisan
artisan.verbose()          # print them to stderr
artisan.verbose(False)     # quiet again
```

---

## 3. The tree

### 3.1 Sources and modules

An `Ast` holds one or more sources. Each source has a module: the root node of
its tree, with entity `Module`.

```python
ast = Ast(["gcd.cpp", "fib.cpp"])

for source in ast.sources:
    print(source.name, len(source.cnodes), source.module.id)

ast.sources[0]            # by position
ast.sources["gcd.cpp"]    # by name (relative to the workdir)
ast.module                # the module, when there is exactly one source
```

`source.text` is the source code the tree was parsed from.

### 3.2 Nodes and entities

Every construct is a node (`CNode`):

```python
node.id          # integer, unique in this ast
node.entity      # e.g. "ForStmt"
node.location    # main.cpp:5:3
node.range       # the same extent as line/column: main.cpp:5:[3➼12]
node.tag         # identifier built from file, entity and location
node.depth       # depth in the tree
node.spelling    # Clang's spelling (e.g. a declaration's name)
node.type        # Clang type (clang.cindex.Type) or None
```

`ast[id]` returns the node with that id (pragmas have string IDs, section 8.1).

Entities form a hierarchy. A `ForStmt` is also a `loop`, a `stmt` and a
`node`:

```python
node.ancestry           # ['ForStmt', 'loop', 'stmt', 'node']
node.isentity("loop")   # True
```

Concrete entities are Clang's cursor kinds in CamelCase (`FunctionDecl`,
`VarDecl`, `ForStmt`, `IfStmt`, `CallExpr`, `DeclRefExpr`, `BinaryOperator`,
...). The high-level entities are `decl`, `stmt`, `expr`, `loop`, `op` and
`node`.

### 3.3 Navigation

```python
node.parent
node.children
node.num_children
node.child(0)
node.ancestors
node.descendants
node.is_outermost()     # no ancestor of the same entity
node.is_innermost()     # no descendant of the same entity

ast.tree()              # print the whole tree
node.tree(depth=2)      # print a subtree
```

`tree` also lists each pragma (section 8) in the block that contains it, in
source order, e.g. `├─ p2@0:Pragma p.cpp:6 #pragma HLS PIPELINE II=1`.

The tree describes containment, not control flow or data flow.

Two helpers find the context of a node, for weaving:

```python
node.enclosing_stmt     # the node if it is a statement, else its nearest statement ancestor
node.enclosing_block    # the node if it is a { } block, else its nearest block ancestor
```

Both return `None` when there is none (for example, a global declaration has
no enclosing block).

### 3.4 Construct-specific properties

| Entity | Properties |
|---|---|
| declarations | `name`, `is_local`, `is_global` |
| `FunctionDecl` | `signature` (`.rettype`, `.params`), `body` (`None` without a definition) |
| `CallExpr` | `name`, `args`, `is_operator` |
| `ForStmt` | `init`, `condition`, `increment`, `body` |
| `WhileStmt`, `DoStmt` | `condition`, `body` |
| `IfStmt` | `condition`, `body`, `elsebody` |
| `DeclRefExpr` | `name`, `decl`, `shape`, `access` (`.is_used`, `.is_def`) |
| operators | `symbol` |

### 3.5 Statements and extents

A node covers a range of its module's text: `node.start` and `node.end` are
byte offsets. One rule decides where a node ends:

> A node that is a **statement** (an element of a `{ }` block, of the file,
> of a namespace or of a record, or the body of a loop, `if` or `switch`)
> includes its trailing `;`. Any other node covers exactly its Clang extent.

`node.is_stmt` tells which case applies. For example, in `s = g(n) + 1;`, the
assignment is a statement and covers `s = g(n) + 1;`, while the call `g(n)` is
an expression and covers `g(n)`.

Clang has no separate node for an expression statement: the expression itself
is the statement.

`node.range` is the same extent written as line and column (the end column is
just past the last character), for people to read: `tree()` and the viewer
show it. `node.start`/`node.end` and `node.range` always agree. A node inside
a macro expansion covers the macro use (section 7.2).

### 3.6 Source text and tokens

```python
node.unparse()              # the node's source text, exactly as written
node.unparse(align=True)    # formatted with clang-format
ast.unparse()               # all sources

for t in node.tokens:       # Clang tokens of the node's text
    print(t.kind, t.spelling)
```

`unparse` slices the original text, so comments and spacing are kept.

### 3.7 Macros

Clang expands every macro while parsing, so the tree is the code the compiler
sees. `node.macro` names the macro a node comes from, `node.is_macro_use`
marks the node that stands for a macro use, and `node.value` evaluates
constants such as `N`. Section 7 covers macros in full.

### 3.8 Property maps

The ast is a heterograph `HGraph`, so arbitrary data can be attached to the
graph, nodes and edges:

```python
ast.pmap["experiment"] = "baseline"
ast.pmap[node.id]["cost"] = 12
ast.pmap[(parent.id, child.id)]["kind"] = "body"
```

---

## 4. Querying

A query matches a pattern of nodes and returns a table: one column per
identifier in the pattern, one row per match.

### 4.1 Matching one entity

```python
for row in ast.query("loop{ForStmt}"):
    print(row.loop.location)
```

The name before the braces is the column name. Without braces, the entity is
`node` (every node). High-level entities work too:

```python
ast.query("l{loop}")        # for, while and do loops
ast.query("d{decl}")        # declarations
```

### 4.2 Ancestry

`=>` means "is an ancestor of", at any depth:

```python
ast.query("fn{FunctionDecl} => loop{ForStmt}")
ast.query("fn{FunctionDecl} => outer{ForStmt} => inner{ForStmt}")
```

The second query returns every combination of nested loops.

### 4.3 Distance

A distance constrains the difference in depth:

```python
ast.query("fn{FunctionDecl} ={1}> body{CompoundStmt}")   # exactly 1 (direct child)
ast.query("outer{ForStmt} ={2}> inner{ForStmt}")         # exactly 2
ast.query("a{node} ={1,3}> b{node}")                     # between 1 and 3
```

### 4.4 Predicates

`where` filters matches with a Python function. Its parameter names select the
columns it receives:

```python
ast.query("fn{FunctionDecl} => loop{loop}",
          where=lambda fn, loop: fn.name == "compute" and loop.is_outermost())
```

### 4.5 Alternatives

```python
for row in ast.query("(e{expr}|d{decl})"):
    if row.e is not None: ...
    if row.d is not None: ...
```

Cells of the alternative that did not match are `None`.

### 4.6 Scoped queries

`node.query(...)` searches the node's subtree only. Two options constrain
depth relative to that node: `fd` for the first identifier, and `<name>d` for
the identifier `<name>`. Each takes a distance or a `(min, max)` pair, where
`None` means unbounded:

```python
fn.query("c{node}", fd=1)                  # direct children
fn.query("c{node}", fd=(0, 1))             # the function and its children
fn.query("f=>g=>h", fd=0, gd=(None, 2))    # g at most 2 below fn
```

### 4.7 Result sets

```python
results = ast.query("fn{FunctionDecl} => loop{loop}")
print(results)            # a table
len(results); results[0]

results.apply(RSet.distinct, target="fn")            # one row per function
results.apply(RSet.distinct, target=["src", "fn"])
results.apply(RSet.disjoint, target="loop")          # rows whose loops do not overlap
```

`RSet.disjoint` is useful before replacing nested constructs, since a
replacement may not overlap another edit (section 6.6).

---

## 5. Originals and clones

### 5.1 Two kinds of ast

| | Original | Clone |
|---|---|---|
| Created by | `Ast(...)`, `Ast.from_cmdline(...)` | `ast.clone()`, `Ast.open(dir)` |
| Files | your files, never written | its own folder |
| Query and analyse | yes | yes |
| Weave and commit | no (`WeaveError`) | yes |
| `exec()` | no | yes |

An original is the in-memory tree of your files as they were when loaded.
Later edits to the files on disk are not picked up.

### 5.2 Cloning

```python
with ast.clone() as w:                 # temporary folder, deleted at the end
    ...

with ast.clone("build/v1", keep=True) as w:   # a named folder, kept
    ...
w = Ast.open("build/v1")               # reopen a kept clone (editable, kept)
```

`clone(name=None, *, keep=False, overwrite=False)`:

- copies the whole workdir (headers, makefiles, data files) to `name`, or to
  a new temporary folder;
- formats every source with clang-format, adding braces to every `if`,
  `else`, `for`, `while` and `do` body (pragma lines are kept as written);
- updates include paths that point inside the workdir to the new folder;
- raises `FileExistsError` if `name` exists, unless `overwrite=True`;
- raises `StateError` if the ast has uncommitted changes.

Because the clone is formatted, its line numbers differ from the original's.
Query the clone, rather than reusing nodes of the original.

A clone of a clone works the same way, which is how you keep a version while
continuing to change another (section 5.4).

A clone stores its sources, flags and edit tracking (section 6.7) in
`.artisan/ast.json`, which is how `Ast.open` rebuilds it.

### 5.3 Ending a clone

- At the end of a `with` block, a clone made with `keep=False` deletes its
  folder.
- `w.discard()` deletes a clone's folder at any time.
- `w.export("out")` copies the clone's folder (without `.artisan/`) to `out`,
  for example to keep a result from a temporary clone. `export` also works on
  originals.

### 5.4 Backtracking

```python
with ast.clone() as v1:
    ...; v1.commit()
    with v1.clone() as v2:      # a copy of version 1
        ...; v2.commit()
    # v1 is unchanged here
```

---

## 6. Weaving

### 6.1 The weave method

```python
node.weave(pos, code)                 # on its own lines (the default)
node.weave(pos, code, inline=True)    # exactly as given
```

The position comes first. The positions live in `artisan.weaver`:

| `pos` | Where the code goes |
|---|---|
| `BEFORE` | just before the node |
| `AFTER` | just after the node (after its `;` if it is a statement) |
| `BEGIN` | just inside the node's `{` |
| `END` | just inside the node's `}` |
| `REPLACE` | instead of the node; `""` removes it |

Import them in whichever way reads best:

```python
from artisan.weaver import *            # BEFORE, AFTER, BEGIN, END, REPLACE
n.weave(BEGIN, "count++;")

import artisan.weaver as weaver         # if the names clash with yours
n.weave(weaver.BEGIN, "count++;")

from artisan.weaver import BEGIN, END   # only the ones you need
n.weave(END, "count++;")
```

The positions are members of `Weave`, a `StrEnum` exported by `artisan`, so
`BEGIN == "begin"` and a plain string works too: `n.weave("begin", ...)`.
`from artisan import *` brings in `Weave` but not the bare names. An unknown
position raises `WeaveError`.

```cpp
  /* before */
  for (...)
  { /* begin */
    ...
    /* end */ }
  /* after */
```

By default the code goes on its **own lines**: Artisan adds a newline before
and after it, and the commit's formatter re-indents it. A directive
(`#pragma`, `#define`, ...) or a `//` comment runs to the end of its line, so
without the newlines it would absorb the code that follows it:

```python
loop.weave(BEGIN, "#pragma HLS PIPELINE II=1")    # safe: no newlines needed
loop.weave(BEFORE, "// hot loop")
```

With `inline=True` the code is inserted exactly as given, on the same line as
its neighbours, and keeping it valid is up to you:

```python
loop.weave(BEFORE, "/*x*/", inline=True)          # /*x*/for (...)
loop.weave(BEFORE, "// x", inline=True)           # // xfor (...): the loop is now a comment
```

The newlines are whitespace, so they never change the meaning of C or C++
code. Two cases get none: the replacement text of a `MacroDefinition` (it is
inside a `#define` line, section 7.6) and an empty replacement (a removal).
The formatter keeps one empty line, so weaves stacked at one position are
separated by an empty line, and a comment woven inside an expression stays on
its own line (clang-format keeps the line break after a comment); use
`inline=True` where the layout matters.

`BEGIN` and `END` work on a `{ }` block, and on a node whose body is a block:
a function definition or a loop. On an `if`, use `.body` or `.elsebody`.

Weaving the module inserts at the start (`BEFORE`) or end (`AFTER`) of the
file.

### 6.2 Statements and expressions

`AFTER` always means right after **this** node:

```cpp
s = g(n) + 1;
```

```python
call.weave(AFTER, "/*A*/", inline=True)         # s = g(n)/*A*/ + 1;
call.enclosing_stmt.weave(AFTER, "log();")      # s = g(n) + 1;  then log(); on the next line
```

Use `enclosing_stmt` to place a statement around the statement that contains
an expression, and `enclosing_block` to reach the surrounding block:

```python
call.enclosing_block.weave(BEGIN, "double t0 = now();\n")
```

### 6.3 Pending edits

Weaves are pending until you commit:

```python
w.has_changes                  # True
node.unparse(changes=True)     # preview a node with pending edits
w.unparse(changes=True)        # preview all sources
w.reset()                      # discard pending edits
```

`unparse(replace={node: code})` previews a replacement without weaving it.

### 6.4 Commit

```python
w.commit()
```

For every changed source, `commit` applies the edits, formats the result with
clang-format, parses it, and writes the file. Every source is parsed before
any file is written or any tree replaced: if a source fails to parse,
`ParseError` is raised and nothing changes, including the pending edits.

Woven code does not need to be indented: the formatter does it.

### 6.5 Nodes after a commit

A commit rebuilds the tree and numbers its nodes again from 0, in source order,
as loading the files would: the same code always has the same node IDs, however
it was reached. Every node queried before the commit (in any source) is
**stale**: weaving or unparsing it raises `StateError`. Query again, or ask the
commit to follow the nodes you need:

```python
loops = [r.l for r in w.query("l{ForStmt}")]
...weave...
loops = w.commit(track=loops)      # the same loops in the new tree, in order
```

Tracking uses the exact positions of the edits and of the formatter's
changes. A tracked node that a replacement removes or cuts through raises
`WeaveError` (before anything is committed).

Pragmas are collected again as well: their IDs (section 8.1) are renumbered,
and every pragma object from before the commit is stale. `track` follows nodes
only; look pragmas up again (`ast.pragmas`, `node.inner_pragmas`, `ast[p_id]`;
section 8.4).

### 6.6 Conflicts

- Several insertions at the same position are kept in call order.
- A `REPLACE` may not overlap another edit: replacing a node twice, replacing
  a node that contains a weave, or weaving inside a replaced node raises
  `WeaveError` immediately.
- Weaving inside a macro expansion raises `WeaveError` (section 7.6).

To replace nested constructs, use `RSet.disjoint` to pick non-overlapping
rows, commit, and query again.

### 6.7 Measuring the edits

A clone tracks which of its tokens the weaves wrote, from **code 0**: the clone
of an original as `clone()` first wrote it (formatted, braces added), never the
files the original was loaded from. `stats()` returns four token counts:

```python
w.stats()   # {'original': 58, 'woven': 40, 'deleted': 33, 'retyped': 33}
```

| Key | Counts |
|---|---|
| `original` | tokens of code 0 |
| `woven` | tokens of the current code that weaves wrote |
| `deleted` | tokens of code 0 that a `REPLACE` removed |
| `retyped` | woven tokens that reproduce the code-0 tokens they replaced (part of both `woven` and `deleted`) |

- Tokens are libclang's, without comments, so formatting never changes a count.
- Only what survives counts: code woven and later replaced is no longer woven,
  and replacing woven code does not add to `deleted`. The current code always
  has `original - deleted + woven` tokens.
- `retyped` lines up, within each `REPLACE`, the new tokens against the tokens
  they displace (longest common subsequence). Rewriting a body to add one
  pragma retypes the rest of it; annotating through `BEGIN` retypes nothing.
  Retyping code that was itself retyped keeps it retyped.
- Tokens clang-format adds at the edge of a weave, such as the braces around a
  woven statement, belong to that weave.
- Counts are taken at `commit()`: pending weaves do not count.
- A clone of a clone inherits its parent's counts; `Ast.open` restores them.
- `stats()` on an original raises `StateError`, as it does on a clone made
  before Artisan 2.2, which has no tracking (the clone still opens and works).

---

## 7. Macros

### 7.1 The tree is the expanded code

Artisan does not preprocess the code itself: Clang does, as a compiler would.
Before the tree is built, every macro is expanded, `#include`s are read, and
only the active branch of each `#if`/`#ifdef` is kept. So the tree is exactly
what the compiler compiles, and your flags decide what that is (section 2.1):

```python
Ast("main.cpp", flags=["-Iinclude"])                  # TILE from include/config.h
Ast("main.cpp", flags=["-Iinclude", "-DTILE=16"])     # TILE = 16
Ast("main.cpp", flags=["-Iinclude", "-DFAST"])        # the '#ifdef FAST' branch
```

Code in an inactive branch is not in the tree. A missing header or macro is a
`ParseError`, as it would be for the compiler.

### 7.2 Structure versus text

The tree and the text tell two different stories:

- **Structure** comes from the expansion. With
  `#define SQUARE(x) ((x) * (x))`, the statement `s += SQUARE(x[i]);` is in
  the tree as `s += ((x[i]) * (x[i]));`: a multiplication, two array accesses
  and the references to `x` and `i` are all real nodes. You can query and
  traverse them like any other code.
- **Text** comes from the file. The file contains `SQUARE(x[i])`, never
  `((x[i]) * (x[i]))`, so `unparse()` returns the code as written.

```text
CompoundAssignmentOperator      s += SQUARE(x[i]);      unparse()
├─ DeclRefExpr  s               s
└─ ParenExpr                    SQUARE(x[i])            ← the macro use
   └─ BinaryOperator  *         SQUARE(x[i])            ┐
      ├─ ParenExpr              SQUARE(x[i])            │ inside the
      │  └─ ArraySubscriptExpr  SQUARE(x[i])            │ expansion:
      │     ├─ DeclRefExpr  x   SQUARE(x[i])            │ no text of
      │     └─ DeclRefExpr  i   SQUARE(x[i])            │ their own
      └─ ParenExpr ...          SQUARE(x[i])            ┘
```

Nodes inside an expansion have no text of their own, so they all unparse as
the macro use. Artisan cannot print the expanded code; to see what a macro
computes, walk its nodes, or use `node.value` for a constant (section 7.4).

### 7.3 Macro nodes

Two properties describe where a node comes from:

| Node | `node.macro` | `node.is_macro_use` |
|---|---|---|
| plain code (`s`, `3`, `K`) | `None` | `False` |
| the macro use (`SQUARE(x[i])`) | `'SQUARE'` | `True` |
| inside the expansion (`x[i]`, `*`) | `'SQUARE'` | `False` |

`node.macro` is the name of the macro the node was expanded from.
`node.is_macro_use` is true for one node per macro use: the one that stands
for the whole use. Find every macro use in the code with:

```python
for row in ast.query("n{node}", where=lambda n: n.is_macro_use):
    print(row.n.macro, row.n.unparse(), row.n.value)
```

`ast.find(source, line, column)` on any position within a macro use returns
the macro use.

A use of a macro defined in terms of another (`#define M (N * 2 + 1)`) is a
single use of `M`: the `N` inside it belongs to `M`'s expansion.

### 7.4 Values

`node.value` evaluates a constant expression at compile time, through macros:

```cpp
#define N 8
#define M (N * 2 + 1)
constexpr int K = 5;
for (int i = 0; i < N; i++) ...      // bound: unparse 'N', value 8,  macro 'N'
for (int j = 0; j < M; j++) ...      // bound: unparse 'M', value 17, macro 'M'
for (int k = 0; k < K; k++) ...      // bound: unparse 'K', value 5,  macro None
for (int l = 0; l < 3; l++) ...      // bound: unparse '3', value 3,  macro None
for (int m = 0; m < n; m++) ...      // bound: unparse 'n', value None
```

It works for integers, floats and strings: literals, macros, `constexpr` and
`const` variables, `sizeof`. It is `None` when the value is not known at
compile time, or when the expression is not a constant (e.g. `SQUARE(x[i])`).
On a `VarDecl` it evaluates the initializer.

### 7.5 Definitions and uses

Preprocessing lines appear as nodes under the module (not inside functions):

| Entity | For | `unparse()` |
|---|---|---|
| `MacroDefinition` | each `#define` in the file | `N 8` |
| `MacroInstantiation` | each macro use in the file | `SQUARE(x[i])` |
| `InclusionDirective` | each `#include` | `#include "config.h"` |

Use `node.spelling` for the macro's name. Only definitions in the source file
are listed; a macro defined in a header or by `-D` has uses but no
`MacroDefinition`. These records are not linked to the code they expand to:
to work with the code, use `is_macro_use`.

### 7.6 Weaving and macros

| Weave | Allowed | Effect |
|---|---|---|
| around or replacing a macro use | yes | changes the text at the use: `use.weave(REPLACE, "16")` |
| on a statement containing a macro use | yes | the statement's text includes the use |
| on a node inside an expansion | no: `WeaveError` | it has no text to weave |
| replacing a `MacroDefinition` | yes | changes the macro for every use |
| a new `#define` | yes | weave it as code, e.g. `module.weave(BEFORE, "#define SCALE 2\n")` |

```python
import artisan.weaver as weaver

with ast.clone() as w:
    uses = {r.n.macro: r.n for r in w.query("n{node}", where=lambda n: n.is_macro_use)}
    uses["SQUARE"].weave(weaver.REPLACE, "(x[i] * x[i])")      # expand by hand
    n_def = next(r.d for r in w.query("d{MacroDefinition}") if r.d.spelling == "N")
    n_def.weave(weaver.REPLACE, "N 16")                         # every use of N follows
    w.commit()
    # after the commit: N is 16 and M is 33
```

A `MacroDefinition`'s text starts at the name (`N 8`), after `#define`.

### 7.7 Summary

- The tree is the expanded code: what the compiler compiles with your flags.
- Structure can be queried and traversed through macros; text is as written.
- Artisan cannot print expanded code: walk the nodes, or use `node.value`.
- `node.macro` says where a node comes from; `node.is_macro_use` marks the
  node you can weave.

See `examples/intermediate/macros/`.

---

## 8. Pragmas

### 8.1 Collecting

Artisan collects every `#pragma` from the source, including pragmas Clang
does not know, such as `#pragma HLS ...`:

```python
for p in ast.pragmas:
    p.text      # '#pragma HLS PIPELINE II=1' (exact source text)
    p.words     # ['HLS', 'PIPELINE', 'II', '=', '1']
    p.line
    p.id        # 'p3@0': the 4th pragma (from 0) of the source whose module node is 0
```

`ast[p.id]` returns the pragma (an unknown ID raises `KeyError`). Like node IDs,
pragma IDs depend only on the code and the source order, and `commit()`
renumbers them (section 8.4).

`tree()` shows each pragma in the block that contains it, among the nodes, in
source order:

```
 5:CompoundStmt main.cpp:4:30 ⟼  13:2
   ├─ 6:DeclStmt main.cpp:5:[4➼14]
   ├─ p1@0:Pragma main.cpp:7 #pragma artisan loop (c: 3, d: test)
   ├─ 9:ForStmt main.cpp:8:4 ⟼  11:21
```

### 8.2 Where a pragma applies

Compilers use different conventions: OpenMP and `#pragma unroll` apply to the
next statement; Vitis HLS pragmas apply to the loop or function whose body
contains them. Artisan records both positions and leaves the meaning to you:

```cpp
void f() {                  // function F
  #pragma omp parallel for  // p1
  for (...) {               // loop L
    #pragma HLS PIPELINE    // p2
    a[i] = b[i];            // statement S
  }
}
```

| | `p.next` | `p.scope` |
|---|---|---|
| p1 | `L` | `F` |
| p2 | `S` | `L` |

- `p.next`: the statement or declaration that follows the pragma in the same
  block (`None` if there is none). Consecutive pragmas share the same `next`.
- `p.scope`: the node whose block contains the pragma: a function, loop,
  `if`, record or namespace, a bare `{ }` block, or the module.

Nodes give the same links from the other side, in source order:

```python
L.pragmas          # [p1]: pragmas whose next is L   (OpenMP style)
L.inner_pragmas    # [p2]: pragmas whose scope is L  (HLS style)
module.inner_pragmas   # file-level pragmas
```

### 8.3 Weaving pragmas

Pragmas are woven like nodes, with `BEFORE`, `AFTER` or `REPLACE`:

```python
from artisan.weaver import REPLACE

with ast.clone() as w:
    for p in w.pragmas:
        if p.words[:2] == ["HLS", "PIPELINE"]:
            p.weave(REPLACE, "#pragma HLS PIPELINE II=2")
        elif p.words[0] == "debug":
            p.weave(REPLACE, "")
    w.commit()
```

New pragmas are woven as code, at the position their convention expects.
Weaves go on their own lines (section 6.1), so no newlines are needed:

```python
from artisan.weaver import BEFORE, BEGIN

with ast.clone() as w:
    # OpenMP style: before the loop it applies to (it becomes the pragma's next)
    for row in w.query("l{ForStmt}", where=lambda l: l.is_outermost()):
        row.l.weave(BEFORE, "#pragma omp parallel for")
    # HLS style: inside the loop's body (the loop becomes the pragma's scope)
    for row in w.query("l{ForStmt}", where=lambda l: l.is_innermost()):
        row.l.weave(BEGIN, "#pragma HLS PIPELINE II=1")
    w.commit()
```

`BEGIN` on a loop whose body is a single statement adds the braces. Several
pragmas woven at one position keep the call order:

```python
loop.weave(BEGIN, "#pragma HLS PIPELINE II=1")
loop.weave(BEGIN, "#pragma HLS UNROLL factor=2")
```

```cpp
for (...)
{
#pragma HLS PIPELINE II=1

#pragma HLS UNROLL factor=2

  ...
```

`p.weave(pos, code, inline=True)` inserts exactly as given; `AFTER` then
continues the pragma's own line, which is a way to add clauses:

```python
p.weave(AFTER, " rewind", inline=True)     # #pragma HLS PIPELINE II=1 rewind
p.weave(AFTER, "#pragma x", inline=True)   # #pragma HLS PIPELINE II=1#pragma x: one pragma
```

### 8.4 Pragmas after a commit

A commit collects the pragmas again, with new `next` and `scope` links and IDs
renumbered from 0 in each source: woven pragmas get IDs like any other. Pragma
objects from before the commit are **stale**: `p.is_stale` is true, and
`p.text` or `p.weave` raise `StateError` (their offsets point into the old
code). `commit(track=...)` follows nodes only, so look pragmas up again:

```python
p_id = p.id
w.commit()
p.is_stale            # True
w.pragmas             # all of them, collected again
loop.inner_pragmas    # through a node (query or track the node first)
w[p_id]               # the pragma that now has this ID: the same pragma only if
                      # no pragma was added or removed before it
```

The examples in `examples/intermediate/pragmas/` cover collecting, `next` and
`scope`, IDs and `tree()`, replacing pragmas and adding new ones.

---

## 9. Running code

### 9.1 exec

```python
result = w.exec()                       # make -f artisan.make
result = w.exec("make -f artisan.make run")
result = w.exec(["./run.sh", "--fast"], env={"N": 4}, timeout=60, echo=False)
```

`exec` runs a command in the clone's folder and returns an `ExecResult`:

| Attribute | Meaning |
|---|---|
| `returncode` | the command's exit status |
| `output` | stdout and stderr, interleaved |
| `trace` | the events the program recorded (section 9.3) |
| `ok` | `returncode == 0` |

Only clones can be executed, and only with no pending edits (`StateError`).
`echo=True` (the default) prints the output while the command runs. A
`timeout` (seconds) kills the command and raises `subprocess.TimeoutExpired`.

### 9.2 The build

The default command is `make -f artisan.make`, so a project usually contains
an `artisan.make`:

```make
run: app
	./app

app: main.cpp
	"$(ARTISAN_CXX)" -O2 $(ARTISAN_CXXFLAGS) -o app $(AST_SOURCES) $(ARTISAN_LDFLAGS)
```

`exec` sets these variables:

| Variable | Value |
|---|---|
| `AST_WORKDIR` | the clone's folder |
| `AST_SOURCES` | the sources' absolute paths |
| `AST_FLAGS` | the flags given to the `Ast` (and `-std`) |
| `ARTISAN_TRACE` | the trace file |

The Conda environment also provides build-only variables (section 2.3):
`ARTISAN_CXX` (the compiler), `ARTISAN_CXXFLAGS` (which includes the path of
the `<artisan>` header) and `ARTISAN_LDFLAGS`. Artisan does not use them to
run your build; they are there for `artisan.make`.

### 9.3 The C++ runtime and the trace

`#include <artisan>` gives instrumented code a small runtime. It needs only
the C++ standard library (C++11 or later):

```cpp
artisan::trace("loop", {{"tag", "L1"}, {"n", count}, {"ms", 3.5}, {"hot", true}});
```

Each call appends one JSON line, `{"event": "loop", "tag": "L1", ...}`, to the
file named by `ARTISAN_TRACE`, and flushes it. After the program exits,
`result.trace` holds the events as dicts, in order. Events written before a
crash are kept; a line cut short is ignored. Outside `exec` (no
`ARTISAN_TRACE`), `trace` does nothing.

```cpp
{
  artisan::Timer t([](double ms) { artisan::trace("time", {{"ms", ms}}); });
  ...   // the callback runs when t goes out of scope
}
double ms; { artisan::Timer t(ms); ... }       // or store the time in a variable

artisan::Mem::reg(ptr, bytes);                 // record an allocation size
artisan::Mem::size(ptr);                       // look it up
```

`Timer` measures milliseconds (or nanoseconds with `Timer(cb, true)`).

---

## 10. Worked example: profiling loops

Time every outermost loop and count its iterations:

```python
from artisan import Ast, RSet
from artisan.weaver import *

def profile(ast):
    with ast.clone() as w:
        rows = w.query("src{Module} => loop{ForStmt}",
                       where=lambda loop: loop.is_outermost())

        for row in rows.apply(RSet.distinct, target="src"):
            row.src.weave(BEFORE, "#include <artisan>\n")

        for row in rows:
            tag = row.loop.tag
            row.loop.weave(BEFORE,
                f'{{ int n_{tag} = 0; '
                f'artisan::Timer t_{tag}([](double ms) '
                f'{{ artisan::trace("time", {{{{"loop", "{tag}"}}, {{"ms", ms}}}}); }});\n')
            row.loop.weave(BEGIN, f"n_{tag}++;\n")
            row.loop.weave(AFTER,
                f'\nartisan::trace("count", {{{{"loop", "{tag}"}}, {{"n", n_{tag}}}}}); }}\n')

        w.commit()
        result = w.exec()
        if not result.ok:
            raise RuntimeError(result.output)
        return result.trace

for event in profile(Ast("main.cpp")):
    print(event)
```

Each loop is wrapped in a block that declares a counter and a timer. `BEGIN`
counts iterations; the code after the loop records the count; the timer
records the time when the block ends. `RSet.distinct` adds the header once
per source. `tag` is unique per loop and is a valid C identifier for typical
file names.

---

## 11. Pitfalls

**Weaving the original.** Originals are read-only. Clone first.

**Reusing nodes or pragmas after a commit.** They are stale. Query again or
use `commit(track=...)`; look pragmas up again (section 8.4).

**Reusing nodes of the original in a clone.** They belong to another ast, and
the clone's code is formatted differently. Query the clone.

**Expecting pending edits in normal output.** `unparse()` shows committed
code; use `unparse(changes=True)` to preview.

**Placing a statement after an expression.** `expr.weave(AFTER, ...)`
inserts inside the expression. Use `expr.enclosing_stmt`.

**`BEGIN`/`END` on an `if`.** Ambiguous: use `.body` or `.elsebody`.

**Replacing overlapping nodes.** Use `RSet.disjoint`, commit, and query again.

**Weaving inside a macro.** Nodes inside an expansion have no text. Weave
around the macro use (`is_macro_use`), replace it, or change the definition.

**Expecting expanded code from `unparse()`.** It returns the code as written
(`SQUARE(x[i])`). The tree has the expansion: walk it, or use `node.value`.

**Missing flags.** Without the right `-I` and `-D` flags, Clang reports
errors (`ParseError`) or parses a different program than the compiler sees.

**Executing with pending edits.** Commit (or reset) first.

**Inline weaves next to directives and `//` comments.** With `inline=True`,
a woven `#pragma` or `// comment` absorbs the code that follows it on the
line. Use the default (own lines) for them.

---

## 12. Quick reference

### Loading

```python
Ast(sources, *, flags=None, std=None, defaults=True, workdir=None)
Ast.from_cmdline("a.cpp b.cpp -Iinc -DN=4")
Ast.open("folder")                 # a kept clone
artisan.verbose()
```

### Ast

```python
ast.sources, ast.module, ast.workdir, ast.flags, ast.std, ast.is_clone
ast[id], ast.query(...), ast.find(source, line, column), ast.tree()
ast.unparse(changes=False, align=False), ast.pragmas, ast.has_changes
ast.clone(name=None, *, keep=False, overwrite=False)
ast.commit(*, track=None), ast.reset(), ast.stats()
ast.export(path, *, overwrite=False), ast.exec(cmd=None, *, env=None, echo=True, timeout=None)
ast.discard()
```

### Nodes

```python
node.id, node.entity, node.ancestry, node.isentity(e)
node.location, node.range, node.start, node.end, node.is_stmt, node.tag
node.parent, node.children, node.child(i), node.ancestors, node.descendants
node.enclosing_stmt, node.enclosing_block
node.value, node.macro, node.is_macro_use, node.type, node.shape, node.spelling, node.tokens
node.pragmas, node.inner_pragmas
node.unparse(changes=False, align=False, replace=None)
node.query(...), node.tree(), node.weave(pos, code, *, inline=False), node.is_stale
```

### Weave positions

```python
from artisan.weaver import *     # BEFORE, AFTER, BEGIN, END, REPLACE
from artisan import Weave        # the StrEnum behind them
```

### Pragmas

```python
p.id, p.text, p.words, p.line, p.next, p.scope, p.is_stale
p.weave(pos, code, *, inline=False)
ast["p3@0"]                      # the pragma with that ID
```

### Common queries

```python
"fn{FunctionDecl}"
"loop{loop}"
"fn{FunctionDecl} => loop{ForStmt}"
"outer{ForStmt} ={2}> inner{ForStmt}"
"fn{FunctionDecl} ={1}> body{CompoundStmt}"
"call{CallExpr}"
"ref{DeclRefExpr}"
```

### Errors

| Exception | Raised when |
|---|---|
| `ParseError` | Clang reports errors (loading, commit) |
| `WeaveError` | weaving an original, an invalid position, a missing block, a macro expansion, an overlapping edit, a destroyed tracked node |
| `StateError` | cloning, exporting or executing with pending edits; executing an original; using a stale node or pragma, or a discarded clone; `stats()` on an original or an untracked clone; opening a clone written by a newer Artisan |
| `FileNotFoundError`, `FileExistsError` | missing sources or makefile; existing clone or export target |
