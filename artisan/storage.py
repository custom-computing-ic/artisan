import os.path as osp
import shutil


def copy_tree(src, target, ignore_names=()):
    """Copies folder 'src' to 'target' (replacing it). A target inside src is not copied
    into itself; entries named in ignore_names are skipped."""
    src = osp.abspath(src)
    target = osp.abspath(target)

    if osp.isdir(target):
        shutil.rmtree(target)

    def ignore(d, files):
        skip = []
        for f in files:
            path = osp.join(d, f)
            if f in ignore_names:
                skip.append(f)
            elif osp.isdir(path) and osp.commonpath([path, target]) == path:
                skip.append(f)   # the target itself, or a folder that contains it
        return skip

    shutil.copytree(src, target, ignore=ignore, symlinks=True)
