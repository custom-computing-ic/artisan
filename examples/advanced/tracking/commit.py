#!/usr/bin/env python3

from artisan import *
import artisan.weaver as weaver

ast = Ast("main.cpp")

with ast.clone() as w:
    table = w.query("fn{FunctionDecl} => loop{ForStmt} ={1}> body{CompoundStmt}",
                    where=lambda loop: loop.is_outermost())
    outerloops = []
    for row in table:
        row.body.weave(weaver.REPLACE, "{\n/* removed */ \n}\n")
        outerloops.append(row.loop)

    # commit re-parses the code, so the old nodes no longer belong to the tree.
    # 'track' returns the corresponding nodes in the new tree.
    tracked = w.commit(track=outerloops)

    print("OLD => NEW")
    for old, new in zip(outerloops, tracked):
        print(f"{old.id} => {new.id}: {new.unparse().splitlines()[0]}")
