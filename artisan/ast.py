"""The Ast: a program's sources parsed into one graph of nodes.

An ast loaded from your files (an *original*) is read-only: it can be queried and
analysed, and its files are never written. To change code, clone it:

    ast = Ast("main.cpp")
    with ast.clone() as w:            # a formatted copy in a temporary folder
        loop = w.query("l{ForStmt}")[0].l
        loop.weave("before", "// hot loop\\n")
        w.commit()                    # re-parses and writes the clone's files
        result = w.exec()             # runs 'make -f artisan.make' in the clone
    # the clone's folder is deleted here (unless clone(keep=True))
"""
import html
import json
import os
import os.path as osp
import re
import shlex
import shutil
import tempfile

import clang.cindex as ci
from heterograph import hgraph
from heterograph.utils.display import terminal_cpp

from artisan import cmdline, execution, storage, tracking
from artisan.errors import StateError, WeaveError
from artisan.log import logger
from artisan.query import query_visitor
from artisan.source_manager import PREPROCESSING_KINDS, SourceManager
from artisan.unparser import format_code, pretty_print
from artisan.weaver import _map_replacements

META_DIR = ".artisan"
META_FILE = "ast.json"
MAKEFILE = "artisan.make"
META_VERSION = 3        # 3: edit tracking (Artisan 2.2)
_PRAGMA_ID = re.compile(r"p(\d+)@(\d+)")


