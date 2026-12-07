#!/usr/bin/env python3

# Macros in the tree: Clang preprocesses the code before building the tree, so a
# macro use is replaced by its expansion. Artisan keeps those nodes and tells you
# where they came from.

from artisan import *

ast = Ast('main.cpp', flags=['-Iinclude'])

# The five loops have bounds written in five different ways: N, M, K, 3 and n.
# In the tree, 'i < N' and 'l < 3' look alike: both bounds are integer literals.
# node.unparse() shows the code as written, node.macro the macro it came from,
# and node.value the compile-time value (if there is one).
for row in sorted(ast.query("loop{ForStmt}"), key=lambda r: r.loop.start):
    bound = row.loop.condition.children[1]
    print(f"line {row.loop.location.line}: bound '{bound.unparse()}' "
          f"entity={bound.entity} value={bound.value} macro={bound.macro}")

# the tree of the condition 'i < N': N is an IntegerLiteral
loop = min((r.loop for r in ast.query("loop{ForStmt}")), key=lambda n: n.start)
loop.condition.tree()
