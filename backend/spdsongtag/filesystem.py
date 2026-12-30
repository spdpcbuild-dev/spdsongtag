"""Constrain paths to the configured library. Linux dirfds, no symlinks."""
import contextlib
import hashlib
import os
import stat
from pathlib import PurePosixPath

class SafetyError(Exception):
    pass

def components(relative, *, directory=False):
    if not isinstance(relative, str) or "\x00" in relative or "\\" in relative:
        raise SafetyError("unsafe_path")
    if relative in ("", ".") and directory:
        return []
    parts = relative.split("/")
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise SafetyError("unsafe_path")
    return parts

@contextlib.contextmanager
def directory_fd(root, relative=""):
    parts = components(relative, directory=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        # Only descendants of configured root; do not follow symlinks.
        for part in parts:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        yield fd
    finally:
        os.close(fd)

@contextlib.contextmanager
def parent_fd(root, relative):
    parts = components(relative)
    with directory_fd(root, "/".join(parts[:-1])) as fd:
        yield fd, parts[-1]

def regular_fd(parent, name, *, write=False):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    s = os.fstat(fd)
    if not stat.S_ISREG(s.st_mode) or (write and s.st_nlink != 1):
        os.close(fd)
        raise SafetyError("unsafe_file")
    return fd

@contextlib.contextmanager
def safe_file(root, relative, *, write=False):
    with parent_fd(root, relative) as (parent, name):
        fd = regular_fd(parent, name, write=write)
        with os.fdopen(fd, "rb") as f:
            yield f

def digest_file(f):
    h = hashlib.sha256()
    f.seek(0)
    while True:
        chunk = f.read(1024 * 1024)
        if not chunk: break
        h.update(chunk)
    f.seek(0)
    return h.hexdigest()

def identity(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)

def stored_identity(row):
    return (row["device"], row["inode"], row["size"], row["mtime_ns"])

def check_entry(parent, name, expected, *, write=True):
    s = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISREG(s.st_mode) or (write and s.st_nlink != 1) or identity(s) != identity(expected):
        raise SafetyError("changed_file")
    return s

def scope_prefix(scope):
    parts = components(scope, directory=True)
    return "/".join(parts)

def within_scope(path, scope):
    return not scope or path == scope or path.startswith(scope + "/")

def discover(root, scope, extensions, excluded=None):
    """Iterative discovery. Opening every directory through a no-follow dirfd."""
    stack = [scope_prefix(scope)]
    excluded = set(excluded or ())
    while stack:
        folder = stack.pop()
        if folder in excluded: continue
        try:
            with directory_fd(root, folder) as fd:
                with os.scandir(fd) as entries:
                    for e in entries:
                        rel = f"{folder}/{e.name}" if folder else e.name
                        if e.name.startswith(".spdsongtag-") or e.is_symlink(): continue
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if rel not in excluded: stack.append(rel)
                            elif e.is_file(follow_symlinks=False) and PurePosixPath(e.name).suffix.lower() in extensions:
                                yield rel
                        except OSError:
                            yield ("error", rel)
        except OSError:
            yield ("error", folder)
