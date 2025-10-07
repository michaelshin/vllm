# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

"""
Simple file locking utilities for vLLM compilation cache operations.

This module provides a lightweight WeakFileLock implementation based on 
Hugging Face Hub's approach, without the complexity of a lock manager.
"""

import contextlib
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Generator, Optional, Union

try:
    from filelock import BaseFileLock, FileLock, SoftFileLock, Timeout
except ImportError:
    # Fallback implementation if filelock is not available
    BaseFileLock = object
    FileLock = object
    SoftFileLock = object
    Timeout = Exception

from vllm.logger import init_logger

logger = init_logger(__name__)

# Log interval for lock acquisition attempts
FILELOCK_LOG_EVERY_SECONDS = 10


@contextlib.contextmanager
def WeakFileLock(
    lock_file: Union[str, Path], *, timeout: Optional[float] = None
) -> Generator[BaseFileLock, None, None]:
    """A filelock with some custom logic for vLLM compilation cache.

    This filelock is weaker than the default filelock in that:
    1. It won't raise an exception if release fails.
    2. It will default to a SoftFileLock if the filesystem does not support flock.

    An INFO log message is emitted every 10 seconds if the lock is not acquired immediately.
    If a timeout is provided, a `filelock.Timeout` exception is raised if the lock is not acquired within the timeout.
    
    Args:
        lock_file: Path to the lock file
        timeout: Maximum time to wait for the lock (in seconds). None means wait indefinitely.
    """
    log_interval = FILELOCK_LOG_EVERY_SECONDS
    lock = FileLock(lock_file, timeout=log_interval)
    start_time = time.time()

    while True:
        elapsed_time = time.time() - start_time
        if timeout is not None and elapsed_time >= timeout:
            raise Timeout(str(lock_file))

        try:
            lock.acquire(timeout=min(log_interval, timeout - elapsed_time) if timeout else log_interval)
        except Timeout:
            logger.info(
                f"Still waiting to acquire lock on {lock_file} (elapsed: {time.time() - start_time:.1f} seconds)"
            )
        except NotImplementedError as e:
            if "use SoftFileLock instead" in str(e):
                logger.warning(
                    "FileSystem does not appear to support flock. Falling back to SoftFileLock for %s", lock_file
                )
                lock = SoftFileLock(lock_file, timeout=log_interval)
                continue
        else:
            break

    try:
        yield lock
    finally:
        try:
            lock.release()
        except OSError:
            try:
                Path(lock_file).unlink(missing_ok=True)
            except OSError:
                pass


@contextlib.contextmanager
def SoftTemporaryDirectory(
    suffix: Optional[str] = None,
    prefix: Optional[str] = None,
    dir: Optional[Union[Path, str]] = None,
    **kwargs,
) -> Generator[Path, None, None]:
    """
    Context manager to create a temporary directory and safely delete it.

    If tmp directory cannot be deleted normally, we set the WRITE permission and retry.
    If cleanup still fails, we give up but don't raise an exception.
    """
    tmpdir = tempfile.TemporaryDirectory(prefix=prefix, suffix=suffix, dir=dir, **kwargs)
    yield Path(tmpdir.name).resolve()

    try:
        # First once with normal cleanup
        import shutil
        shutil.rmtree(tmpdir.name)
    except Exception:
        # If failed, try to set write permission and retry
        try:
            import shutil
            shutil.rmtree(tmpdir.name, onerror=_set_write_permission_and_retry)
        except Exception:
            pass

    # And finally, cleanup the tmpdir.
    # If it fails again, give up but do not throw error
    try:
        tmpdir.cleanup()
    except Exception:
        pass


def _set_write_permission_and_retry(func, path, excinfo):
    """Helper function to set write permission and retry file operation."""
    os.chmod(path, stat.S_IWRITE)
    func(path)
