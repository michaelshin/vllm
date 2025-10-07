# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

"""
Multi-process tests for compilation cache locking mechanisms.
These tests simulate real vLLM scenarios with multiple processes.
"""

import multiprocessing
import os
import time
from pathlib import Path

import pytest

from vllm.compilation._cache_locks import (
    WeakFileLock,
    get_lock_path,
    locked_directory_creation,
)


def write_cache_file_worker(cache_dir: str, worker_id: int, num_iterations: int,
                             results_queue: multiprocessing.Queue):
    """Worker process that writes to a shared cache file."""
    cache_dir = Path(cache_dir)
    cache_file = cache_dir / "vllm_compile_cache.py"
    lock_path = get_lock_path(cache_dir, "vllm_compile_cache.py")
    
    try:
        for i in range(num_iterations):
            with WeakFileLock(lock_path, timeout=30):
                # Read current content
                if cache_file.exists():
                    content = cache_file.read_text()
                    lines = content.strip().split('\n') if content.strip() else []
                else:
                    lines = []
                
                # Add our entry
                lines.append(f"worker_{worker_id}_iteration_{i}")
                
                # Write back
                cache_file.write_text('\n'.join(lines) + '\n')
                
                # Small delay to simulate work
                time.sleep(0.01)
        
        results_queue.put((worker_id, "success", num_iterations))
    except Exception as e:
        results_queue.put((worker_id, "error", str(e)))


def create_directory_worker(base_dir: str, worker_id: int,
                            results_queue: multiprocessing.Queue):
    """Worker process that creates directories."""
    base_dir = Path(base_dir)
    target_dir = base_dir / f"rank_{worker_id}_0" / "backbone"
    
    try:
        with locked_directory_creation(target_dir):
            # Verify it was created
            assert target_dir.exists()
            time.sleep(0.05)  # Simulate work
        
        results_queue.put((worker_id, "success", str(target_dir)))
    except Exception as e:
        results_queue.put((worker_id, "error", str(e)))


def compile_artifact_worker(cache_dir: str, worker_id: int, num_subgraphs: int,
                            results_queue: multiprocessing.Queue):
    """Worker simulating compilation artifact creation."""
    cache_dir = Path(cache_dir)
    
    try:
        artifacts_created = []
        
        for subgraph_id in range(num_subgraphs):
            key = f"artifact_shape_8_subgraph_{subgraph_id}_worker_{worker_id}"
            artifact_dir = cache_dir / key
            
            # Create artifact directory
            with locked_directory_creation(artifact_dir):
                pass
            
            # Write artifact metadata
            metadata_file = artifact_dir / "metadata.txt"
            lock_path = get_lock_path(artifact_dir, "metadata.txt")
            
            with WeakFileLock(lock_path, timeout=30):
                metadata_file.write_text(
                    f"Worker: {worker_id}\n"
                    f"Subgraph: {subgraph_id}\n"
                    f"Timestamp: {time.time()}\n"
                )
            
            artifacts_created.append(key)
            time.sleep(0.02)  # Simulate compilation time
        
        results_queue.put((worker_id, "success", artifacts_created))
    except Exception as e:
        results_queue.put((worker_id, "error", str(e)))


