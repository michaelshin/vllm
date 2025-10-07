# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

"""
Tests for compilation cache lock helper functions.
"""

import tempfile
import threading
import time
from pathlib import Path

import pytest

from vllm.compilation._cache_locks import (
    WeakFileLock,
    get_lock_path,
    locked_directory_creation,
)


class TestGetLockPath:
    """Tests for get_lock_path helper function."""
    
    def test_simple_filename(self):
        """Test lock path generation for simple filenames."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path = get_lock_path(base_dir, "test_file.py")
            
            assert lock_path.parent.name == ".locks"
            assert lock_path.name == "test_file.py.lock"
            assert lock_path.parent.exists()
    
    def test_filename_with_spaces(self):
        """Test lock path generation with spaces in name."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path = get_lock_path(base_dir, "file with spaces")
            
            assert lock_path.name == "file_with_spaces.lock"
            assert " " not in lock_path.name
    
    def test_filename_with_path_separators(self):
        """Test lock path generation with path separators."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            # Unix-style path
            lock_path = get_lock_path(base_dir, "path/to/file")
            assert "/" not in lock_path.name
            assert lock_path.name == "path_to_file.lock"
            
            # Windows-style path
            lock_path = get_lock_path(base_dir, "path\\to\\file")
            assert "\\" not in lock_path.name
            assert lock_path.name == "path_to_file.lock"
    
    def test_filename_with_problematic_chars(self):
        """Test lock path generation with problematic characters."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            test_cases = [
                ("file:with:colons", "file_with_colons.lock"),
                ("file*with*stars", "file_with_stars.lock"),
                ("file?with?questions", "file_with_questions.lock"),
                ('file"with"quotes', "file_with_quotes.lock"),
                ("file<with>angles", "file_with_angles.lock"),
                ("file|with|pipes", "file_with_pipes.lock"),
            ]
            
            for input_name, expected_name in test_cases:
                lock_path = get_lock_path(base_dir, input_name)
                assert lock_path.name == expected_name, \
                    f"Expected {expected_name}, got {lock_path.name}"
    
    def test_already_ends_with_lock(self):
        """Test that files already ending with .lock are handled correctly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path = get_lock_path(base_dir, "file.lock")
            assert lock_path.name == "file.lock"
            # Should not become file.lock.lock
    
    def test_long_filename_truncation(self):
        """Test that very long filenames are truncated."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            # Create a name longer than 250 chars
            long_name = "a" * 300
            lock_path = get_lock_path(base_dir, long_name)
            
            # Should be truncated to <= 255 chars (including .lock extension)
            assert len(lock_path.name) <= 255
            assert lock_path.name.endswith(".lock")
    
    def test_vllm_compile_cache_py(self):
        """Test actual use case from vLLM: vllm_compile_cache.py"""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path = get_lock_path(base_dir, "vllm_compile_cache.py")
            assert lock_path.name == "vllm_compile_cache.py.lock"
    
    def test_computation_graph_py(self):
        """Test actual use case from vLLM: computation_graph.py"""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path = get_lock_path(base_dir, "computation_graph.py")
            assert lock_path.name == "computation_graph.py.lock"
    
    def test_artifact_key(self):
        """Test actual use case from vLLM: artifact keys"""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            key = "artifact_shape_8_subgraph_0"
            lock_path = get_lock_path(base_dir, f"artifact_{key}")
            assert lock_path.name == f"artifact_{key}.lock"
    
    def test_dir_creation_prefix(self):
        """Test actual use case from vLLM: directory creation locks"""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path = get_lock_path(base_dir, "dir_creation_backbone")
            assert lock_path.name == "dir_creation_backbone.lock"
    
    def test_locks_directory_created(self):
        """Test that .locks directory is created automatically."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            locks_dir = base_dir / ".locks"
            
            # Initially should not exist
            assert not locks_dir.exists()
            
            # After calling get_lock_path, it should exist
            get_lock_path(base_dir, "test")
            assert locks_dir.exists()
            assert locks_dir.is_dir()
    
    def test_consistent_lock_paths(self):
        """Test that same input always produces same lock path."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            lock_path1 = get_lock_path(base_dir, "test_file.py")
            lock_path2 = get_lock_path(base_dir, "test_file.py")
            
            assert lock_path1 == lock_path2


