from artisan import *
import artisan.weaver as weaver

# Changing code: weave on a clone. The clone is a formatted copy of the
# project in a temporary folder, deleted when the 'with' block ends.
ast = Ast("main.cpp")

with ast.clone() as w:
    w.module.weave(weaver.BEFORE, "// begin\n")
    w.module.weave(weaver.AFTER, "\n// end")

    print(w.unparse(changes=True))   # preview the pending weaves

    w.commit()                       # re-parse and write the clone's files
    print(w.unparse())
