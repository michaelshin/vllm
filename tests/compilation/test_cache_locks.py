# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

"""
Tests for compilation cache locking mechanisms.
"""

import os
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

from vllm.compilation._cache_locks import WeakFileLock


def test_weak_file_lock_basic():
    """Test basic WeakFileLock functionality."""
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "test.lock"
        
        # Test successful lock acquisition and release
        with WeakFileLock(lock_file):
            assert lock_file.exists()
        
        # Lock should be released after context exit


def test_weak_file_lock_concurrent():
    """Test WeakFileLock with concurrent access."""
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "concurrent.lock"
        results = []
        
        def worker(worker_id, delay):
            time.sleep(delay)
            with WeakFileLock(lock_file):
                results.append(f"start_{worker_id}")
                time.sleep(0.1)  # Simulate work
                results.append(f"end_{worker_id}")
        
        # Start two threads that will contend for the lock
        thread1 = threading.Thread(target=worker, args=(1, 0))
        thread2 = threading.Thread(target=worker, args=(2, 0.05))
        
        thread1.start()
        thread2.start()
        
        thread1.join()
        thread2.join()
        
        # Verify that operations were serialized
        assert len(results) == 4
        assert results[0].startswith("start_")
        assert results[1].startswith("end_")
        assert results[2].startswith("start_")
        assert results[3].startswith("end_")
        # Same worker should have start and end consecutively
        worker1_start_idx = results.index("start_1")
        worker1_end_idx = results.index("end_1")
        assert worker1_end_idx == worker1_start_idx + 1


def test_direct_file_locking():
    """Test direct file locking without a manager."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Test that we can create and use locks directly
        locks_dir = Path(tmpdir) / ".locks"
        locks_dir.mkdir(exist_ok=True)
        
        # Test cache file locking
        cache_file = Path(tmpdir) / "test_cache.py"
        lock_path = locks_dir / "test_cache.py.lock"
        
        with WeakFileLock(lock_path):
            # Should be able to perform operations here
            cache_file.write_text("test data")
        
        assert cache_file.exists()
        assert cache_file.read_text() == "test data"


def test_concurrent_cache_file_operations():
    """Test concurrent cache file read/write operations."""
    with tempfile.TemporaryDirectory() as tmpdir:
        locks_dir = Path(tmpdir) / ".locks"
        locks_dir.mkdir(exist_ok=True)
        cache_file = Path(tmpdir) / "concurrent_cache.py"
        lock_path = locks_dir / "concurrent_cache.py.lock"
        results = []
        
        def writer(content, delay=0):
            time.sleep(delay)
            with WeakFileLock(lock_path):
                results.append(f"write_start_{content}")
                with open(cache_file, "w") as f:
                    f.write(content)
                time.sleep(0.1)  # Simulate slow write
                results.append(f"write_end_{content}")
        
        def reader(reader_id, delay=0):
            time.sleep(delay)
            with WeakFileLock(lock_path):
                results.append(f"read_start_{reader_id}")
                if cache_file.exists():
                    with open(cache_file, "r") as f:
                        content = f.read()
                        results.append(f"read_content_{reader_id}_{content}")
                time.sleep(0.05)  # Simulate read time
                results.append(f"read_end_{reader_id}")
        
        # Start writer and reader threads
        writer_thread = threading.Thread(target=writer, args=("test_data", 0))
        reader_thread = threading.Thread(target=reader, args=(1, 0.05))
        
        writer_thread.start()
        reader_thread.start()
        
        writer_thread.join()
        reader_thread.join()
        
        # Verify operations were serialized
        assert len(results) >= 4
        # Writer should complete before reader starts
        write_start_idx = next(i for i, r in enumerate(results) if r.startswith("write_start"))
        write_end_idx = next(i for i, r in enumerate(results) if r.startswith("write_end"))
        read_start_idx = next(i for i, r in enumerate(results) if r.startswith("read_start"))
        
        # Either writer completes before reader starts, or vice versa
        assert (write_end_idx < read_start_idx) or \
               any(r.startswith("read_end") for r in results[:write_start_idx])


def test_concurrent_directory_creation():
    """Test concurrent directory creation with locking."""
    with tempfile.TemporaryDirectory() as tmpdir:
        locks_dir = Path(tmpdir) / ".locks"
        locks_dir.mkdir(exist_ok=True)
        target_dir = Path(tmpdir) / "concurrent_dir"
        creation_count = 0
        
        import hashlib
        dir_hash = hashlib.md5(str(target_dir).encode()).hexdigest()[:10]
        lock_path = locks_dir / f"dir_creation_{dir_hash}.lock"
        
        def create_directory(worker_id):
            nonlocal creation_count
            with WeakFileLock(lock_path):
                if not target_dir.exists():
                    creation_count += 1
                    target_dir.mkdir(parents=True, exist_ok=True)
                    time.sleep(0.1)  # Simulate slow creation
        
        # Start multiple threads trying to create the same directory
        threads = []
        for i in range(5):
            thread = threading.Thread(target=create_directory, args=(i,))
            threads.append(thread)
            thread.start()
        
        for thread in threads:
            thread.join()
        
        # Directory should exist and be created only once
        assert target_dir.exists()
        assert creation_count == 1


@mock.patch("vllm.compilation._cache_locks.FileLock")
def test_weak_file_lock_fallback_to_soft_lock(mock_file_lock):
    """Test WeakFileLock fallback to SoftFileLock when filesystem doesn't support flock."""
    # Mock FileLock to raise NotImplementedError
    mock_lock_instance = mock.Mock()
    mock_lock_instance.acquire.side_effect = NotImplementedError("use SoftFileLock instead")
    mock_file_lock.return_value = mock_lock_instance
    
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "fallback.lock"
        
        # Should fallback to SoftFileLock without raising exception
        with WeakFileLock(lock_file):
            pass


if __name__ == "__main__":
    pytest.main([__file__])
