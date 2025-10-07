#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

"""
Demonstration of vLLM compilation cache locking mechanisms.

This script shows how the locking system prevents race conditions during
concurrent compilation cache operations, based on Hugging Face Hub's 
WeakFileLock implementation.
"""

import os
import tempfile
import threading
import time
from pathlib import Path

# Mock the vLLM imports for demonstration
class MockLogger:
    def info(self, msg, *args):
        print(f"[INFO] {msg % args if args else msg}")
    
    def warning(self, msg, *args):
        print(f"[WARNING] {msg % args if args else msg}")
    
    def debug(self, msg, *args):
        print(f"[DEBUG] {msg % args if args else msg}")

# For this demo, we'll import our lock implementation
try:
    from vllm.compilation._cache_locks import WeakFileLock
except ImportError:
    # Fallback implementation for demo
    import contextlib
    from filelock import FileLock
    
    @contextlib.contextmanager
    def WeakFileLock(lock_file):
        lock = FileLock(lock_file)
        try:
            lock.acquire()
            yield lock
        finally:
            lock.release()


def simulate_compilation_cache_operations():
    """
    Simulate concurrent compilation cache operations that would
    cause race conditions without proper locking.
    """
    print("=== vLLM Compilation Cache Locking Demo ===\n")
    
    with tempfile.TemporaryDirectory() as tmpdir:
        print(f"Using temporary cache directory: {tmpdir}\n")
        
        # Set up direct locking
        locks_dir = Path(tmpdir) / ".locks"
        locks_dir.mkdir(exist_ok=True)
        cache_file = Path(tmpdir) / "vllm_compile_cache.py"
        lock_path = locks_dir / "vllm_compile_cache.py.lock"
        
        # Results tracking
        operations_log = []
        
        def simulate_cache_writer(worker_id, data):
            """Simulate a process writing to the compilation cache."""
            with WeakFileLock(lock_path):
                operations_log.append(f"Worker {worker_id}: Starting cache write")
                print(f"Worker {worker_id}: Acquired lock, writing cache data...")
                
                # Simulate reading existing cache
                existing_data = {}
                if cache_file.exists():
                    try:
                        with open(cache_file, 'r') as f:
                            content = f.read()
                            if content.strip():
                                existing_data = eval(content)  # Note: unsafe, just for demo
                    except:
                        pass
                
                # Simulate processing time
                time.sleep(0.2)
                
                # Update cache with new data
                existing_data.update(data)
                
                # Write back to cache
                with open(cache_file, 'w') as f:
                    f.write(repr(existing_data))
                
                operations_log.append(f"Worker {worker_id}: Completed cache write")
                print(f"Worker {worker_id}: Cache write completed, releasing lock")
        
        def simulate_cache_reader(worker_id):
            """Simulate a process reading from the compilation cache."""
            with WeakFileLock(lock_path):
                operations_log.append(f"Reader {worker_id}: Starting cache read")
                print(f"Reader {worker_id}: Acquired lock, reading cache...")
                
                if cache_file.exists():
                    with open(cache_file, 'r') as f:
                        content = f.read()
                        print(f"Reader {worker_id}: Read cache content: {len(content)} characters")
                else:
                    print(f"Reader {worker_id}: Cache file doesn't exist yet")
                
                # Simulate processing time
                time.sleep(0.1)
                
                operations_log.append(f"Reader {worker_id}: Completed cache read")
                print(f"Reader {worker_id}: Cache read completed, releasing lock")
        
        # Start multiple workers concurrently
        threads = []
        
        # Start cache writers
        for i in range(3):
            data = {f"graph_{i}": f"compiled_data_{i}", f"runtime_shape_{i}": i * 10}
            thread = threading.Thread(
                target=simulate_cache_writer,
                args=(f"Writer_{i}", data)
            )
            threads.append(thread)
        
        # Start cache readers
        for i in range(2):
            thread = threading.Thread(
                target=simulate_cache_reader,
                args=(f"Reader_{i}")
            )
            threads.append(thread)
        
        # Start all threads
        print("Starting concurrent cache operations...\n")
        for thread in threads:
            thread.start()
            time.sleep(0.05)  # Stagger starts slightly
        
        # Wait for all to complete
        for thread in threads:
            thread.join()
        
        print("\n=== Final Results ===")
        print("Operations completed in order:")
        for i, operation in enumerate(operations_log, 1):
            print(f"{i:2d}. {operation}")
        
        # Show final cache state
        if cache_file.exists():
            with open(cache_file, 'r') as f:
                final_content = f.read()
            print(f"\nFinal cache content:\n{final_content}")
        
        print(f"\nCache lock directory: {locks_dir}")
        lock_files = list(locks_dir.glob("*.lock"))
        print(f"Lock files created: {len(lock_files)}")


