"""Shared atomic replace-in-place writes for vault-os Python scripts.

``open(..., "w")`` and ``Path.write_text`` truncate the destination before the
new bytes are finished. A crash in that window leaves a blank or half-written
note, index, or cache. ``atomic_write`` writes the full payload to a temp file
in the destination directory, then ``os.replace`` swaps it into place. The
previous file stays intact until that swap. If the write or the swap fails,
the temp file is removed.

Append-only logs (``open(..., "a")``, such as ``.vault-meta/hook.log``) are
not replace-in-place writes and do not use this helper.
"""
from __future__ import annotations

import os
from pathlib import Path


def atomic_write(
    path: str | os.PathLike[str],
    text: str,
    *,
    encoding: str = "utf-8",
    mode: int | None = None,
) -> None:
    """Replace ``path`` with ``text``.

    The temp file is created in the destination's directory so ``os.replace``
    stays on one filesystem. ``mode`` is the permission passed to ``os.open``
    before the process umask (the same rule as builtin ``open``). The default,
    ``0o666``, follows the umask. Pass ``0o600`` for an owner-only file such
    as ``.vault-meta/mode.json``. The parent directory must already exist.
    """
    if not isinstance(text, str):
        raise TypeError(f"atomic_write() expected str, got {type(text).__name__}")
    dest = Path(path)
    directory = dest.parent
    if directory.as_posix() == "":
        directory = Path(".")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    open_mode = 0o666 if mode is None else mode
    stem = (dest.stem or "atomic")[:80]
    tmp_path: Path | None = None
    fd: int | None = None
    try:
        for _ in range(128):
            candidate = directory / f"{stem}.{os.urandom(6).hex()}.tmp"
            try:
                fd = os.open(os.fspath(candidate), flags, open_mode)
            except FileExistsError:
                continue
            tmp_path = candidate
            break
        else:
            raise OSError(f"atomic_write: could not create a temp file in {directory}")
        with os.fdopen(fd, "w", encoding=encoding) as fh:
            fd = None
            fh.write(text)
        os.replace(os.fspath(tmp_path), os.fspath(dest))
        tmp_path = None
    except BaseException:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise
