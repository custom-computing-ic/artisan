#!/usr/bin/env python3

from artisan import *
import artisan.weaver as weaver

import pprint as pp


def profile(ast):
    """Times every outermost for-loop and counts its iterations."""
    with ast.clone() as w:
        results = w.query("src{Module} => loop{ForStmt}", where=lambda loop: loop.is_outermost())
        print(f"[i] found {len(results)} candidate for-loop(s)")
        if len(results) == 0:
            return []

        # step 1: include the Artisan runtime header in every matched source
        for res in results.apply(RSet.distinct, target='src'):
            res.src.weave(weaver.BEFORE, "#include <artisan>\n")

        # step 2: time each loop and count its iterations
        for res in results:
            tag = res.loop.tag
            res.loop.weave(weaver.BEFORE,
                           f'{{ int __count_{tag} = 0; '
                           f'artisan::Timer __timer_{tag}([](double ms) '
                           f'{{ artisan::trace("time", {{{{"loop", "{tag}"}}, {{"ms", ms}}}}); }});\n')
            res.loop.weave(weaver.BEGIN, f"__count_{tag}++;\n")
            res.loop.weave(weaver.AFTER,
                           f'\nartisan::trace("count", {{{{"loop", "{tag}"}}, {{"n", __count_{tag}}}}}); }}\n')

        # step 3: write and run. The program appends JSON lines to $ARTISAN_TRACE,
        # and exec() returns them in result.trace.
        w.commit()
        result = w.exec()
        if result.returncode != 0:
            raise RuntimeError(f"profiled program failed (exit {result.returncode})")
        return result.trace


events = profile(Ast('main.cpp'))
pp.pprint(events, indent=3)
