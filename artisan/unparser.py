"""Code formatting with clang-format."""
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

STYLE = ("{BasedOnStyle: Google, BreakBeforeBraces: Allman, SortIncludes: false, "
         "BreakStringLiterals: false, ColumnLimit: 5000, AllowShortFunctionsOnASingleLine: false, "
         "AllowShortBlocksOnASingleLine: false, InsertBraces: true}")


def _clang_format(data: bytes, filename, extra):
    exe = shutil.which("clang-format")
    if exe is None:
        raise RuntimeError("clang-format is required to format code, but it is not on PATH")
    cmd = [exe, f"-style={STYLE}", f"--assume-filename={filename or 'code.cpp'}"] + extra
    p = subprocess.run(cmd, input=data, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"clang-format failed: {p.stderr.decode(errors='replace')}")
    return p.stdout


def format_code(code: bytes, filename=None):
    """Formats code. Returns (formatted code, replacements), where each replacement is
    (offset, length, text) in bytes relative to the input, sorted by offset."""
    xml = _clang_format(code, filename, ["--output-replacements-xml"])
    root = ET.fromstring(xml.decode("utf-8"))
    replacements = []
    for r in root.iter("replacement"):
        replacements.append((int(r.get("offset")), int(r.get("length")), (r.text or "").encode("utf-8")))
    replacements.sort(key=lambda r: r[0])

    # pragma text is kept exactly as written (e.g. 'II=1' must not become 'II = 1')
    protected = _pragma_ranges(code)
    if protected:
        replacements = [r for r in replacements
                        if not any(s <= r[0] and r[0] + r[1] <= e for (s, e) in protected)]

    out = bytearray()
    pos = 0
    for (offset, length, text) in replacements:
        out += code[pos:offset]
        out += text
        pos = offset + length
    out += code[pos:]
    return bytes(out), replacements


_PRAGMA = re.compile(rb"^[ \t]*#[ \t]*pragma\b", re.MULTILINE)


def _pragma_ranges(code: bytes):
    """Byte ranges of pragma lines after the '#pragma' keyword, up to the end of the
    logical line (backslash continuations included)."""
    ranges = []
    for m in _PRAGMA.finditer(code):
        p = m.end()
        while True:
            nl = code.find(b"\n", p)
            if nl == -1:
                nl = len(code)
                break
            q = nl - 1
            if q >= 0 and code[q:q + 1] == b"\r":
                q -= 1
            if q >= 0 and code[q:q + 1] == b"\\":
                p = nl + 1
                continue
            break
        ranges.append((m.end(), nl))
    return ranges


def pretty_print(code: str, filename=None):
    """Formats a code string (used by unparse(align=True))."""
    return format_code(code.encode("utf-8"), filename)[0].decode("utf-8")
