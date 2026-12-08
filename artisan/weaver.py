"""Weave positions for node.weave(pos, code):

    from artisan.weaver import *          # BEFORE, AFTER, BEGIN, END, REPLACE
    n.weave(BEGIN, "count++;")

    import artisan.weaver as weaver       # if the names would clash
    n.weave(weaver.BEGIN, "count++;")

Every change to the code is an insertion at an offset or a replacement of a byte range of
a module's text. Changes are pending until Ast.commit()."""
from enum import StrEnum

from artisan.errors import WeaveError


class Weave(StrEnum):
    """Where code is woven relative to a node (plain strings are accepted too)."""
    BEFORE = "before"    # just before the node
    AFTER = "after"      # just after the node (after its ';' for statements)
    BEGIN = "begin"      # just inside the node's opening brace
    END = "end"          # just inside the node's closing brace
    REPLACE = "replace"  # replaces the node ("" removes it)

    @classmethod
    def parse(cls, pos):
        try:
            return cls(pos)
        except ValueError:
            valid = ", ".join(repr(p.value) for p in cls)
            raise WeaveError(f"invalid weave position {pos!r}: expecting one of {valid}") from None


BEFORE = Weave.BEFORE
AFTER = Weave.AFTER
BEGIN = Weave.BEGIN
END = Weave.END
REPLACE = Weave.REPLACE

__all__ = ["BEFORE", "AFTER", "BEGIN", "END", "REPLACE"]


def own_lines(code, inline=False, in_directive=False):
    """Woven code goes on its own lines by default: newlines are added before and after
    it, and clang-format tidies them at commit. This keeps a woven directive or '//'
    comment from absorbing the code that follows it on the same line. inline=True
    inserts the code exactly as given. No newlines are added inside a preprocessor
    line (in_directive), where a newline would end the directive, or to an empty
    replacement (a removal)."""
    code = str(code)
    if inline or in_directive or code == "":
        return code
    return "\n" + code + "\n"


class _Edit:
    __slots__ = ("start", "end", "code", "seq")

    def __init__(self, start, end, code, seq):
        self.start = start
        self.end = end
        self.code = code
        self.seq = seq

    @property
    def is_insert(self):
        return self.start == self.end

    def __repr__(self):
        kind = "insert" if self.is_insert else "replace"
        return f"<{kind} [{self.start},{self.end}) {self.code!r}>"


class _EditSet:
    """The pending edits of one module."""

    def __init__(self):
        self.edits = []
        self._seq = 0

    def __len__(self):
        return len(self.edits)

    def clear(self):
        self.edits.clear()

    def _add(self, start, end, code):
        if isinstance(code, str):
            code = code.encode("utf-8")
        self._seq += 1
        self.edits.append(_Edit(start, end, code, self._seq))

    def insert(self, pos, code, what="node"):
        for e in self.edits:
            if not e.is_insert and e.start < pos < e.end:
                raise WeaveError(f"cannot weave into {what}: the position is inside code that is already replaced")
        self._add(pos, pos, code)

    def replace(self, start, end, code, what="node"):
        if start >= end:
            raise WeaveError(f"cannot replace {what}: it has no source text")
        for e in self.edits:
            if e.is_insert:
                if start < e.start < end:
                    raise WeaveError(f"cannot replace {what}: code was already woven inside it")
            elif e.start < end and start < e.end:
                raise WeaveError(f"cannot replace {what}: it overlaps code that is already replaced")
        self._add(start, end, code)

    def apply(self, text: bytes, lo=0, hi=None) -> bytes:
        """Applies the edits that fall within [lo, hi] to text[lo:hi]."""
        if hi is None:
            hi = len(text)
        edits = [e for e in self.edits if lo <= e.start and e.end <= hi]
        # at the same offset: insertions first (in call order), then a replacement.
        # Conflict checks guarantee that no edit starts inside a replaced range.
        edits.sort(key=lambda e: (e.start, 0 if e.is_insert else 1, e.seq))
        out = bytearray()
        pos = lo
        for e in edits:
            out += text[pos:e.start]
            out += e.code
            pos = e.end
        out += text[pos:hi]
        return bytes(out)

    def destroys(self, start, end):
        """True if a replacement removes or cuts through the range [start, end)."""
        for e in self.edits:
            if e.is_insert:
                continue
            if e.start <= start and end <= e.end:
                return True        # the range is replaced entirely
            if e.start < end and start < e.end and not (start <= e.start and e.end <= end):
                return True        # partial overlap
        return False

    def map(self, p, side):
        """Maps an offset of the old text to the new text. side='start': insertions at p
        come before it; side='end': insertions at p come after it."""
        delta = 0
        for e in self.edits:
            if e.is_insert:
                if e.start < p or (e.start == p and side == "start"):
                    delta += len(e.code)
            elif e.end <= p:
                delta += len(e.code) - (e.end - e.start)
        return p + delta


def _map_replacements(p, side, replacements):
    """Maps a token-boundary offset through clang-format replacements (offset, length, text).
    side='start' (p begins a token): text inserted at p comes before it;
    side='end' (p ends a token): text inserted at p comes after it."""
    delta = 0
    for (offset, length, text) in replacements:
        end = offset + length
        if end < p or (end == p and (length > 0 or side == "start")):
            delta += len(text) - length
    return p + delta