class TestLockedDirectoryCreation:
    """Tests for locked_directory_creation helper function."""
    
    def test_simple_directory_creation(self):
        """Test basic directory creation with locking."""
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = Path(tmpdir) / "test_dir"
            
            assert not target_dir.exists()
            
            with locked_directory_creation(target_dir) as created_dir:
                assert target_dir.exists()
                assert created_dir == target_dir
            
            # Directory should still exist after context exit
            assert target_dir.exists()
    
    def test_nested_directory_creation(self):
        """Test creation of nested directories."""
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = Path(tmpdir) / "level1" / "level2" / "level3"
            
            assert not target_dir.exists()
            
            with locked_directory_creation(target_dir):
                assert target_dir.exists()
                assert target_dir.is_dir()
    
    def test_idempotent_creation(self):
        """Test that creating existing directory doesn't fail."""
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = Path(tmpdir) / "existing_dir"
            target_dir.mkdir()
            
            assert target_dir.exists()
            
            # Should not raise error
            with locked_directory_creation(target_dir):
                assert target_dir.exists()
    
    def test_concurrent_directory_creation(self):
        """Test concurrent directory creation with locking."""
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = Path(tmpdir) / "concurrent_dir"
            creation_events = []
            
            def create_directory(worker_id):
                with locked_directory_creation(target_dir):
                    # Record when we successfully acquired lock
                    was_new = not any("created" in e for e in creation_events)
                    if was_new:
                        creation_events.append(f"created_by_{worker_id}")
                    time.sleep(0.05)  # Simulate some work
                    creation_events.append(f"finished_{worker_id}")
            
            # Start multiple threads trying to create the same directory
            threads = []
            for i in range(5):
                thread = threading.Thread(target=create_directory, args=(i,))
                threads.append(thread)
                thread.start()
            
            for thread in threads:
                thread.join()
            
            # Directory should exist
            assert target_dir.exists()
            # Only one thread should have recorded creation
            created_events = [e for e in creation_events if "created" in e]
            assert len(created_events) == 1
    
    def test_lock_file_created(self):
        """Test that lock file is created during directory creation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = Path(tmpdir) / "test_dir"
            parent_locks_dir = Path(tmpdir) / ".locks"
            
            with locked_directory_creation(target_dir):
                # Lock directory should exist
                assert parent_locks_dir.exists()
    
    def test_actual_vllm_use_case_cache_dir(self):
        """Test actual use case: creating cache directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir) / "torch_compile_cache" / "abc123"
            
            with locked_directory_creation(cache_dir):
                assert cache_dir.exists()
    
    def test_actual_vllm_use_case_local_cache_dir(self):
        """Test actual use case: creating rank-specific cache directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir) / "cache"
            local_cache_dir = cache_dir / "rank_0_0" / "backbone"
            
            with locked_directory_creation(local_cache_dir):
                assert local_cache_dir.exists()
                assert local_cache_dir.parent.exists()
    
    def test_actual_vllm_use_case_inductor_cache(self):
        """Test actual use case: creating inductor cache directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_cache_dir = Path(tmpdir) / "base_cache"
            inductor_cache = base_cache_dir / "inductor_cache"
            
            with locked_directory_creation(inductor_cache):
                assert inductor_cache.exists()


class TestIntegration:
    """Integration tests combining multiple helper functions."""
    
    def test_realistic_compilation_cache_scenario(self):
        """Test a realistic scenario of concurrent compilation cache operations."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            # Simulate multiple workers compiling different subgraphs
            def compile_subgraph(subgraph_id):
                # Create cache directory for this worker
                cache_dir = base_dir / f"worker_{subgraph_id}"
                with locked_directory_creation(cache_dir):
                    pass
                
                # Write cache file
                cache_file = cache_dir / "vllm_compile_cache.py"
                lock_path = get_lock_path(cache_dir, "vllm_compile_cache.py")
                
                with WeakFileLock(lock_path):
                    cache_file.write_text(f"# Cache for subgraph {subgraph_id}\n")
                
                # Write computation graph
                graph_file = cache_dir / "computation_graph.py"
                lock_path = get_lock_path(cache_dir, "computation_graph.py")
                
                with WeakFileLock(lock_path):
                    graph_file.write_text(f"# Graph for subgraph {subgraph_id}\n")
            
            # Run multiple workers concurrently
            threads = []
            for i in range(3):
                thread = threading.Thread(target=compile_subgraph, args=(i,))
                threads.append(thread)
                thread.start()
            
            for thread in threads:
                thread.join()
            
            # Verify all cache files were created
            for i in range(3):
                cache_dir = base_dir / f"worker_{i}"
                assert cache_dir.exists()
                assert (cache_dir / "vllm_compile_cache.py").exists()
                assert (cache_dir / "computation_graph.py").exists()
    
    def test_lock_path_uniqueness_across_resources(self):
        """Test that different resources get different lock files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            
            resources = [
                "vllm_compile_cache.py",
                "computation_graph.py",
                "artifact_shape_8_subgraph_0",
                "artifact_shape_8_subgraph_1",
                "dir_creation_backbone",
            ]
            
            lock_paths = [get_lock_path(base_dir, r) for r in resources]
            
            # All lock paths should be unique
            assert len(lock_paths) == len(set(lock_paths))
            
            # All should be in the same .locks directory
            assert all(lp.parent == base_dir / ".locks" for lp in lock_paths)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

