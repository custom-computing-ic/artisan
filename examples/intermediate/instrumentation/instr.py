#!/usr/bin/env python3

from artisan import *
import artisan.weaver as weaver

ast = Ast('fib.cpp')

# The original ast is read-only: weaving happens on a clone.
with ast.clone() as w:
    # 'weave' inserts code relative to a node. There are 5 positions:
    #
    #  *before*
    #  <NODE
    #   { *begin*   |
    #               |
    #               | *replace*
    #     *end*     |
    #   }           |
    #      CODE>    |
    #  *after*
    #
    # Positions come from artisan.weaver: weaver.BEFORE, weaver.AFTER, weaver.BEGIN,
    # weaver.END and weaver.REPLACE (plain strings such as "before" also work).
    table = w.query("fn{FunctionDecl}", where=lambda fn: fn.name == 'fib')
    fn = table[0].fn
    fn.weave(weaver.BEFORE, f"// before {fn.name}\n")
    fn.weave(weaver.AFTER, f"\n// after {fn.name}")
    fn.weave(weaver.BEGIN, f"// begin {fn.name}\n")
    fn.weave(weaver.END, f"// end {fn.name}\n")

    # weaves are pending until commit(); unparse(changes=True) previews them
    print(fn.unparse(changes=False))
    print(fn.unparse(changes=True))

    # a statement's extent includes its ';': 'after' lands after it
    ret = fn.query("r{ReturnStmt}")[0].r
    ret.weave(weaver.AFTER, " // after return")

    # to place a statement after an expression, move up to its statement
    call = fn.query("c{CallExpr}")[0].c
    call.enclosing_stmt.weave(weaver.BEFORE, "// the statement with the first call\n")

    w.commit()
    print(w.unparse())
