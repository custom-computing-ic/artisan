#!/usr/bin/env python3

# Macros from flags and headers: the same source, configured differently.

from artisan import *

def describe(ast):
    fn = ast.query("fn{FunctionDecl}", where=lambda fn: fn.name == "compute")[0].fn
    tile = next(r.n for r in fn.query("n{IntegerLiteral}") if r.n.macro == "TILE")
    branch = fn.body.children[-2]       # the statement before 'return s;'
    defines = [f for f in ast.flags if f.startswith("-D")]
    print(f"{defines}: TILE = {tile.value}, active branch: '{branch.unparse()}'")

# default: TILE comes from include/config.h
describe(Ast('main.cpp', flags=['-Iinclude']))

# -D flags define macros: TILE overrides the default, FAST selects the #ifdef
# branch. Only the active branch of #ifdef/#else is in the tree.
describe(Ast('main.cpp', flags=['-Iinclude', '-DTILE=16', '-DFAST']))

# the same, from a compiler command line
describe(Ast.from_cmdline('main.cpp -Iinclude -DTILE=2'))

# without -Iinclude, config.h cannot be found: loading raises a ParseError
# with Clang's diagnostics (expected here, so it is caught)
try:
    Ast('main.cpp')
except ParseError as e:
    print(f"without -Iinclude (expected): ParseError in {e.srcname}: "
          f"{len(e.diagnostics)} error(s), first: {e.diagnostics[0].split(': ', 1)[-1]}")
