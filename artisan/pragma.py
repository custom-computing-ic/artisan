"""Pragmas, collected from the source tokens (Clang drops pragmas it does not know).

Artisan records where each pragma is, not what it means:
  - p.next:  the statement or declaration that follows it in the same block (or None)
  - p.scope: the node whose block contains it (a loop, a function, a block, a record or
             the module)
OpenMP-style pragmas apply to p.next; Vitis HLS-style pragmas apply to p.scope."""
import clang.cindex as ci

from artisan.weaver import Weave, own_lines
from artisan.errors import WeaveError, StateError

CK = ci.CursorKind

# nodes that contain a sequence of statements or declarations
CONTAINER_KINDS = {CK.COMPOUND_STMT, CK.TRANSLATION_UNIT, CK.NAMESPACE, CK.LINKAGE_SPEC,
                   CK.STRUCT_DECL, CK.CLASS_DECL, CK.UNION_DECL, CK.CLASS_TEMPLATE,
                   CK.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION}


class Pragma:
    def __init__(self, source, start, end, line, words, index=0):
        self.source = source
        self.index = index      # position among the pragmas of its source
        # 'p<index>@<module id>': unique in the ast and, like node IDs, reproducible
        # (it depends only on the code and the source order); renumbered by commit
        self.id = f"p{index}@{source.module.id}"
        self.start = start      # byte offset of '#'
        self.end = end          # end of the (logical) line, newline excluded
        self.line = line
        self.words = words      # tokens after 'pragma', e.g. ['HLS', 'PIPELINE', 'II', '=', '1']
        self.next = None
        self.scope = None
        self._container = None  # the block (or module, record, ...) the pragma sits in
        self.generation = source.generation

    @property
    def text(self):
        """The exact source text, e.g. '#pragma HLS PIPELINE II=1'."""
        self._check_current()
        return self.source.code[self.start:self.end].decode("utf-8")

    @property
    def is_stale(self):
        """True once the pragma's source was re-parsed (by commit): look it up again
        (ast.pragmas, node.inner_pragmas, ast[p.id])."""
        return self.generation != self.source.generation

    def _check_current(self):
        if self.is_stale:
            raise StateError(f"pragma {self.id} at line {self.line} is stale: its source was "
                             "re-parsed by commit()")

    @property
    def srcname(self):
        return self.source.name

    @property
    def ast(self):
        return self.source.module.ast

    def weave(self, pos, code, *, inline=False):
        """Weaves code relative to the pragma: 'before', 'after' or 'replace'. The code
        goes on its own lines; inline=True inserts it exactly as given ('after' then
        continues the pragma's line)."""
        pos = Weave.parse(pos)
        code = own_lines(code, inline)
        self.ast._check_writable()
        self._check_current()
        edits = self.source.edits
        what = f"pragma '{self.text}'"
        if pos == Weave.BEFORE:
            edits.insert(self.start, code, what)
        elif pos == Weave.AFTER:
            edits.insert(self.end, code, what)
        elif pos == Weave.REPLACE:
            edits.replace(self.start, self.end, code, what)
        else:
            raise WeaveError(f"'{pos}' is not valid for a pragma: use 'before', 'after' or 'replace'")

    def __repr__(self):
        if self.is_stale:
            return f"<Pragma {self.id} {self.srcname}:{self.line} (stale)>"
        return f"<Pragma {self.id} {self.srcname}:{self.line} {self.text!r}>"


def _logical_line_end(code: bytes, p: int):
    while p < len(code):
        if code[p:p + 1] == b"\n":
            q = p - 1
            if code[q:q + 1] == b"\r":
                q -= 1
            if code[q:q + 1] == b"\\":
                p += 1
                continue
            end = p
            if code[end - 1:end] == b"\r":
                end -= 1
            return end
        p += 1
    return len(code)


def collect_pragmas(source):
    tu = source.translation_unit
    code = source.code
    tokens = list(tu.cursor.get_tokens())
    pragmas = []
    prev_line = -1
    i = 0
    while i < len(tokens):
        t = tokens[i]
        line = t.location.line
        if (line != prev_line and t.spelling == "#" and t.kind == ci.TokenKind.PUNCTUATION
                and i + 1 < len(tokens) and tokens[i + 1].spelling == "pragma"):
            start = t.extent.start.offset
            end = _logical_line_end(code, tokens[i + 1].extent.end.offset)
            words = []
            j = i + 2
            while j < len(tokens) and tokens[j].extent.start.offset < end:
                words.append(tokens[j].spelling)
                j += 1
            pragmas.append(Pragma(source, start, end, line, words, len(pragmas)))
            prev_line = tokens[j - 1].location.line
            i = j
            continue
        prev_line = line
        i += 1

    module = source.module
    for p in pragmas:
        container = _innermost_container(module, p.start)
        p._container = container
        parent = container.parent
        if container.__cursor__.kind == CK.COMPOUND_STMT and parent is not None \
           and parent.__cursor__.kind != CK.COMPOUND_STMT:
            p.scope = parent          # the function, loop, if, ... that owns the block
        else:
            p.scope = container
        for child in container.children:
            if child.is_stmt and child.start >= p.end:
                p.next = child
                break
    return pragmas


def _innermost_container(module, offset):
    container = module
    node = module
    while True:
        for child in node.children:
            if child.start <= offset < child.end:
                node = child
                if child.__cursor__.kind in CONTAINER_KINDS:
                    container = child
                break
        else:
            return container
