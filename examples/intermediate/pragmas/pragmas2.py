#!/usr/bin/env python3

from artisan import *

ast = Ast('main.cpp')

# Artisan records where each pragma is, not what it means:
#   p.next  => the statement or declaration that follows it (OpenMP style)
#   p.scope => the node whose block contains it (Vitis HLS style), or the module
for p in ast.pragmas:
    nxt = f"{p.next.entity} at line {p.next.location.line}" if p.next else None
    print(f"{p.text}\n    next: {nxt}\n    scope: {p.scope.entity}")

# Nodes give the same links from the other side:
#   node.pragmas       => pragmas whose next is the node
#   node.inner_pragmas => pragmas placed directly inside the node's block
for row in ast.query("fn{FunctionDecl}"):
    print(f"function {row.fn.name}: pragmas={[p.text for p in row.fn.pragmas]}, "
          f"inner={[p.text for p in row.fn.inner_pragmas]}")
