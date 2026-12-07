#!/usr/bin/env python3

from artisan import *
import artisan.weaver as weaver

ast = Ast('main.cpp')

with ast.clone() as w:
    # pragmas are woven like nodes: 'before', 'after' or 'replace'
    for p in w.pragmas:
        if p.words[:2] == ['artisan', 'loop']:
            p.weave(weaver.REPLACE, "#pragma HLS PIPELINE II=1")
        elif p.words[:2] == ['artisan', 'another']:
            p.weave(weaver.REPLACE, "")   # removes the pragma
    w.commit()
    print(w.unparse())
