class ParseError(RuntimeError):
    """Raised when Clang reports error-level diagnostics while parsing a source.

    Attributes:
        srcname: the source file that failed to parse.
        diagnostics: list of formatted error-level diagnostics (strings).
    """

    def __init__(self, srcname, diagnostics):
        self.srcname = srcname
        self.diagnostics = list(diagnostics)
        msg = f"cannot parse '{srcname}':\n" + "\n".join(self.diagnostics)
        super().__init__(msg)


class WeaveError(RuntimeError):
    """Raised when a weave is invalid: a read-only ast, an unknown position, a node
    without braces for 'begin'/'end', code inside a macro expansion, or an edit that
    overlaps another one."""


class StateError(RuntimeError):
    """Raised when an operation does not fit the ast's state, e.g. cloning or executing
    with uncommitted changes, or executing an original (non-clone) ast."""
