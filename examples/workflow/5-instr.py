from artisan import *
import artisan.weaver as weaver

# Backtracking: a clone of a clone keeps a version while you keep changing
# the first one.
ast = Ast("main.cpp")

with ast.clone() as v1:
    v1.module.weave(weaver.BEFORE, "// version 1\n")
    v1.commit()

    with v1.clone() as v2:          # a copy of version 1
        v2.module.weave(weaver.BEFORE, "// version 2\n")
        v2.commit()
        print(v2.unparse())

    print(v1.unparse())             # version 1 is unchanged
