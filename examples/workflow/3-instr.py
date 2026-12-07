from artisan import *
import artisan.weaver as weaver
import os.path as osp
import tempfile

# Keeping a clone: clone(keep=True) keeps its folder after the 'with' block,
# and Ast.open() reopens it later as an editable clone.
ast = Ast("main.cpp")
folder = osp.join(tempfile.mkdtemp(), "version1")

with ast.clone(folder, keep=True) as w:
    w.module.weave(weaver.BEFORE, "// version 1\n")
    w.commit()

w = Ast.open(folder)
print(w.unparse())
w.discard()      # deletes the folder
