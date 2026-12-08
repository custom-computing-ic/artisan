from colorama import Fore, Style
import inspect
import itertools
import copy
import clang.cindex as ci

from heterograph.algorithm.dfs import dfs_traversal, StopSearch
from heterograph.utils.display import terminal_cpp
from heterograph.utils.notebook import is_notebook

from artisan.unparser import pretty_print
from artisan.query import query_visitor
from artisan.utils import token_id, shape_type, evaluate
from artisan.weaver import Weave, _EditSet, own_lines
from artisan.errors import WeaveError
from artisan.pragma import Pragma

class CNode:
    class Location:
        def __init__(self, srcname, line, column):
            self.srcname = srcname
            self.line = line
            self.column = column

        def __repr__(self):
            if self.line == 0 and self.column == 0:
                return f"{self.srcname}"
            else:
                return f"{self.srcname}:{self.line}:{self.column}"


    class Range:
        def __init__(self, srcname, line_start, column_start, line_end, column_end):
            self.srcname = srcname
            self.line_start = line_start
            self.column_start = column_start
            self.line_end = line_end
            self.column_end = column_end

        def __repr__(self):
            if self.line_start == self.line_end:
                return f"{self.srcname}:{self.line_start}:[{self.column_start}➼{self.column_end}]"
            else:
                return f"{self.srcname}:{self.line_start}:{self.column_start} ⟼  {self.line_end}:{self.column_end}"

    def _init(self, attrs, cursor):
        class Attrib: pass
        self.__attrs__ = Attrib()
        for attr in attrs:
            setattr(self.__attrs__, attr,  attrs[attr])
        setattr(self, '__cursor__', cursor)

    def __repr__(self):
        return f"<{self.entity} {self.id} {self.location}>"

    @property
    def id(self):
        return self.__attrs__.id

    @property
    def entity(self):
        return self.__attrs__.entity

    @property
    def ancestry(self):
        return self.__attrs__.ancestry

    @property
    def depth(self):
        return self.__attrs__.depth

    @property
    def ast(self):
        return self.__attrs__.ast

    @property
    def module(self):
        return self.__attrs__.module


    @property
    def srcname(self):
        return self.__attrs__.srcname

    # ------------------------------------------------------------ extent
    @property
    def _start0(self):
        # Clang's extent (expansion offsets: a node from a macro covers the macro use)
        if self.__cursor__.kind == ci.CursorKind.TRANSLATION_UNIT:
            return 0
        return self.__cursor__.extent.start.offset

    @property
    def _end0(self):
        if self.__cursor__.kind == ci.CursorKind.TRANSLATION_UNIT:
            return len(self.__attrs__.source.code)
        return self.__cursor__.extent.end.offset

    @property
    def start(self):
        """Byte offset where the node starts in its module's text."""
        return self.__attrs__.start

    @property
    def end(self):
        """Byte offset where the node ends (after its ';' for statements)."""
        return self.__attrs__.end

    @property
    def is_stmt(self):
        """True if the node is a statement or declaration in its own right: an element
        of a block, file, namespace or record, or the body of a loop, if or switch."""
        return self.__attrs__.is_stmt

    @property
    def macro(self):
        """Name of the macro this node was expanded from, or None."""
        return self.__attrs__.macro

    @property
    def is_macro_use(self):
        """True for the node that stands for a whole macro use: 'N' in 'i < N', or
        'SQUARE(x[i])'. The nodes below it are inside the expansion: they have the same
        macro, no text of their own, and cannot be woven."""
        return self.__attrs__.macro_root

    @property
    def value(self):
        """The value of a constant expression (int, float or str), or None.
        Works through macros: for 'i < N' with '#define N 3', the bound's value is 3."""
        return evaluate(self.__cursor__)

    # ------------------------------------------------------------ structure
    @property
    def enclosing_stmt(self):
        """The node itself if it is a statement, else its nearest statement ancestor (or None)."""
        node = self
        while node is not None and not node.is_stmt:
            node = node.parent
        return node

    @property
    def enclosing_block(self):
        """The node itself if it is a block ({ }), else its nearest block ancestor (or None)."""
        node = self
        while node is not None and node.entity != "CompoundStmt":
            node = node.parent
        return node

    @property
    def pragmas(self):
        """Pragmas placed right before this node (OpenMP style), in source order."""
        return [p for p in self.__attrs__.source.pragmas if p.next is self]

    @property
    def inner_pragmas(self):
        """Pragmas placed directly inside this node's block (Vitis HLS style), in source order."""
        return [p for p in self.__attrs__.source.pragmas if p.scope is self]

    @property
    def location(self):
        clang_location = self.__cursor__.location
        return CNode.Location(self.srcname, clang_location.line, clang_location.column)

    @property
    def range(self):
        """Line and column of start and end (the end is exclusive): the same extent as
        node.start and node.end, so it includes a statement's ';', and a node inside a
        macro expansion covers the macro use."""
        source = self.__attrs__.source
        line_start, column_start = source.position(self.start)
        line_end, column_end = source.position(self.end)
        return CNode.Range(self.srcname, line_start, column_start, line_end, column_end)

    @property
    def tag(self):
        loc = self.location
        return "%s_%s_%d_%d" % (self.srcname.replace(".", "_").replace("/", "_"), self.entity.lower(), loc.line, loc.column)

    @property
    def parent(self):
        g = self.ast
        _in = g.in_vx(self.id)
        if len(_in) == 0:
            return None
        else:
            return g[_in[0]]

    @property
    def type(self):
        if self.__cursor__.type.kind == ci.TypeKind.INVALID:
            return None
        else:
            return self.__cursor__.type

    @property
    def shape(self):
        return shape_type(self.type)

    @property
    def num_children(self):
        g = self.ast
        return g.num_out_vx(self.id)

    def child(self, idx):

        if idx >= self.num_children:
            raise IndexError(f"child index '{idx}' exceeds number of children ({self.num_children})!")
        g = self.ast
        _out = g.out_vx(self.id)

        return g[_out[idx]]

    @property
    def children(self):
        g = self.ast
        _out = g.out_vx(self.id)
        if len(_out) == 0:
            return []
        else:
            return [ g[vx] for vx in _out ]

    @property
    def ancestors(self):
        ret = []
        parent = self.parent
        while parent:
            ret.append(parent)
            parent = parent.parent
        return ret

    # until_first_find == True: returns list of ancestors until finding element
    #                     else: return list of ancestors until last element

    def ancestor_search(self, fn, until_first_find=True):
        parent = self.parent
        n = 0
        ret = []
        pos = 0
        last_find_pos = None
        while parent:
            ret.append(parent)
            if fn(parent):
                last_find_pos = pos
                if until_first_find:
                    break

            parent = parent.parent
            pos = pos + 1

        return None if last_find_pos is None else ret[0:last_find_pos+1]

    @property
    def descendants(self):
        root = self.id
        def collect_child(g, vx, synth):
            nonlocal root
            synth = list(itertools.chain(*synth))
            if root != vx:
                synth.append(g[vx])
            return synth
        children = dfs_traversal(g=self.ast, vx=self.id, post=collect_child)
        return children

    def is_outermost(self, context=None):
        if context is None:
            context = lambda node: node.entity == self.entity
        parent = self.parent
        while parent:
            if context(parent):
                return False
            parent = parent.parent
        return True

    def is_innermost(self, context=None):
        if context is None:
            context = lambda node: node.entity == self.entity

        for vx in self.descendants:
            if context(vx):
                return False
        return True

    def rank(self, nodes=None, context=None):
        if context is None:
            # rank all children
            context = lambda node: True

        # level => counter
        counters = { }
        ranks = {  }

        def pre(g, vx, inh):
            nonlocal context, ranks

            if context(g[vx]):
                level = len(inh) + 1
                if level not in counters:
                    counters[level] = 0
                else:
                    counters[level] = counters[level] + 1
                inh_ret = inh + [counters[level]]
                if (nodes is None) or (vx in nodes):
                   ranks[vx] = copy.copy(inh_ret)
            else:
                inh_ret = inh

            return inh_ret

        dfs_traversal(g=self.ast, vx=self.id, pre=pre, inh=[])

        return ranks


    def isentity(self, name):
        return name in self.ancestry


    def view(self, host='0.0.0.0', port='8888', **kwargs):
        g = self.ast

        vx = self.id

        def collect_child(g, vx, synth):
            synth = list(itertools.chain(*synth))
            synth.append(vx)
            return synth

        children = dfs_traversal(g=g, vx=vx, post=collect_child)

        g.view(host=host, port=port, vs=children, **kwargs)

    @property
    def spelling(self):
        return self.__cursor__.spelling

    @property
    def is_stale(self):
        """True once the node's source was re-parsed (by commit): query again, or use
        commit(track=...) to get the new node."""
        return self.__attrs__.generation != self.__attrs__.source.generation

    def _check_current(self):
        if self.is_stale:
            from artisan.errors import StateError
            raise StateError(f"{self.entity} {self.id} is stale: its source was re-parsed by commit() "
                             "(query again, or use commit(track=...))")

    def unparse(self, changes=False, align=False, replace=None):
        """Returns the node's source text. changes=True includes pending weaves;
        replace={node: code} previews replacements without weaving them; align=True
        formats the result with clang-format."""
        self._check_current()
        source = self.__attrs__.source
        if replace:
            edits = _EditSet()
            if changes:
                edits.edits = list(source.edits.edits)
                edits._seq = source.edits._seq
            for node, code in replace.items():
                edits.replace(node.start, node.end, own_lines(code, False, node._in_directive),
                              f"{node.entity} {node.id}")
        elif changes:
            edits = source.edits
        else:
            edits = None

        if edits is None:
            code = source.code[self.start:self.end]
        else:
            code = edits.apply(source.code, self.start, self.end)
        code = code.decode("utf-8")
        if align:
            code = pretty_print(code, source.name)
        return code

    def weave(self, pos, code, *, inline=False):
        """Weaves code relative to this node. pos is one of artisan.weaver's BEFORE, AFTER,
        BEGIN, END, REPLACE (or its string value, e.g. 'before'):
        BEFORE / AFTER: just outside the node (after its ';' for statements);
        BEGIN / END: just inside its braces (a block, or a node whose body is a block);
        REPLACE: replaces the node ('' removes it).
        The code goes on its own lines (newlines before and after it; the commit formats
        them away), so directives and '//' comments are safe; inline=True inserts it
        exactly as given. Weaves are pending until ast.commit(); only clones can be woven."""
        pos = Weave.parse(pos)
        ast = self.ast
        ast._check_writable()
        self._check_current()
        what = f"{self.entity} {self.id} ({self.location})"
        if self.macro is not None and not self.is_macro_use:
            raise WeaveError(f"cannot weave {what}: it is inside the expansion of macro '{self.macro}'")
        edits = self.__attrs__.source.edits
        code = own_lines(code, inline, self._in_directive)
        if pos == Weave.BEFORE:
            edits.insert(self.start, code, what)
        elif pos == Weave.AFTER:
            edits.insert(self.end, code, what)
        elif pos == Weave.REPLACE:
            edits.replace(self.start, self.end, code, what)
        else:
            block = self._block()
            if block is None:
                raise WeaveError(f"cannot weave '{pos}' on {what}: it has no braced body "
                                 "(use a block, or a function or loop with a block body)")
            src = self.__attrs__.source.code
            if src[block.start:block.start + 1] != b"{" or src[block._end0 - 1:block._end0] != b"}":
                raise WeaveError(f"cannot weave '{pos}' on {what}: cannot find its braces")
            if pos == Weave.BEGIN:
                edits.insert(block.start + 1, code, what)
            else:
                edits.insert(block._end0 - 1, code, what)

    @property
    def _in_directive(self):
        # a macro definition's text ('N 8') is inside its '#define' line
        return self.entity == "MacroDefinition"

    def _block(self):
        if self.entity == "CompoundStmt":
            return self
        if self.entity == "IfStmt":
            return None     # ambiguous: use .body or .elsebody
        try:
            body = getattr(self, "body", None)
        except RuntimeError:
            body = None
        if body is not None and body.entity == "CompoundStmt":
            return body
        return None

    def query(self, select, **kwargs):
        ast = self.ast
        return query_visitor(ast, vs=[self.id], select=select, **kwargs)

    def dfs_traversal(self, pre=None, post=None, inh=None):
        ast = self.ast
        dfs_traversal(ast, self.id, pre=pre, post=post, inh=inh)


    def tree(self, info=None, depth=-1):
        """Prints the subtree. Pragmas are listed in the block that contains them, among
        its children in source order, as 'p<k>@<module id>:Pragma <text>'."""
        pragmas = {}
        for p in self.__attrs__.source.pragmas:
            pragmas.setdefault(p._container.id, []).append(p)

        def show(item, level):
            if depth != -1 and level > depth:
                return
            indent = " " * (3 * level) + "├─" if level > 0 else ""
            if isinstance(item, Pragma):
                print(f"{Fore.LIGHTRED_EX}{indent} {item.id}:{Fore.LIGHTBLUE_EX}Pragma"
                      f"{Fore.LIGHTBLACK_EX} {item.srcname}:{item.line} {item.text}{Style.RESET_ALL}")
                return
            info_str = info(item) if info else str(item.range)
            print(f"{Fore.LIGHTRED_EX}{indent} {item.id}:{Fore.LIGHTBLUE_EX}{item.entity}"
                  f"{Fore.LIGHTBLACK_EX} {info_str}{Style.RESET_ALL}")
            pending = list(pragmas.get(item.id, []))   # in source order
            for child in item.children:                # children keep their order
                while pending and pending[0].start < child.start:
                    show(pending.pop(0), level + 1)
                show(child, level + 1)
            for p in pending:
                show(p, level + 1)

        show(self, 0)

    def overlaps(self, node)->bool:
        self_tokens = set([token_id(t) for t in self.tokens ])
        node_tokens = set([token_id(t) for t in node.tokens ])

        intersect = self_tokens.intersection(node_tokens)

        return len(intersect) != 0

    def encloses(self, node)->bool:
        self_tokens = set([token_id(t) for t in self.tokens ])
        node_tokens = set([token_id(t) for t in node.tokens ])

        return self_tokens.issuperset(node_tokens)

    @property
    def tokens(self):
        """Clang tokens of the node's text (iterator)."""
        tu = self.__cursor__.translation_unit
        f = ci.File.from_name(tu, self.__attrs__.source.path)
        start = ci.SourceLocation.from_offset(tu, f, self.start)
        end = ci.SourceLocation.from_offset(tu, f, self.end)
        return tu.get_tokens(extent=ci.SourceRange.from_locations(start, end))

    def help(self, filter:str="*", v:int=0):
        from artisan.factory.engine import info_entity
        info = info_entity(self.entity, filter, v)
        print(info)

















