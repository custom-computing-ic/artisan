"""Sources of an ast: parsing with libclang and building the node tree."""
import bisect
import os.path as osp
from collections import OrderedDict

import clang.cindex as ci

from artisan import utils  # registers extra libclang functions
from artisan.errors import ParseError
from artisan.factory.engine import to_cnode
from artisan.log import logger
from artisan.pragma import collect_pragmas
from artisan.weaver import _EditSet

DIAGNOSTIC_SEVERITY = ['Ignored', 'Note', 'Warning', 'Error', 'Fatal']

CK = ci.CursorKind

# preprocessing records attached to the module (not part of the code structure)
PREPROCESSING_KINDS = {CK.PREPROCESSING_DIRECTIVE, CK.MACRO_DEFINITION,
                       CK.MACRO_INSTANTIATION, CK.INCLUSION_DIRECTIVE}

# nodes whose children are statements or declarations in a sequence
SEQUENCE_KINDS = {CK.COMPOUND_STMT, CK.TRANSLATION_UNIT, CK.NAMESPACE, CK.LINKAGE_SPEC,
                  CK.STRUCT_DECL, CK.CLASS_DECL, CK.UNION_DECL, CK.CLASS_TEMPLATE,
                  CK.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION}

# nodes whose last child is a body statement
LAST_CHILD_BODY_KINDS = {CK.FOR_STMT, CK.WHILE_STMT, CK.CXX_FOR_RANGE_STMT, CK.SWITCH_STMT,
                         CK.CASE_STMT, CK.DEFAULT_STMT, CK.LABEL_STMT}

_WHITESPACE = b" \t\r\n\f\v"


class Source:
    """One source file of an ast: its text, its Clang translation unit and its nodes."""

    def __init__(self, name, path):
        self.name = name          # relative to the ast's workdir
        self.path = path          # absolute path
        self.code = None          # bytes parsed by Clang (the in-memory source of truth)
        self.translation_unit = None
        self.cnodes = None
        self.edits = _EditSet()
        self.pragmas = []
        self.generation = 0       # incremented each time the source is (re)parsed
        self._cursor_index = {}
        self._lines = (None, [])  # (code, offsets where each line starts)

    def position(self, offset):
        """(line, column) of a byte offset, both from 1, as Clang counts them."""
        code, starts = self._lines
        if code is not self.code:
            starts = [0] + [i + 1 for i, c in enumerate(self.code) if c == 10]
            self._lines = (self.code, starts)
        line = bisect.bisect_right(starts, offset)
        return line, offset - starts[line - 1] + 1

    @property
    def module(self):
        return self.cnodes[0] if self.cnodes else None

    @property
    def text(self):
        return None if self.code is None else self.code.decode("utf-8")

    def __repr__(self):
        n = len(self.cnodes) if self.cnodes is not None else 0
        return f"({self.name}, {n} node{'' if n == 1 else 's'})"


class Sources:
    """The sources of an ast, indexed by position and by name."""

    def __init__(self, paths, workdir):
        if len(paths) == 0:
            raise ValueError("no source files specified")
        paths = list(OrderedDict.fromkeys(osp.abspath(p) for p in paths))
        for p in paths:
            if not osp.isfile(p):
                raise FileNotFoundError(f"cannot find source file: {p}")

        common = osp.commonpath([osp.dirname(p) for p in paths])
        if workdir is None:
            workdir = common
        else:
            workdir = osp.abspath(workdir)
            if not osp.isdir(workdir):
                raise FileNotFoundError(f"workdir cannot be found: {workdir}")
            if osp.commonpath([workdir, common]) != workdir:
                raise ValueError(f"workdir '{workdir}' does not contain the sources in '{common}'")
        if workdir == osp.abspath(osp.sep):
            raise ValueError("invalid workdir: the root directory ('/')")

        self.workdir = workdir
        self.db = [Source(osp.relpath(p, workdir), p) for p in paths]
        self._by_name = {s.name: s for s in self.db}
        self._by_tu = {}
        self.idx_vx = {}

    def __len__(self):
        return len(self.db)

    def __iter__(self):
        return iter(self.db)

    def __getitem__(self, item):
        if isinstance(item, int):
            return self.db[item]
        if isinstance(item, str):
            src = self._by_name.get(item)
            if src is None:
                src = self._by_name.get(osp.relpath(osp.abspath(item), self.workdir))
            if src is None:
                raise KeyError(f"invalid source file: {item}")
            return src
        raise TypeError("sources are indexed by position (int) or name (str)")

    def __repr__(self):
        return repr(getattr(self, "db", []))


