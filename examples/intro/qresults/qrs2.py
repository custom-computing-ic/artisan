#!/usr/bin/env python3

from artisan import *
import artisan.weaver as weaver

ast = Ast('main.cpp')

# The original code has for-loops whose bodies are not blocks ({ }).
table = ast.query("forloop{ForStmt}", where=lambda forloop: not forloop.body.isentity("CompoundStmt"))
print(f"loops without braces in the original: {len(table)}")

with ast.clone() as w:
    # A clone is formatted with clang-format, which adds braces to every body.
    table = w.query("forloop{ForStmt}", where=lambda forloop: not forloop.body.isentity("CompoundStmt"))
    print(f"loops without braces in the clone: {len(table)}")

    # Replacing nested loops would overlap (an inner loop is inside its outer loop).
    # RSet.disjoint keeps the rows whose nodes do not overlap, so they can be
    # replaced in one go.
    table = w.query("forloop{ForStmt}")
    disjoint = table.apply(RSet.disjoint, target='forloop')
    print(f"loops: {len(table)}, non-overlapping: {len(disjoint)}")
    for row in disjoint:
        row.forloop.weave(weaver.REPLACE, f"/* loop at line {row.forloop.location.line} removed */")
    w.commit()
    print(w.unparse())
