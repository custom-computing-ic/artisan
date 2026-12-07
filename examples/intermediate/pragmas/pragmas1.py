#!/usr/bin/env python3

from artisan import *

ast = Ast('main.cpp')

# Artisan collects every pragma from the source, including pragmas that Clang
# does not know (e.g. '#pragma HLS ...').
for p in ast.pragmas:
    # .text is the exact source text, .words the tokens after 'pragma'
    print(f"line {p.line}: {p.text!r} => {p.words}")