def demonstrate_different_lock_types():
    """Demonstrate different types of locks available."""
    print("\n=== Different Lock Types Demo ===\n")
    
    with tempfile.TemporaryDirectory() as tmpdir:
        locks_dir = Path(tmpdir) / ".locks"
        locks_dir.mkdir(exist_ok=True)
        
        # 1. Cache file lock
        print("1. Cache file lock:")
        cache_file = Path(tmpdir) / "example_cache.py"
        lock_path = locks_dir / "example_cache.py.lock"
        with WeakFileLock(lock_path):
            print("   - Acquired cache file lock")
            print("   - Safe to read/write cache file")
        print("   - Released cache file lock\n")
        
        # 2. Directory creation lock
        print("2. Directory creation lock:")
        new_dir = Path(tmpdir) / "new_cache_subdir"
        import hashlib
        dir_hash = hashlib.md5(str(new_dir).encode()).hexdigest()[:10]
        dir_lock_path = locks_dir / f"dir_creation_{dir_hash}.lock"
        with WeakFileLock(dir_lock_path):
            print("   - Acquired directory creation lock")
            new_dir.mkdir(exist_ok=True)
            print("   - Directory created safely")
        print("   - Released directory creation lock\n")
        
        # 3. Artifact storage lock
        print("3. Artifact storage lock:")
        artifact_key = "graph_hash_abc123_shape_10"
        safe_key = "".join(c for c in artifact_key if c.isalnum() or c in "._-")[:100]
        artifact_lock_path = locks_dir / f"artifact_{safe_key}.lock"
        with WeakFileLock(artifact_lock_path):
            print("   - Acquired artifact storage lock")
            print("   - Safe to save/load compiled artifacts")
        print("   - Released artifact storage lock\n")
        
        # 4. Compilation metadata lock
        print("4. Compilation metadata lock:")
        graph_hash = "def456"
        metadata_lock_path = locks_dir / f"metadata_{graph_hash}.lock"
        with WeakFileLock(metadata_lock_path):
            print("   - Acquired compilation metadata lock")
            print("   - Safe to update compilation metadata")
        print("   - Released compilation metadata lock\n")


if __name__ == "__main__":
    print("vLLM Compilation Cache Locking Demonstration")
    print("=" * 50)
    print("This demo shows how vLLM prevents race conditions in")
    print("compilation cache operations using file locks based on")
    print("Hugging Face Hub's WeakFileLock implementation.\n")
    
    try:
        simulate_compilation_cache_operations()
        demonstrate_different_lock_types()
        
        print("\n=== Demo completed successfully! ===")
        print("The locking mechanism ensures that:")
        print("• Cache files are not corrupted by concurrent writes")
        print("• Directory creation is atomic and race-condition free")
        print("• Compiled artifacts are safely stored and retrieved")
        print("• Multiple processes can safely share the same cache")
        
    except Exception as e:
        print(f"Demo failed with error: {e}")
        import traceback
        traceback.print_exc()
