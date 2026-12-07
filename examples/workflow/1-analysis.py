from artisan import *

# Analysis only: the original ast is read-only and can be queried directly.
ast = Ast("main.cpp")

table = ast.query("d{decl}")
print(f"[i] found {len(table)} declarations(s):")
for row in table:
    print(f"  => {row.d.location}: {row.d.spelling}")
