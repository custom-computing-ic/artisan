#!/usr/bin/env python3
"""ast.stats(): how much of a clone did the weaves write?

Two ways to pipeline the same loop: annotating it through the API, and regenerating
the whole function body as text. The code is the same; the counts are not."""

from artisan import *
import artisan.weaver as weaver

ast = Ast("kernel.cpp")


def show(title, w):
    st = w.stats()
    print(f"{title:12} original={st['original']:3}  woven={st['woven']:3}  "
          f"deleted={st['deleted']:3}  retyped={st['retyped']:3}")


with ast.clone() as w:
    show("code 0", w)                # the clone as clone() wrote it: nothing woven

    # 1. annotate: one pragma inside the loop body
    with w.clone() as a:
        loop = a.query("l{ForStmt}")[0].l
        loop.body.weave(weaver.BEGIN, "#pragma HLS PIPELINE II=1")
        a.commit()
        show("annotated", a)

    # 2. regenerate: the same pragma, delivered by retyping the whole body.
    #    Most woven tokens reproduce the tokens they replaced: they are 'retyped'.
    with w.clone() as r:
        fn = r.query("fn{FunctionDecl}")[0].fn
        fn.body.weave(weaver.REPLACE, """{
          for (int i = 0; i < N; i++) {
            #pragma HLS PIPELINE II=1
            out[i] = a[i] * b[i];
          }
        }""")
        r.commit()
        show("regenerated", r)

        # a clone of a clone inherits what was woven into its parent
        with r.clone() as child:
            show("its clone", child)