class TestMultiprocessCacheLocks:
    """Multi-process cache lock tests."""
    
    def test_multiprocess_cache_file_writes(self, tmp_path):
        """Test multiple processes writing to the same cache file."""
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        
        num_workers = 4
        iterations_per_worker = 10
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=write_cache_file_worker,
                args=(str(cache_dir), worker_id, iterations_per_worker, results_queue)
            )
            p.start()
            processes.append(p)
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=60)
            assert not p.is_alive(), "Worker process hung"
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Verify all workers succeeded
        assert len(results) == num_workers
        for worker_id, status, data in results:
            assert status == "success", f"Worker {worker_id} failed: {data}"
            assert data == iterations_per_worker
        
        # Verify cache file has all entries
        cache_file = cache_dir / "vllm_compile_cache.py"
        assert cache_file.exists()
        content = cache_file.read_text()
        lines = [line for line in content.strip().split('\n') if line]
        
        # Should have exactly num_workers * iterations_per_worker entries
        expected_entries = num_workers * iterations_per_worker
        assert len(lines) == expected_entries, \
            f"Expected {expected_entries} entries, got {len(lines)}"
        
        # Verify no duplicate entries (would indicate race condition)
        assert len(lines) == len(set(lines)), "Found duplicate entries (race condition!)"
    
    def test_multiprocess_directory_creation(self, tmp_path):
        """Test multiple processes creating directories concurrently."""
        base_dir = tmp_path / "cache"
        base_dir.mkdir()
        
        num_workers = 8
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=create_directory_worker,
                args=(str(base_dir), worker_id, results_queue)
            )
            p.start()
            processes.append(p)
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=30)
            assert not p.is_alive(), "Worker process hung"
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Verify all workers succeeded
        assert len(results) == num_workers
        for worker_id, status, data in results:
            assert status == "success", f"Worker {worker_id} failed: {data}"
        
        # Verify all directories exist
        for worker_id in range(num_workers):
            expected_dir = base_dir / f"rank_{worker_id}_0" / "backbone"
            assert expected_dir.exists(), f"Directory for worker {worker_id} not created"
    
    def test_multiprocess_same_directory_creation(self, tmp_path):
        """Test multiple processes trying to create the SAME directory."""
        base_dir = tmp_path / "cache"
        base_dir.mkdir()
        
        # All workers try to create the same directory
        def create_same_dir_worker(base_dir: str, worker_id: int,
                                   results_queue: multiprocessing.Queue):
            base_dir = Path(base_dir)
            target_dir = base_dir / "shared_directory"
            
            try:
                with locked_directory_creation(target_dir):
                    # Check if we created it or it already existed
                    existed_before = target_dir.exists()
                    time.sleep(0.05)
                
                results_queue.put((worker_id, "success", existed_before))
            except Exception as e:
                results_queue.put((worker_id, "error", str(e)))
        
        num_workers = 5
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=create_same_dir_worker,
                args=(str(base_dir), worker_id, results_queue)
            )
            p.start()
            processes.append(p)
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=30)
            assert not p.is_alive(), "Worker process hung"
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Verify all workers succeeded
        assert len(results) == num_workers
        for worker_id, status, data in results:
            assert status == "success", f"Worker {worker_id} failed: {data}"
        
        # Verify directory exists
        target_dir = base_dir / "shared_directory"
        assert target_dir.exists()
    
    def test_multiprocess_compilation_simulation(self, tmp_path):
        """Test realistic multi-process compilation scenario."""
        cache_dir = tmp_path / "torch_compile_cache" / "abc123"
        cache_dir.mkdir(parents=True)
        
        num_workers = 4
        subgraphs_per_worker = 3
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=compile_artifact_worker,
                args=(str(cache_dir), worker_id, subgraphs_per_worker, results_queue)
            )
            p.start()
            processes.append(p)
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=60)
            assert not p.is_alive(), "Worker process hung"
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Verify all workers succeeded
        assert len(results) == num_workers
        all_artifacts = []
        for worker_id, status, data in results:
            assert status == "success", f"Worker {worker_id} failed: {data}"
            assert len(data) == subgraphs_per_worker
            all_artifacts.extend(data)
        
        # Verify all artifacts were created
        for artifact_name in all_artifacts:
            artifact_dir = cache_dir / artifact_name
            assert artifact_dir.exists(), f"Artifact {artifact_name} not created"
            
            metadata_file = artifact_dir / "metadata.txt"
            assert metadata_file.exists(), f"Metadata for {artifact_name} not created"
            
            # Verify metadata content
            content = metadata_file.read_text()
            assert "Worker:" in content
            assert "Subgraph:" in content
            assert "Timestamp:" in content
    
    def test_multiprocess_mixed_operations(self, tmp_path):
        """Test mixed read/write operations across processes."""
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        
        def mixed_operations_worker(cache_dir: str, worker_id: int,
                                    results_queue: multiprocessing.Queue):
            cache_dir = Path(cache_dir)
            operations_completed = []
            
            try:
                for i in range(5):
                    # Operation 1: Create a worker-specific directory
                    worker_dir = cache_dir / f"worker_{worker_id}_dir_{i}"
                    with locked_directory_creation(worker_dir):
                        operations_completed.append(f"create_dir_{i}")
                    
                    # Operation 2: Write to worker-specific cache file
                    cache_file = worker_dir / "cache.py"
                    lock_path = get_lock_path(worker_dir, "cache.py")
                    with WeakFileLock(lock_path, timeout=30):
                        cache_file.write_text(f"# Worker {worker_id} iteration {i}\n")
                        operations_completed.append(f"write_cache_{i}")
                    
                    # Operation 3: Write to shared log file
                    shared_log = cache_dir / "shared_log.txt"
                    lock_path = get_lock_path(cache_dir, "shared_log.txt")
                    with WeakFileLock(lock_path, timeout=30):
                        mode = 'a' if shared_log.exists() else 'w'
                        with open(shared_log, mode) as f:
                            f.write(f"Worker {worker_id} iteration {i}\n")
                        operations_completed.append(f"write_log_{i}")
                    
                    time.sleep(0.01)
                
                results_queue.put((worker_id, "success", operations_completed))
            except Exception as e:
                results_queue.put((worker_id, "error", str(e)))
        
        num_workers = 4
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=mixed_operations_worker,
                args=(str(cache_dir), worker_id, results_queue)
            )
            p.start()
            processes.append(p)
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=60)
            assert not p.is_alive(), "Worker process hung"
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Verify all workers succeeded
        assert len(results) == num_workers
        for worker_id, status, data in results:
            assert status == "success", f"Worker {worker_id} failed: {data}"
            assert len(data) == 15, f"Worker {worker_id} didn't complete all operations"
        
        # Verify shared log has all entries
        shared_log = cache_dir / "shared_log.txt"
        assert shared_log.exists()
        log_lines = shared_log.read_text().strip().split('\n')
        assert len(log_lines) == num_workers * 5, \
            f"Expected {num_workers * 5} log entries, got {len(log_lines)}"


