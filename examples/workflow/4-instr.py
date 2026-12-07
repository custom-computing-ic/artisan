from artisan import *
import artisan.weaver as weaver

# Running code: exec() runs 'make -f artisan.make' in the clone's folder
# (or any command passed as exec(cmd=...)) and returns an ExecResult.
ast = Ast("main.cpp")

with ast.clone() as w:
    w.module.weave(weaver.BEFORE, "// begin\n")
    w.module.weave(weaver.AFTER, "\n// end")
    w.commit()                 # exec() requires committed changes

    result = w.exec()
    print(f"exit code: {result.returncode}")
    print(f"output: {result.output!r}")
