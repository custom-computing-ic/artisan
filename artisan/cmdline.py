"""Compiler flags: splitting a command line, environment defaults and path handling."""
import os
import os.path as osp
import shlex

# flags whose value is a path; the value may follow as the next argument ("-I dir")
# or be joined to the flag ("-Idir")
PATH_FLAGS = ("-I", "-isystem", "-iquote", "-idirafter", "-include", "-imacros", "-isysroot")

# flags that take the next argument as their value when written separately
VALUE_FLAGS = PATH_FLAGS + ("-D", "-U", "-x", "-o", "-Xclang", "-target",
                            "--cuda-path", "-working-directory")

DEFAULT_FLAGS_ENV = "ARTISAN_CXXFLAGS"


def _as_list(value, what):
    if value is None:
        return []
    if isinstance(value, (str, os.PathLike)):
        return [os.fspath(value)]
    try:
        return [os.fspath(v) for v in value]
    except TypeError:
        raise TypeError(f"{what} must be a string or a list of strings") from None


def sources_list(sources):
    srcs = _as_list(sources, "sources")
    if not srcs:
        raise ValueError("no source files specified")
    return srcs


def flags_list(flags):
    return _as_list(flags, "flags")


def split_cmdline(cmd):
    """Splits a command line into (sources, flags).

    Every argument that starts with '-' is a flag; a flag in VALUE_FLAGS takes the
    following argument as its value. Any other argument is a source file."""
    if not isinstance(cmd, str):
        raise TypeError("from_cmdline expects a string")
    args = shlex.split(cmd)
    sources, flags = [], []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg.startswith("-"):
            flags.append(arg)
            if arg in VALUE_FLAGS:
                if i + 1 >= len(args):
                    raise ValueError(f"flag '{arg}' expects a value")
                flags.append(args[i + 1])
                i += 1
        else:
            sources.append(arg)
        i += 1
    return sources, flags


def default_flags():
    """Flags from the ARTISAN_CXXFLAGS environment variable (set by the Conda environment)."""
    return shlex.split(os.environ.get(DEFAULT_FLAGS_ENV, ""))


def _map_paths(flags, fn):
    out = []
    i = 0
    while i < len(flags):
        arg = flags[i]
        if arg in PATH_FLAGS:
            if i + 1 < len(flags):
                out.extend([arg, fn(flags[i + 1])])
                i += 2
                continue
        else:
            # joined form, e.g. "-Iinc"; longest flag first so "-isystem" is not read as "-i..."
            for f in sorted(PATH_FLAGS, key=len, reverse=True):
                if arg.startswith(f) and len(arg) > len(f):
                    arg = f + fn(arg[len(f):])
                    break
        out.append(arg)
        i += 1
    return out


def absolute_paths(flags, base):
    """Makes the paths of include-like flags absolute, relative to 'base'."""
    return _map_paths(flags, lambda p: p if osp.isabs(p) else osp.normpath(osp.join(base, p)))


def remap_paths(flags, old_root, new_root):
    """Rewrites include-like paths inside 'old_root' so they point inside 'new_root'."""
    def fn(p):
        if osp.isabs(p) and osp.commonpath([p, old_root]) == old_root:
            return osp.normpath(osp.join(new_root, osp.relpath(p, old_root)))
        return p
    return _map_paths(flags, fn)


def relative_paths(flags, root):
    """Rewrites include-like paths inside 'root' relative to it (other paths are kept)."""
    def fn(p):
        if osp.isabs(p) and osp.commonpath([p, root]) == root:
            return osp.relpath(p, root)
        return p
    return _map_paths(flags, fn)
