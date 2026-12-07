from artisan import *
import artisan.weaver as weaver

# Replacing code and following nodes across a commit.
ast = Ast("main.cpp")

with ast.clone() as w:
    row = w.query("fn{FunctionDecl}={1}>body{CompoundStmt}")[0]
    row.body.weave(weaver.REPLACE, f"{{ /* '{row.fn.name}' body */ }}")

    # commit(track=...) returns the given nodes as they are after the commit
    [fn] = w.commit(track=[row.fn])
    print(fn.unparse())
