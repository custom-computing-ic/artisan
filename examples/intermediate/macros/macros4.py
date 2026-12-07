#!/usr/bin/env python3

# Weaving and macros.

from artisan import *
import artisan.weaver as weaver     # weaver.BEFORE, weaver.REPLACE, ...

ast = Ast('main.cpp', flags=['-Iinclude'])

def macro_uses(ast):
    rows = ast.query("n{node}", where=lambda n: n.is_macro_use)
    return sorted((row.n for row in rows), key=lambda n: n.start)

with ast.clone() as w:
    uses = {use.macro: use for use in macro_uses(w)}

    # 1. weave around a macro use, or replace it (here: expand SQUARE by hand)
    uses["MAX"].enclosing_stmt.weave(weaver.BEFORE, "// MAX below\n")
    uses["SQUARE"].weave(weaver.REPLACE, "(x[i] * x[i])")

    # 2. change a definition: every use follows (M is defined in terms of N)
    n_def = next(r.d for r in w.query("d{MacroDefinition}") if r.d.unparse().startswith("N "))
    n_def.weave(weaver.REPLACE, "N 16")

    # 3. add a new macro and use it
    w.module.weave(weaver.BEFORE, "#define SCALE 2\n")
    uses["M"].weave(weaver.REPLACE, "M * SCALE")

    # 4. nodes inside an expansion have no text of their own: weaving them fails
    inner = uses["MAX"].descendants[0]
    assert inner.macro == "MAX" and not inner.is_macro_use
    try:
        inner.weave(weaver.REPLACE, "0")
    except WeaveError as e:
        print("WeaveError:", e)

    w.commit()
    print(w.unparse())

    # after the commit, the values follow the new definitions
    for use in macro_uses(w):
        print(f"{use.macro}: '{use.unparse()}' = {use.value}")