class TestMultiprocessStress:
    """Stress tests with many processes."""
    
    @pytest.mark.slow_test
    def test_many_processes_same_lock(self, tmp_path):
        """Stress test with many processes competing for same lock."""
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        counter_file = cache_dir / "counter.txt"
        counter_file.write_text("0")
        
        def increment_counter_worker(cache_dir: str, worker_id: int,
                                     results_queue: multiprocessing.Queue):
            cache_dir = Path(cache_dir)
            counter_file = cache_dir / "counter.txt"
            lock_path = get_lock_path(cache_dir, "counter.txt")
            
            try:
                with WeakFileLock(lock_path, timeout=60):
                    # Read counter
                    value = int(counter_file.read_text().strip())
                    # Increment
                    value += 1
                    # Write back
                    counter_file.write_text(str(value))
                    # Small delay to increase contention
                    time.sleep(0.001)
                
                results_queue.put((worker_id, "success", None))
            except Exception as e:
                results_queue.put((worker_id, "error", str(e)))
        
        num_workers = 20
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=increment_counter_worker,
                args=(str(cache_dir), worker_id, results_queue)
            )
            p.start()
            processes.append(p)
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=120)
            assert not p.is_alive(), "Worker process hung"
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Verify all workers succeeded
        assert len(results) == num_workers
        for worker_id, status, data in results:
            assert status == "success", f"Worker {worker_id} failed: {data}"
        
        # Verify counter value
        final_value = int(counter_file.read_text().strip())
        assert final_value == num_workers, \
            f"Counter should be {num_workers}, got {final_value} (race condition!)"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])