class Ast(hgraph.HGraph):

    def __init__(self, sources, *, flags=None, std=None, defaults=True, workdir=None):
        """Parses one or more source files.

        sources:  a path or a list of paths (any language libclang supports; Clang picks
                  the language from the extension, or from flags such as ['-x', 'c++']).
        flags:    compiler flags, e.g. ['-Iinc', '-DN=4']. Relative include paths are
                  relative to the current directory.
        std:      language standard, e.g. 'c++20' or 'c11' (default: Clang's default).
        defaults: add the flags in $ARTISAN_CXXFLAGS (set by the Conda environment).
        workdir:  the project folder, copied by clone() (default: the folder that
                  contains all sources).
        """
        super().__init__()
        srcs = cmdline.sources_list(sources)
        user_flags = cmdline.absolute_paths(cmdline.flags_list(flags), os.getcwd())
        self._setup(srcs, user_flags, std, defaults, workdir, is_clone=False, keep=True)

    @classmethod
    def from_cmdline(cls, cmd, *, std=None, defaults=True, workdir=None):
        """Creates an ast from a command line string, e.g. 'fib.cpp gcd.cpp -Iinc -DN=4'."""
        sources, flags = cmdline.split_cmdline(cmd)
        return cls(sources, flags=flags, std=std, defaults=defaults, workdir=workdir)

    @classmethod
    def open(cls, path):
        """Reopens a clone kept with clone(keep=True). The result is an editable clone
        that is not deleted automatically."""
        workdir = osp.abspath(path)
        meta_path = osp.join(workdir, META_DIR, META_FILE)
        if not osp.isfile(meta_path):
            raise FileNotFoundError(f"not an Artisan clone (missing {META_DIR}/{META_FILE}): {workdir}")
        with open(meta_path) as f:
            meta = json.load(f)
        version = meta.get("version", 0)
        if version > META_VERSION:
            raise StateError(f"the clone was written by a newer Artisan ({META_DIR}/{META_FILE} "
                             f"version {version}; this Artisan reads up to {META_VERSION}): {workdir}")
        ast = cls.__new__(cls)
        hgraph.HGraph.__init__(ast)
        flags = cmdline.absolute_paths(meta["flags"], workdir)
        ast._setup([osp.join(workdir, s) for s in meta["sources"]], flags, meta.get("std"),
                   meta.get("defaults", True), workdir, is_clone=True, keep=True)
        tracks = meta.get("tracking")       # absent before version 3: not tracked
        if tracks is not None:
            ast._tracking = {name: tracking.Track.from_json(t) for name, t in tracks.items()}
        return ast

    def _setup(self, paths, user_flags, std, defaults, workdir, *, is_clone, keep):
        self.vstyle = {'label': Ast.label_vx}
        self._user_flags = list(user_flags)
        self._std = std
        self._defaults = bool(defaults)
        self._is_clone = is_clone
        self._keep = keep
        self._discarded = False
        self._tracking = None     # {source name: tracking.Track}; None: not tracked
        flags = list(self._user_flags)
        if self._defaults:
            flags += cmdline.default_flags()
        if std:
            flags.append(f"-std={std}")
        self.source_manager = SourceManager(self, paths, flags, workdir)
        logger.info(f"loading {'clone' if is_clone else 'ast'} ({self.workdir})")
        for src in self.sources:
            self.source_manager.load(src)

    # ------------------------------------------------------------ properties
    @property
    def is_clone(self):
        return self._is_clone

    @property
    def workdir(self):
        return self.source_manager.workdir

    @property
    def sources(self):
        return self.source_manager.sources

    @property
    def module(self):
        """The module (top node) of the only source; use sources[i].module with several sources."""
        if len(self.sources) != 1:
            raise ValueError(f"the ast has {len(self.sources)} sources: use ast.sources[i].module")
        return self.sources[0].module

    @property
    def flags(self):
        """The flags given by the user (without the environment defaults)."""
        return list(self._user_flags)

    @property
    def std(self):
        return self._std

    @property
    def has_changes(self):
        return any(len(src.edits) > 0 for src in self.sources)

    @property
    def pragmas(self):
        """All pragmas of all sources, in source order."""
        return [p for src in self.sources for p in src.pragmas]

    def __getitem__(self, idx):
        """The node with ID idx (an int), or the pragma with ID idx ('p<k>@<module id>')."""
        if isinstance(idx, str):
            m = _PRAGMA_ID.fullmatch(idx)
            if m:
                k, module_id = int(m[1]), int(m[2])
                for source in self.sources:
                    if source.module.id == module_id and k < len(source.pragmas):
                        return source.pragmas[k]
            raise KeyError(f"cannot find pragma: {idx}")
        cnode = self.sources.idx_vx.get(idx)
        if cnode is None:
            raise KeyError(f"cannot find cnode: {idx}")
        return cnode

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._is_clone and not self._keep and not self._discarded:
            self.discard()
        return False

    def __repr__(self):
        kind = "clone" if self._is_clone else "original"
        names = ", ".join(s.name for s in self.sources)
        return f"<Ast {kind} {self.workdir} [{names}]>"

    def _check_writable(self):
        if self._discarded:
            raise StateError("the clone was discarded")
        if not self._is_clone:
            raise WeaveError("the ast is read-only (an original): clone it first, "
                             "e.g. 'with ast.clone() as w: ...'")

    # ------------------------------------------------------------ queries
    def query(self, select, **kwargs):
        return query_visitor(self, vs=self.source, select=select, **kwargs)

    def find(self, source, line, column):
        """The innermost node at (line, column) of a source, or None. Code is preferred
        over preprocessing records (a MacroInstantiation overlaps the code it expands to),
        and within a macro use the node is the macro use itself: nodes inside the
        expansion have no text of their own."""
        src = self.sources[source]
        tu = src.translation_unit
        f = ci.File.from_name(tu, src.path)
        offset = ci.SourceLocation.from_position(tu, f, line, column).offset
        node = src.module
        while True:
            hits = [k for k in node.children if k.start <= offset < k.end]
            if not hits:
                return node if node is not src.module else None
            code = [k for k in hits if k.__cursor__.kind not in PREPROCESSING_KINDS]
            node = (code or hits)[0]
            if node.macro is not None:
                return node

    def tree(self, info=None, depth=-1):
        for source in self.sources:
            source.module.tree(info, depth)

    def unparse(self, changes=False, align=False):
        code = ""
        for source in self.sources:
            if len(self.sources) > 1:
                code += f"===========[{source.name}]============\n"
            code += source.module.unparse(changes=changes, align=align)
        return code

    # ------------------------------------------------------------ lifecycle
    def clone(self, name=None, *, keep=False, overwrite=False):
        """Copies the workdir to a new folder, formats the sources (clang-format, with
        braces added to every body) and returns the copy as an editable ast.

        name:      target folder (default: a new temporary folder).
        keep:      keep the folder when a 'with' block ends (reopen it with Ast.open).
        overwrite: replace the target folder if it exists.
        """
        if self._discarded:
            raise StateError("the clone was discarded")
        if self.has_changes:
            raise StateError("cannot clone: the ast has uncommitted changes (commit() or reset() first)")

        if name is None:
            target = tempfile.mkdtemp(prefix="artisan-clone-")
        else:
            target = osp.abspath(os.fspath(name))
            if target == self.workdir:
                raise ValueError(f"cannot clone into the ast's own workdir: {target}")
            if osp.isfile(target):
                raise FileExistsError(f"cannot clone: '{target}' is a file")
            if osp.exists(target) and not overwrite:
                raise FileExistsError(f"cannot clone: '{target}' exists (use overwrite=True)")

        logger.info(f"cloning {self.workdir} -> {target}")
        try:
            storage.copy_tree(self.workdir, target, ignore_names={META_DIR})
            replacements = {}
            for src in self.sources:
                code, replacements[src.name] = format_code(src.code, src.name)
                with open(osp.join(target, src.name), "wb") as f:
                    f.write(code)

            flags = cmdline.remap_paths(self._user_flags, self.workdir, target)
            new = Ast.__new__(Ast)
            hgraph.HGraph.__init__(new)
            new._setup([osp.join(target, s.name) for s in self.sources], flags, self._std,
                       self._defaults, target, is_clone=True, keep=keep)

            # tracking: a clone of an original starts at code 0; a clone of a clone
            # carries its parent's tracking forward (an untracked clone stays untracked)
            if not self._is_clone:
                new._tracking = {s.name: tracking.Track.start(tracking.tokens(s))
                                 for s in new.sources}
            elif self._tracking is not None:
                new._tracking = {
                    s.name: self._tracking[s.name].advance(
                        tracking.tokens(s), [], replacements[s.name], tracking.tokens(n))
                    for s, n in zip(self.sources, new.sources)}
            new._write_meta()
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        return new

    def commit(self, *, track=None):
        """Applies the pending weaves: re-parses the changed sources, formats them and
        writes them to the clone's folder. If any source fails to parse, ParseError is
        raised and nothing changes. On success the whole tree is rebuilt with node IDs
        numbered from 0 in source order (as when loading the files), so every node
        queried before the commit is stale.

        track: nodes of this ast; returns the corresponding nodes after the commit.
        """
        self._check_writable()
        sm = self.source_manager
        changed = [src for src in self.sources if len(src.edits) > 0]

        # where each tracked node will be, before anything changes
        plans = []
        if track is not None:
            for node in track:
                if node.ast is not self:
                    raise ValueError(f"tracked node {node.id} does not belong to this ast")
                plans.append(_TrackPlan(node))

        logger.info(f"committing {len(changed)} source(s)")
        parsed = []
        for src in changed:
            code = src.edits.apply(src.code)
            formatted, replacements = format_code(code, src.name)
            tu = sm.parse(src, formatted)
            parsed.append((src, tu, formatted, replacements))

        for plan in plans:
            for (src, _, _, replacements) in parsed:
                if src is plan.source:
                    plan.map(replacements)

        tracks = None
        if self._tracking is not None:
            tracks = dict(self._tracking)
            for (src, tu, code, replacements) in parsed:
                tracks[src.name] = tracks[src.name].advance(
                    tracking.tokens(src), src.edits.edits, replacements,
                    tracking.tokens(src, tu, code))

        for (src, tu, code, _) in parsed:
            with open(src.path, "wb") as f:
                f.write(code)
        if parsed:
            # renumber the whole tree, so node IDs depend only on the code
            sm.rebuild({src: (tu, code) for (src, tu, code, _) in parsed})
            if tracks is not None:
                self._tracking = tracks
                self._write_meta()

        if track is not None:
            return [plan.resolve() for plan in plans]
        return None

    def stats(self):
        """Edit tracking of a clone, as token counts from code 0 (the clone of the
        original, as clone() first wrote it) to the latest commit:

            original: tokens of code 0
            woven:    tokens of the current code that weaves wrote
            deleted:  tokens of code 0 that replacements removed
            retyped:  woven tokens that reproduce the code-0 tokens they replaced
                      (part of both woven and deleted)

        Tokens are libclang's, without comments. Pending weaves are not counted.
        """
        if not self._is_clone:
            raise StateError("stats() needs a clone: an original has no edits to count")
        if self._tracking is None:
            raise StateError("the clone has no edit tracking (it was cloned before Artisan 2.2)")
        total = {"original": 0, "woven": 0, "deleted": 0, "retyped": 0}
        for track in self._tracking.values():
            for key, value in track.counts().items():
                total[key] += value
        return total

    def reset(self):
        """Discards the pending weaves."""
        for src in self.sources:
            src.edits.clear()

    def export(self, path, *, overwrite=False):
        """Copies the workdir, with the ast's (committed) code, to another folder."""
        if self.has_changes:
            raise StateError("cannot export: the ast has uncommitted changes (commit() or reset() first)")
        target = osp.abspath(os.fspath(path))
        if target == self.workdir:
            raise ValueError(f"cannot export into the ast's own workdir: {target}")
        if osp.isfile(target):
            raise FileExistsError(f"cannot export: '{target}' is a file")
        if osp.exists(target) and not overwrite:
            raise FileExistsError(f"cannot export: '{target}' exists (use overwrite=True)")
        storage.copy_tree(self.workdir, target, ignore_names={META_DIR})
        for src in self.sources:
            with open(osp.join(target, src.name), "wb") as f:
                f.write(src.code)
        return target

    def exec(self, cmd=None, *, env=None, echo=True, timeout=None):
        """Runs a command in the clone's folder and returns an ExecResult.

        cmd:  a command (string or list); default: 'make -f artisan.make'.
        env:  extra environment variables. Artisan also sets AST_WORKDIR, AST_SOURCES,
              AST_FLAGS and ARTISAN_TRACE (the trace file read into result.trace).
        echo: print the command's output while it runs.
        """
        if self._discarded:
            raise StateError("the clone was discarded")
        if not self._is_clone:
            raise StateError("only clones can be executed: clone the ast first")
        if self.has_changes:
            raise StateError("cannot execute: the ast has uncommitted changes (commit() or reset() first)")
        if cmd is None:
            if not osp.isfile(osp.join(self.workdir, MAKEFILE)):
                raise FileNotFoundError(f"expecting '{MAKEFILE}' in {self.workdir} (or pass cmd=...)")
            cmd = ["make", "-f", MAKEFILE]

        flags = list(self._user_flags) + ([f"-std={self._std}"] if self._std else [])
        _env = {"AST_WORKDIR": self.workdir,
                "AST_SOURCES": shlex.join(s.path for s in self.sources),
                "AST_FLAGS": shlex.join(flags)}
        if env:
            _env.update({k: str(v) for k, v in env.items()})
        logger.info(f"executing {cmd} in {self.workdir}")
        trace = osp.join(self.workdir, META_DIR, "trace.jsonl")
        return execution.run(cmd, cwd=self.workdir, env=_env, trace_path=trace,
                             echo=echo, timeout=timeout)

    def discard(self):
        """Deletes a clone's folder."""
        if not self._is_clone:
            raise StateError("only clones can be discarded")
        if not self._discarded:
            shutil.rmtree(self.workdir, ignore_errors=True)
            self._discarded = True
            logger.info(f"discarded {self.workdir}")

    def _write_meta(self):
        # paths inside the workdir are stored relative to it, so a kept clone can be moved
        workdir = self.workdir
        meta = {"version": META_VERSION,
                "sources": [s.name for s in self.sources],
                "flags": cmdline.relative_paths(self._user_flags, workdir),
                "std": self._std, "defaults": self._defaults,
                "tracking": None if self._tracking is None else
                            {name: t.to_json() for name, t in self._tracking.items()}}
        os.makedirs(osp.join(workdir, META_DIR), exist_ok=True)
        with open(osp.join(workdir, META_DIR, META_FILE), "w") as f:
            json.dump(meta, f, indent=2)


    # ------------------------------------------------------------ graph viewing
    @staticmethod
    def label_vx(ast, vx):
        cnode = ast[vx]
        r = cnode.range
        loc = html.escape("(%d:%d)-(%d:%d)" % (r.line_start, r.column_start, r.line_end, r.column_end))
        spec = (r'<TABLE BORDER="0"><TR><TD ALIGN="CENTER"><B>%s (%d)</B></TD></TR><TR><TD ALIGN="CENTER">'
                r'<b><FONT COLOR="#BA2E00"> %s</FONT></b></TD></TR> </TABLE>') % (cnode.entity, vx, loc)
        return r'<%s>' % spec

    @staticmethod
    def on_hover(ast, elem):
        if type(elem) == int:
            cnode = ast[elem]
            print("========================[cnode: %d]===" % cnode.id)
            print(terminal_cpp(cnode.unparse(align=True)))
            return True
        return False


class _TrackPlan:
    """Follows one node through a commit using exact offset maps."""

    def __init__(self, node):
        self.node = node
        self.source = node.__attrs__.source
        self.entity = node.entity
        edits = self.source.edits
        self.start = node.start
        self.end = node.end
        if len(edits) == 0:
            return                       # unchanged source: same offsets, new node
        if edits.destroys(node.start, node.end):
            raise WeaveError(f"tracked node {node.id} ({node.entity} at {node.location}) "
                             "is removed or cut by a replacement")
        self.start = edits.map(node.start, "start")
        self.end = edits.map(node.end, "end")

    def map(self, replacements):
        self.start = _map_replacements(self.start, "start", replacements)
        self.end = _map_replacements(self.end, "end", replacements)

    def resolve(self):
        candidates = [n for n in self.source.cnodes
                      if n.start == self.start and n.entity == self.entity]
        if not candidates:
            raise RuntimeError(f"internal error: cannot find tracked node {self.node.id} "
                               f"({self.entity}) after commit")
        exact = [n for n in candidates if n.end == self.end]
        return (exact or candidates)[0]
