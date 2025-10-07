# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project


import contextlib
import time
from collections.abc import Generator
from pathlib import Path
from typing import Optional, Union

from filelock import BaseFileLock, FileLock, SoftFileLock, Timeout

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
                    "FileSystem does not appear to support flock. Falling back to SoftFileLock for %s",
                    lock_file,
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


def get_lock_path(base_dir: Union[str, Path], resource_name: str) -> Path:
    """
    Generate a consistent lock file path for a given resource.

    Args:
        base_dir: Base directory where locks will be stored
        resource_name: Name or identifier of the resource being locked

    Returns:
        Path to the lock file
    """
    locks_dir = Path(base_dir) / ".locks"
    locks_dir.mkdir(parents=True, exist_ok=True)

    # Sanitize the resource name to create a safe filename
    # Replace path separators and other problematic characters
    safe_name = (
        str(resource_name)
        .replace("/", "_")
        .replace("\\", "_")
        .replace(" ", "_")
        .replace(":", "_")
        .replace("*", "_")
        .replace("?", "_")
        .replace('"', "_")
        .replace("<", "_")
        .replace(">", "_")
        .replace("|", "_")
    )

    # Limit length to avoid filesystem issues (most filesystems support 255 chars)
    # Reserve space for ".lock" extension if needed
    max_name_length = 250
    if len(safe_name) > max_name_length:
        safe_name = safe_name[:max_name_length]

    # Ensure it ends with .lock
    if not safe_name.endswith(".lock"):
        lock_name = f"{safe_name}.lock"
    else:
        lock_name = safe_name

    return locks_dir / lock_name


@contextlib.contextmanager
def locked_directory_creation(
    dir_path: Union[str, Path],
) -> Generator[Path, None, None]:
    """
    Create a directory with file locking to prevent race conditions.

    Args:
        dir_path: Path to the directory to create

    Yields:
        Path object of the created directory
    """
    dir_path = Path(dir_path).resolve()
    parent_dir = dir_path.parent

    # Get lock path using parent directory
    lock_path = get_lock_path(parent_dir, f"dir_creation_{dir_path.name}")

    with WeakFileLock(lock_path):
        dir_path.mkdir(parents=True, exist_ok=True)
        yield dir_path
