"""Edit tracking: which tokens of a clone were woven, measured from code 0.

Code 0 is a clone of an original as clone() first wrote it (formatted, with braces added
to every body). From then on every token of the clone's code is one of:

    original  a token of code 0
    woven     a token a weave wrote
    retyped   a woven token that reproduces a code-0 token it replaced

Each source keeps its woven tokens as (start, end, retyped) byte ranges of its current
code (every other token is original), the token count of code 0 and the number of code-0
tokens that replacements removed. At commit, the labels move through the pending edits
(_EditSet) and through clang-format's replacements, the same offset maps commit(track=)
uses to follow nodes. Tokens are libclang's, without comments.
"""
import clang.cindex as ci

from artisan.weaver import _map_replacements

ORIGINAL, WOVEN, RETYPED = "o", "w", "r"


class Track:
    """The tracking of one source."""

    __slots__ = ("original", "deleted", "woven")

    def __init__(self, original, deleted=0, woven=()):
        self.original = original     # tokens of code 0
        self.deleted = deleted       # code-0 tokens removed by replacements
        self.woven = list(woven)     # [(start, end, retyped)] of the current code

    @classmethod
    def start(cls, tokens):
        """Code 0: every token is original."""
        return cls(len(tokens))

    def counts(self):
        retyped = sum(1 for (_, _, r) in self.woven if r)
        return {"original": self.original, "woven": len(self.woven),
                "deleted": self.deleted, "retyped": retyped}

    def to_json(self):
        return {"original": self.original, "deleted": self.deleted,
                "woven": [[s, e, int(r)] for (s, e, r) in self.woven]}

    @classmethod
    def from_json(cls, data):
        return cls(data["original"], data["deleted"],
                   [(s, e, bool(r)) for (s, e, r) in data["woven"]])

    def advance(self, old_tokens, edits, replacements, new_tokens):
        """The tracking after a commit.

        old_tokens:   tokens of the current code (see tokens()).
        edits:        the _Edit objects applied to the current code (may be empty).
        replacements: clang-format's replacements of the edited code.
        new_tokens:   tokens of the formatted code.
        """
        labels = {s: (RETYPED if r else WOVEN) for (s, _, r) in self.woven}
        old = [(s, e, text, labels.get(s, ORIGINAL)) for (s, e, text) in old_tokens]

        # apply() order: by offset, insertions before a replacement at the same offset
        ordered = sorted(edits, key=lambda e: (e.start, 0 if e.is_insert else 1, e.seq))
        replaced = [e for e in ordered if not e.is_insert]

        # where each edit's code lands in the formatted code. Text that clang-format
        # inserts at either edge (e.g. braces around a woven statement) is included.
        spans = []
        delta = 0
        for e in ordered:
            a = e.start + delta
            b = a + len(e.code)
            delta += len(e.code) - (e.end - e.start)
            spans.append((_map_replacements(a, "end", replacements),
                          _map_replacements(b, "start", replacements)))

        def map_old(p):
            q = p
            for e in ordered:           # same as _EditSet.map(p, 'start')
                if e.is_insert:
                    if e.start <= p:
                        q += len(e.code)
                elif e.end <= p:
                    q += len(e.code) - (e.end - e.start)
            return _map_replacements(q, "start", replacements)

        # old tokens: displaced by a replacement, or moved to their new offset
        displaced = {id(e): [] for e in replaced}
        moved = {}
        for tok in old:
            s = tok[0]
            owner = next((e for e in replaced if e.start <= s < e.end), None)
            if owner is not None:
                displaced[id(owner)].append(tok)
            else:
                moved[map_old(s)] = tok[3]

        # new tokens: claimed by the first edit whose span holds them
        claimed = [[] for _ in ordered]
        free = []
        for tok in new_tokens:
            k = next((i for i, (a, b) in enumerate(spans) if a <= tok[0] < b), None)
            (claimed[k] if k is not None else free).append(tok)

        deleted = self.deleted
        new_labels = {}
        for e, toks in zip(ordered, claimed):
            gone = displaced.get(id(e), [])
            deleted += sum(1 for t in gone if t[3] == ORIGINAL)
            # only original or retyped tokens can be retyped again
            sources = [t for t in gone if t[3] != WOVEN]
            matched = _lcs([t[2] for t in toks], [t[2] for t in sources])
            for i, tok in enumerate(toks):
                new_labels[tok[0]] = RETYPED if i in matched else WOVEN
        for tok in free:
            # a token clang-format added away from any weave: woven (code 0 already
            # has braces everywhere, so this should not happen)
            new_labels[tok[0]] = moved.get(tok[0], WOVEN)

        woven = [(s, e, new_labels[s] == RETYPED) for (s, e, _) in new_tokens
                 if new_labels[s] != ORIGINAL]
        return Track(self.original, deleted, woven)


def tokens(source, tu=None, code=None):
    """[(start, end, spelling)] of a source's code, comments dropped."""
    tu = source.translation_unit if tu is None else tu
    code = source.code if code is None else code
    if not code:
        return []
    f = ci.File.from_name(tu, source.path)
    extent = ci.SourceRange.from_locations(ci.SourceLocation.from_offset(tu, f, 0),
                                           ci.SourceLocation.from_offset(tu, f, len(code)))
    return [(t.extent.start.offset, t.extent.end.offset, t.spelling)
            for t in tu.get_tokens(extent=extent) if t.kind != ci.TokenKind.COMMENT]


def _lcs(a, b):
    """Indices of a that a longest common subsequence of a and b matches."""
    lo = 0
    while lo < len(a) and lo < len(b) and a[lo] == b[lo]:
        lo += 1
    hi_a, hi_b = len(a), len(b)
    while hi_a > lo and hi_b > lo and a[hi_a - 1] == b[hi_b - 1]:
        hi_a -= 1
        hi_b -= 1
    matched = set(range(lo)) | set(range(hi_a, len(a)))
    x, y = a[lo:hi_a], b[lo:hi_b]
    if not x or not y:
        return matched
    n, m = len(x), len(y)
    # table[i][j]: LCS length of x[i:] and y[j:]
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        row, below = table[i], table[i + 1]
        xi = x[i]
        for j in range(m - 1, -1, -1):
            row[j] = below[j + 1] + 1 if xi == y[j] else max(below[j], row[j + 1])
    i = j = 0
    while i < n and j < m:
        if x[i] == y[j]:
            matched.add(lo + i)
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return matched