class SourceManager:
    def __init__(self, ast, paths, flags, workdir):
        self.ast = ast
        self.flags = list(flags)
        self.parse_options = ci.TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD
        self.index = ci.Index.create(excludeDecls=True)
        self.sources = Sources(paths, workdir)

    @property
    def workdir(self):
        return self.sources.workdir

    # -------------------------------------------------------------- cursors
    def get_cnode(self, cursor):
        source = self.sources._by_tu.get(cursor.translation_unit)
        if source is None:
            raise RuntimeError("invalid cursor: its translation unit does not belong to this ast")
        cnode = source._cursor_index.get(cursor)
        if cnode is None:
            raise RuntimeError("cannot translate cursor into a cnode")
        return cnode

    # -------------------------------------------------------------- parsing
    def read(self, source):
        if not osp.isfile(source.path):
            raise FileNotFoundError(f"cannot find source '{source.path}'")
        with open(source.path, "rb") as f:
            return f.read()

    def parse(self, source, code: bytes):
        """Parses code with Clang. Raises ParseError on error-level diagnostics."""
        try:
            tu = ci.TranslationUnit.from_source(filename=source.path,
                                                unsaved_files=[(source.path, code)],
                                                options=self.parse_options,
                                                args=self.flags,
                                                index=self.index)
        except ci.TranslationUnitLoadError as e:
            raise ParseError(source.name, [f"libclang could not parse the file ({e})"]) from e

        errors = []
        for diag in tu.diagnostics:
            if diag.severity >= 3:
                loc = diag.location
                fname = self._display_path(loc.file.name) if loc.file else source.name
                errors.append(f"{fname}:{loc.line}:{loc.column}: "
                              f"{DIAGNOSTIC_SEVERITY[diag.severity].lower()}: {diag.spelling}")
        if errors:
            raise ParseError(source.name, errors)
        return tu

    def _display_path(self, path):
        """Paths inside the workdir are shown relative to it (as source names are)."""
        rel = osp.relpath(osp.abspath(path), self.workdir)
        return path if rel == ".." or rel.startswith(".." + osp.sep) else rel

    def install(self, source, tu, code: bytes):
        """Replaces the nodes of a source with those of a parsed translation unit."""
        if source.cnodes is not None:
            self.remove(source)
        source.code = code
        source.translation_unit = tu
        source.generation += 1
        self.sources._by_tu[tu] = source
        self._build(source, tu)
        source.pragmas = collect_pragmas(source)
        source.edits.clear()
        logger.info(f"loaded {source.name} ({len(source.cnodes)} nodes)")

    def load(self, source, code=None):
        code = self.read(source) if code is None else code
        tu = self.parse(source, code)
        self.install(source, tu, code)

    def rebuild(self, parsed):
        """Rebuilds the whole tree after a commit, numbering the nodes from 0 in source
        order, so node IDs depend only on the code (as when the files are loaded).

        parsed: {source: (tu, code)} for the re-parsed sources; the other sources keep
        their translation unit and code. Every node of the previous tree becomes stale.
        Graph-level properties (ast.pmap[key] with a non-element key) are kept.
        """
        ast = self.ast
        graph_props = dict(ast.pmap)
        vstyle = ast.vstyle
        ast.read_only = False
        ast.erase()                       # also resets the vertex ID counter
        ast.vstyle = vstyle
        for key, value in graph_props.items():
            ast.pmap[key] = value
        ast.read_only = True
        self.sources.idx_vx.clear()
        for source in self.sources:
            tu, code = parsed.get(source, (source.translation_unit, source.code))
            self.sources._by_tu.pop(source.translation_unit, None)
            source._cursor_index = {}
            source.cnodes = None          # detached: the graph is already empty
            self.install(source, tu, code)

    def remove(self, source):
        ast = self.ast
        ast.read_only = False
        ast.remove_subgraph(source.module.id)
        ast.read_only = True
        for cnode in source.cnodes:
            del self.sources.idx_vx[cnode.id]
        self.sources._by_tu.pop(source.translation_unit, None)
        source._cursor_index = {}
        source.cnodes = None
        source.code = None
        source.translation_unit = None
        source.pragmas = []

    # -------------------------------------------------------------- tree
    def _build(self, source, tu):
        ast = self.ast
        path = source.path
        code = source.code

        cnodes = []
        index = {}
        visited = set()     # each cursor is visited once (e.g. 'struct X {...} x;')
        children_of = {}    # vx -> [child cnodes]

        def in_main_file(cursor):
            f = cursor.location.file
            return f is not None and f.name == path

        ast.read_only = False
        # iterative pre-order traversal: (cursor, parent cnode, depth)
        stack = [(tu.cursor, None, 0)]
        while stack:
            cursor, parent, depth = stack.pop()
            if cursor in visited:
                continue
            visited.add(cursor)

            if cursor.kind != CK.TRANSLATION_UNIT and not in_main_file(cursor):
                continue

            kids = list(cursor.get_children())
            transparent = (cursor.kind == CK.UNEXPOSED_EXPR or
                           (cursor.kind == CK.UNEXPOSED_STMT and len(kids) == 1))
            if transparent and parent is not None:
                node = parent
                child_depth = depth
            else:
                vx = ast.add_vx()
                attrs = {'ast': ast, 'id': vx, 'depth': depth,
                         'module': cnodes[0] if cnodes else None,
                         'srcname': source.name, 'source': source,
                         'generation': source.generation}
                node = to_cnode(cursor=cursor, attrs=attrs)
                cnodes.append(node)
                index[cursor] = node
                children_of[vx] = []
                if parent is not None:
                    ast.add_edge(parent.id, vx)
                    children_of[parent.id].append(node)
                child_depth = depth + 1

            for k in reversed(kids):
                stack.append((k, node, child_depth))
        ast.read_only = True

        source.cnodes = cnodes
        source._cursor_index = index
        for cnode in cnodes:
            self.sources.idx_vx[cnode.id] = cnode

        # macro expansions in this file: (start, end, name)
        macros = [(n._start0, n._end0, n.spelling) for n in cnodes
                  if n.__cursor__.kind == CK.MACRO_INSTANTIATION]

        def macro_of(start, end):
            for (ms, me, name) in macros:
                if ms <= start and end <= me:
                    return (ms, me, name)
            return None

        # extents, statements and macros (parents come before children in 'cnodes')
        parent_of = {}
        for cnode in cnodes:
            for k in children_of[cnode.id]:
                parent_of[k.id] = cnode

        for cnode in cnodes:
            a = cnode.__attrs__
            start, end = cnode._start0, cnode._end0
            parent = parent_of.get(cnode.id)

            m = macro_of(start, end) if cnode.__cursor__.kind not in PREPROCESSING_KINDS else None
            a.macro = m[2] if m else None
            pm = parent.__attrs__.macro_range if parent is not None else None
            a.macro_range = (m[0], m[1]) if m else None
            a.macro_root = m is not None and pm != a.macro_range
            if m is not None and not a.macro_root:
                # inside an expansion: no text of its own, so it covers the macro use
                # (tokens from macro arguments would otherwise be empty)
                start, end = m[0], m[1]

            a.is_stmt = parent is not None and _is_body(cnode, parent, children_of[parent.id])
            if a.is_stmt and end > start and code[end - 1:end] != b";" \
               and not (cnode.__cursor__.kind.is_statement() and code[end - 1:end] == b"}"):
                p = end
                while p < len(code) and code[p] in _WHITESPACE:
                    p += 1
                if code[p:p + 1] == b";":
                    end = p + 1
            a.start = start
            a.end = end


def _is_body(cnode, parent, siblings):
    """True if cnode is a statement or declaration in its own right (it ends with ';'
    when it is not a block): an element of a block, file, namespace or record, or the
    body of a loop, if, switch or label."""
    kind = parent.__cursor__.kind
    if cnode.__cursor__.kind in PREPROCESSING_KINDS:
        return False
    if kind in SEQUENCE_KINDS:
        return True
    if not siblings:
        return False
    if kind in LAST_CHILD_BODY_KINDS:
        return siblings[-1] is cnode
    if kind == CK.DO_STMT:
        return siblings[0] is cnode
    if kind == CK.IF_STMT:
        return cnode in siblings[1:3]
    return False
