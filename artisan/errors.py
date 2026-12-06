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
