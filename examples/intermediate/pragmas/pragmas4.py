#!/usr/bin/env python3

from artisan import *

ast = Ast('main.cpp')

# Every pragma has an ID, 'p<k>@<module id>': the k-th pragma (from 0) of the
# source whose module node has that ID. Like node IDs, pragma IDs depend only
# on the code, so they are the same each time the files are loaded.
for p in ast.pragmas:
    print(f"{p.id}: {p.text}")

# ast[id] returns the pragma, as it returns a node for a node ID
p = ast.pragmas[1]
assert ast[p.id] is p
print(f"\nast[{p.id!r}] = {ast[p.id]!r}")

# tree() lists each pragma in the block that contains it, in source order
print("\nfunction foo:")
foo = ast.query("fn{FunctionDecl}", where=lambda fn: fn.name == "foo")[0].fn
foo.tree(depth=2)
