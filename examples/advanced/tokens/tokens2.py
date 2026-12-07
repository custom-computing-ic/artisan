#!/usr/bin/env python3

from artisan import *

ast = Ast('main.cpp')

# The tokens of a node cover its extent. For a statement, the extent includes
# the trailing ';'.
for row in ast.query("s{stmt}", where=lambda s: s.is_stmt and s.entity != "CompoundStmt"):
    spellings = [t.spelling for t in row.s.tokens]
    print(f"{row.s.entity:24} {' '.join(spellings)}")
