"""Owner-only paths and durable, no-replacement capture writes."""

import os
from pathlib import Path
import stat
import tempfile

from scripts.cbbd_cache import require_private
from scripts.prospective.contracts import MAX_BYTES, Rejected


def private_root(path, *, create=True):
    root = Path(path).absolute()
    markers = [parent / ".git" for parent in (root, *root.parents)]
    if root != root.resolve() or any(marker.is_file() or (marker / "HEAD").is_file() for marker in markers):
        raise Rejected("Acquisition state requires a private, non-symlink directory outside Git.")
    if create:
        private_directory(root)
    else:
        require_private(root, stat.S_IFDIR)
    return root


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    require_private(path, stat.S_IFDIR)


def immutable_write(path, content):
    """Publish once, without replacing an existing path or following a link."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".writing-") as stream:
        stream.write(content)
        stream.flush()
        os.fchmod(stream.fileno(), 0o400)
        os.fsync(stream.fileno())
        try:
            os.link(stream.name, path, follow_symlinks=False)
        except FileExistsError:
            if private_bytes(path, max(MAX_BYTES, len(content))) != content:
                raise Rejected("An immutable object has conflicting bytes.") from None
        sync_directory(path.parent)


def private_bytes(path, limit=MAX_BYTES):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        status = os.fstat(stream.fileno())
        if (not stat.S_ISREG(status.st_mode) or status.st_uid != os.getuid()
                or status.st_mode & 0o077 or status.st_size > limit):
            raise Rejected("Invalid private object metadata.")
        body = stream.read(limit + 1)
    if len(body) > limit:
        raise Rejected("Private object exceeds its byte limit.")
    return body
