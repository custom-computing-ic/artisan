#!/usr/bin/env python3

# Macro definitions and macro uses.

from artisan import *

ast = Ast('main.cpp', flags=['-Iinclude'])

# Preprocessing records are children of the module: #include directives,
# #define definitions (MacroDefinition) and uses (MacroInstantiation).
# Only the definitions in this file are listed: TILE is defined in config.h.
print("definitions:")
for row in ast.query("d{MacroDefinition}"):
    print(f"  line {row.d.location.line}: {row.d.unparse()}")

print("uses:")
for row in ast.query("u{MacroInstantiation}"):
    print(f"  line {row.u.location.line}: {row.u.unparse()}")

# In the code, every node expanded from a macro has node.macro set to the
# macro's name. One of them stands for the whole macro use: node.is_macro_use.
#
#   node                      node.macro   node.is_macro_use
#   plain code                None         False
#   the macro use             'SQUARE'     True
#   inside the expansion      'SQUARE'     False
def macro_uses(ast):
    rows = ast.query("n{node}", where=lambda n: n.is_macro_use)
    return sorted((row.n for row in rows), key=lambda n: n.start)

print("uses in the code:")
for use in macro_uses(ast):
    print(f"  line {use.location.line}: '{use.unparse()}' is a {use.entity}, value {use.value}")

# Function-like macros: Clang compiles 'SQUARE(x[i])' as '((x[i]) * (x[i]))'.
# Those nodes are in the tree, so they can be queried and traversed like any
# other code. But the file only contains 'SQUARE(x[i])': nodes inside the
# expansion have no text of their own and unparse as the macro use.
square = next(u for u in macro_uses(ast) if u.macro == "SQUARE")
square.tree()
print("their text:", {n.unparse() for n in square.descendants})
print("inside the expansion:", all(n.macro == "SQUARE" and not n.is_macro_use
                                   for n in square.descendants))

# e.g. the arrays read by SQUARE, found by querying inside the expansion
for row in square.query("a{ArraySubscriptExpr}"):
    print("reads array:", row.a.children[0].name)

# find() returns the macro use for any position within it
print("find(13, 17):", ast.find("main.cpp", 13, 17))     # in 'SQUARE(x[i])'
