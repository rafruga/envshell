"""Common atomic writes for local settings; no GTK or service dependencies."""
import os
import tempfile


def atomic_write(path, data, *, mode=0o600, prefix=".envshell-", before_replace=None):
    """Flush a private temporary file, optionally recheck state, then rename it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=prefix, dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
        if before_replace is not None:
            before_replace()
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
