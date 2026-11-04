"""Bounded acquisition of the compatible JSON ledger byte lock; no effect retries."""

import errno
import os
import time
from contextlib import contextmanager

from universal_tools.management import private_directory
from universal_tools.resources import ResourceLedger as FrameworkResourceLedger

from .coordination import ResourceBusy


class ResourceLedger(FrameworkResourceLedger):
    @contextmanager
    def _locked(self):
        deadline = time.monotonic() + 2
        if not self._mutex.acquire(timeout=2):
            raise ResourceBusy("Resource ledger is busy; acquisition budget expired before any effect")
        stream = None
        try:
            private_directory(self.directory.parent)
            private_directory(self.directory)
            path = self.directory / "ledger.lock"
            if path.exists() and (
                path.is_symlink()
                or getattr(path.stat(), "st_file_attributes", 0) & 0x400
                or path.stat().st_nlink != 1
            ):
                raise ValueError("Resource lock must be an ordinary private file")
            stream = path.open("a+b")
            while True:
                stream.seek(0)
                try:
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as error:
                    if error.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK, errno.EBUSY}:
                        raise
                    if time.monotonic() >= deadline:
                        raise ResourceBusy(
                            "Resource ledger is busy; acquisition budget expired before any effect"
                        ) from None
                    time.sleep(0.01)
            # Interoperate with the pinned framework's InstanceLock on byte zero.
            # Initialize only AFTER locking, never as a contender's buffered write.
            if path.stat().st_size == 0:
                stream.write(b"0")
                stream.flush()
            yield  # The protected body runs once. Its failures are never retried.
        finally:
            try:
                if stream is not None:
                    stream.close()
            finally:
                # A stream-close error must not strand the process-local mutex.
                # Keep the error and let the OS byte lock gate any later effect.
                self._mutex.release()
