# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

"""
Simple file locking utilities for vLLM compilation cache operations.

This module provides a lightweight WeakFileLock implementation based on 
Hugging Face Hub's approach, without the complexity of a lock manager.

FIXED VERSION: This version addresses the timeout calculation bug found in review.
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
        # Calculate time remaining before checking/acquiring lock
        elapsed_time = time.time() - start_time
        
        # Check if we've exceeded the timeout
        if timeout is not None and elapsed_time >= timeout:
            raise Timeout(str(lock_file))
        
        # Calculate how long we should wait in this acquire attempt
        if timeout is not None:
            remaining_time = timeout - elapsed_time
            # Make sure we don't pass a negative or zero timeout
            if remaining_time <= 0:
                raise Timeout(str(lock_file))
            acquire_timeout = min(log_interval, remaining_time)
        else:
            acquire_timeout = log_interval

        try:
            lock.acquire(timeout=acquire_timeout)
        except Timeout:
            # Log progress and continue waiting
            logger.info(
                f"Still waiting to acquire lock on {lock_file} (elapsed: {elapsed_time:.1f} seconds)"
            )
            # Continue to next iteration to check overall timeout
            continue
        except NotImplementedError as e:
            if "use SoftFileLock instead" in str(e):
                logger.warning(
                    "FileSystem does not appear to support flock. Falling back to SoftFileLock for %s", lock_file
                )
                lock = SoftFileLock(lock_file, timeout=log_interval)
                # Continue to retry with the new lock type
                continue
            else:
                # Re-raise if it's a different NotImplementedError
                raise
        else:
            # Lock acquired successfully
            break

    try:
        yield lock
    finally:
        try:
            lock.release()
        except OSError:
            # If release fails, try to clean up the lock file
            try:
                Path(lock_file).unlink(missing_ok=True)
            except OSError:
                # If cleanup also fails, give up silently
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

