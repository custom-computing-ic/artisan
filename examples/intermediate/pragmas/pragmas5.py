#!/usr/bin/env python3

from artisan import *
import artisan.weaver as weaver

ast = Ast('main.cpp')

# New pragmas are woven as code. Woven code goes on its own lines, so a
# pragma never absorbs the code that follows it: no newlines are needed.
with ast.clone() as w:
    # OpenMP style: the pragma goes before the loop it applies to
    for row in w.query("loop{ForStmt}", where=lambda loop: loop.is_outermost()):
        row.loop.weave(weaver.BEFORE, "#pragma omp parallel for reduction(+:k)")

    # Vitis HLS style: the pragma goes inside the body of the loop it applies to
    for row in w.query("loop{ForStmt}", where=lambda loop: loop.is_innermost()):
        row.loop.weave(weaver.BEGIN, "#pragma HLS PIPELINE II=1")

    # existing pragmas: insert next to them, or replace them
    for p in w.pragmas:
        if p.words[:2] == ['artisan', 'fn']:
            p.weave(weaver.AFTER, "#pragma HLS INLINE off")
        elif p.words[:2] == ['artisan', 'another']:
            # inline=True inserts exactly as given: here, at the end of the pragma's line
            p.weave(weaver.AFTER, " (reviewed)", inline=True)
    w.commit()
    print(w.unparse())

    # after the commit, the pragmas are collected again, with their links
    for p in w.pragmas:
        target = p.next.entity if p.next else None
        print(f"{p.id}: {p.text:45} next: {target}, scope: {p.scope.entity}")
