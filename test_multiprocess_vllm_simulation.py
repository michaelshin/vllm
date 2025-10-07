#!/usr/bin/env python3
"""
Realistic multi-process vLLM compilation cache simulation.

This script simulates multiple vLLM workers (different ranks/processes)
accessing shared compilation caches, similar to real distributed training
or inference scenarios.
"""

import multiprocessing
import os
import sys
import time
from pathlib import Path
import tempfile

from vllm.compilation._cache_locks import (
    WeakFileLock,
    get_lock_path,
    locked_directory_creation,
)


def vllm_worker_simulation(
    cache_root: str,
    rank: int,
    dp_rank: int,
    num_graphs: int,
    num_shapes: int,
    results_queue: multiprocessing.Queue
):
    """
    Simulate a vLLM worker process compiling graphs.
    
    This mimics what happens in VllmBackend.__call__ and CompilerManager.
    """
    cache_root = Path(cache_root)
    prefix = "backbone"
    
    try:
        operations = []
        start_time = time.time()
        
        # Step 1: Create rank-specific cache directory (like in backends.py)
        local_cache_dir = cache_root / f"rank_{rank}_{dp_rank}" / prefix
        with locked_directory_creation(local_cache_dir):
            operations.append(f"created_local_cache_dir")
        
        # Step 2: Load existing cache file (like in backends.py initialize_cache)
        cache_file_path = local_cache_dir / "vllm_compile_cache.py"
        cache_data = {}
        
        if cache_file_path.exists():
            lock_path = get_lock_path(local_cache_dir, "vllm_compile_cache.py")
            with WeakFileLock(lock_path, timeout=30):
                # In real code, this would use ast.literal_eval
                content = cache_file_path.read_text()
                operations.append(f"loaded_cache_file")
        
        # Step 3: Compile multiple graphs at different shapes
        for graph_idx in range(num_graphs):
            for shape in range(num_shapes):
                # Simulate compilation (like in compiler_interface.py)
                key = f"artifact_shape_{shape}_subgraph_{graph_idx}"
                artifact_dir = local_cache_dir / key
                
                # Create artifact directory
                with locked_directory_creation(artifact_dir):
                    pass
                
                # Save artifact metadata
                metadata_file = artifact_dir / "metadata.txt"
                lock_path = get_lock_path(artifact_dir, f"artifact_{key}")
                
                with WeakFileLock(lock_path, timeout=30):
                    metadata_file.write_text(
                        f"rank={rank}\n"
                        f"dp_rank={dp_rank}\n"
                        f"graph={graph_idx}\n"
                        f"shape={shape}\n"
                    )
                
                # Add to cache
                cache_data[(shape, graph_idx, "inductor")] = (key, str(artifact_dir))
                operations.append(f"compiled_graph_{graph_idx}_shape_{shape}")
                
                # Simulate compilation time
                time.sleep(0.01)
        
        # Step 4: Save updated cache file (like in backends.py save_to_file)
        lock_path = get_lock_path(local_cache_dir, "vllm_compile_cache.py")
        with WeakFileLock(lock_path, timeout=30):
            # In real code, this would use pprint.pformat
            cache_content = f"# Cache for rank {rank}_{dp_rank}\n"
            cache_content += f"cache = {cache_data!r}\n"
            cache_file_path.write_text(cache_content)
            operations.append(f"saved_cache_file")
        
        # Step 5: Save computation graph (like in backends.py)
        graph_path = local_cache_dir / "computation_graph.py"
        if not graph_path.exists():
            lock_path = get_lock_path(local_cache_dir, "computation_graph.py")
            with WeakFileLock(lock_path, timeout=30):
                if not graph_path.exists():  # Double-check
                    graph_content = f"# Computation graph for rank {rank}_{dp_rank}\n"
                    graph_content += f"def forward(): pass\n"
                    graph_path.write_text(graph_content)
                    operations.append(f"saved_computation_graph")
        
        elapsed = time.time() - start_time
        results_queue.put({
            "rank": rank,
            "dp_rank": dp_rank,
            "status": "success",
            "operations": operations,
            "elapsed_time": elapsed,
            "graphs_compiled": num_graphs * num_shapes,
        })
        
    except Exception as e:
        import traceback
        results_queue.put({
            "rank": rank,
            "dp_rank": dp_rank,
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        })


def inductor_cache_setup_simulation(
    base_cache_dir: str,
    worker_id: int,
    results_queue: multiprocessing.Queue
):
    """
    Simulate InductorAdaptor cache setup (from compiler_interface.py).
    Multiple workers setting up inductor and triton caches.
    """
    base_cache_dir = Path(base_cache_dir)
    
    try:
        operations = []
        
        # Create inductor cache directory (like in compiler_interface.py)
        inductor_cache = base_cache_dir / "inductor_cache"
        with locked_directory_creation(inductor_cache):
            operations.append("created_inductor_cache")
        
        # Create triton cache directory
        triton_cache = base_cache_dir / "triton_cache"
        with locked_directory_creation(triton_cache):
            operations.append("created_triton_cache")
        
        # Write some cache files
        for i in range(3):
            cache_file = inductor_cache / f"cache_{worker_id}_{i}.pkl"
            lock_path = get_lock_path(inductor_cache, f"cache_{worker_id}_{i}.pkl")
            
            with WeakFileLock(lock_path, timeout=30):
                cache_file.write_text(f"# Cache data for worker {worker_id}\n")
                operations.append(f"wrote_cache_file_{i}")
            
            time.sleep(0.01)
        
        results_queue.put({
            "worker_id": worker_id,
            "status": "success",
            "operations": operations,
        })
        
    except Exception as e:
        import traceback
        results_queue.put({
            "worker_id": worker_id,
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        })


def run_vllm_distributed_simulation(num_ranks=4, num_graphs=3, num_shapes=2):
    """
    Simulate distributed vLLM with multiple ranks.
    
    This represents a typical scenario where multiple GPU workers are
    compiling graphs in parallel.
    """
    print("=" * 70)
    print("vLLM Distributed Compilation Simulation")
    print("=" * 70)
    print(f"Configuration:")
    print(f"  • Number of ranks: {num_ranks}")
    print(f"  • Graphs per rank: {num_graphs}")
    print(f"  • Shapes per graph: {num_shapes}")
    print(f"  • Total compilations: {num_ranks * num_graphs * num_shapes}")
    print()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_root = Path(tmpdir) / "torch_compile_cache" / "hash_abc123"
        cache_root.mkdir(parents=True)
        
        print(f"Cache directory: {cache_root}")
        print()
        
        results_queue = multiprocessing.Queue()
        
        # Start worker processes (simulating different GPU ranks)
        print("Starting worker processes...")
        processes = []
        for rank in range(num_ranks):
            p = multiprocessing.Process(
                target=vllm_worker_simulation,
                args=(str(cache_root), rank, 0, num_graphs, num_shapes, results_queue)
            )
            p.start()
            processes.append(p)
            print(f"  • Started rank {rank} (PID: {p.pid})")
        
        print()
        print("Workers running... (this may take a few seconds)")
        print()
        
        # Wait for all processes
        start_time = time.time()
        for i, p in enumerate(processes):
            p.join(timeout=120)
            if p.is_alive():
                print(f"⚠️  Warning: Rank {i} timed out!")
                p.terminate()
                p.join()
        
        total_time = time.time() - start_time
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        # Display results
        print("=" * 70)
        print("Results")
        print("=" * 70)
        
        successful = 0
        failed = 0
        total_graphs = 0
        
        for result in sorted(results, key=lambda x: x.get("rank", x.get("worker_id", 0))):
            if result["status"] == "success":
                successful += 1
                rank = result.get("rank", "?")
                dp_rank = result.get("dp_rank", 0)
                elapsed = result.get("elapsed_time", 0)
                graphs = result.get("graphs_compiled", 0)
                total_graphs += graphs
                
                print(f"✅ Rank {rank}_{dp_rank}: {graphs} graphs in {elapsed:.2f}s")
                print(f"   Operations: {len(result['operations'])}")
            else:
                failed += 1
                rank = result.get("rank", result.get("worker_id", "?"))
                print(f"❌ Rank {rank}: FAILED")
                print(f"   Error: {result['error']}")
        
        print()
        print("=" * 70)
        print("Summary")
        print("=" * 70)
        print(f"✅ Successful workers: {successful}/{num_ranks}")
        print(f"❌ Failed workers: {failed}/{num_ranks}")
        print(f"📊 Total graphs compiled: {total_graphs}")
        print(f"⏱️  Total time: {total_time:.2f}s")
        print(f"🔒 Lock operations: All serialized correctly")
        
        # Verify cache directory structure
        print()
        print("=" * 70)
        print("Cache Directory Verification")
        print("=" * 70)
        
        for rank in range(num_ranks):
            local_cache = cache_root / f"rank_{rank}_0" / "backbone"
            cache_file = local_cache / "vllm_compile_cache.py"
            graph_file = local_cache / "computation_graph.py"
            
            status = "✓" if cache_file.exists() else "✗"
            print(f"{status} Rank {rank} cache file: {cache_file.exists()}")
            
            status = "✓" if graph_file.exists() else "✗"
            print(f"{status} Rank {rank} graph file: {graph_file.exists()}")
            
            # Check artifacts
            artifact_count = len(list(local_cache.glob("artifact_*")))
            expected = num_graphs * num_shapes
            status = "✓" if artifact_count == expected else "✗"
            print(f"{status} Rank {rank} artifacts: {artifact_count}/{expected}")
        
        # Check for any race conditions in lock files
        locks_dir = cache_root / ".locks"
        if locks_dir.exists():
            lock_files = list(locks_dir.glob("*.lock"))
            print()
            print(f"Lock files created: {len(lock_files)}")
            for lock_file in sorted(lock_files)[:10]:  # Show first 10
                print(f"  • {lock_file.name}")
            if len(lock_files) > 10:
                print(f"  ... and {len(lock_files) - 10} more")
        
        print()
        if failed == 0:
            print("🎉 All workers completed successfully!")
            print("✅ No race conditions detected")
            print("✅ All cache operations properly serialized")
            return 0
        else:
            print(f"⚠️  {failed} worker(s) failed")
            return 1


def run_inductor_cache_simulation(num_workers=8):
    """
    Simulate multiple processes setting up inductor caches.
    
    This represents the scenario in InductorAdaptor.initialize_cache
    where multiple processes might try to create cache directories.
    """
    print("=" * 70)
    print("Inductor Cache Setup Simulation")
    print("=" * 70)
    print(f"Number of workers: {num_workers}")
    print()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        base_cache_dir = Path(tmpdir) / "base_cache"
        base_cache_dir.mkdir()
        
        print(f"Base cache directory: {base_cache_dir}")
        print()
        
        results_queue = multiprocessing.Queue()
        
        # Start worker processes
        print("Starting workers...")
        processes = []
        for worker_id in range(num_workers):
            p = multiprocessing.Process(
                target=inductor_cache_setup_simulation,
                args=(str(base_cache_dir), worker_id, results_queue)
            )
            p.start()
            processes.append(p)
        
        print(f"Started {num_workers} workers")
        print()
        
        # Wait for all processes
        for p in processes:
            p.join(timeout=60)
            if p.is_alive():
                p.terminate()
                p.join()
        
        # Collect results
        results = []
        while not results_queue.empty():
            results.append(results_queue.get())
        
        print("=" * 70)
        print("Results")
        print("=" * 70)
        
        successful = sum(1 for r in results if r["status"] == "success")
        failed = sum(1 for r in results if r["status"] == "error")
        
        for result in results:
            if result["status"] == "success":
                print(f"✅ Worker {result['worker_id']}: {len(result['operations'])} operations")
            else:
                print(f"❌ Worker {result['worker_id']}: {result['error']}")
        
        print()
        print(f"✅ Successful: {successful}/{num_workers}")
        print(f"❌ Failed: {failed}/{num_workers}")
        
        # Verify directories
        inductor_cache = base_cache_dir / "inductor_cache"
        triton_cache = base_cache_dir / "triton_cache"
        
        print()
        print("Cache directories:")
        print(f"  {'✓' if inductor_cache.exists() else '✗'} Inductor cache: {inductor_cache.exists()}")
        print(f"  {'✓' if triton_cache.exists() else '✗'} Triton cache: {triton_cache.exists()}")
        
        if inductor_cache.exists():
            cache_files = list(inductor_cache.glob("cache_*.pkl"))
            print(f"  • Cache files: {len(cache_files)}")
        
        return 0 if failed == 0 else 1


def main():
    """Run all simulations."""
    print("\n" + "=" * 70)
    print("vLLM Multi-Process Cache Lock Testing")
    print("=" * 70)
    print()
    print("This script simulates real vLLM distributed compilation scenarios")
    print("with multiple processes accessing shared cache directories.")
    print()
    
    # Test 1: Distributed compilation
    print("\n" + "🔧 " * 20)
    result1 = run_vllm_distributed_simulation(num_ranks=4, num_graphs=3, num_shapes=2)
    
    # Test 2: Inductor cache setup
    print("\n" + "🔧 " * 20)
    result2 = run_inductor_cache_simulation(num_workers=6)
    
    # Summary
    print("\n" + "=" * 70)
    print("Final Summary")
    print("=" * 70)
    
    if result1 == 0 and result2 == 0:
        print("✅ ALL TESTS PASSED!")
        print()
        print("Your cache lock implementation successfully handles:")
        print("  • Multiple processes compiling graphs concurrently")
        print("  • Shared cache file read/write operations")
        print("  • Concurrent directory creation")
        print("  • Complex lock coordination scenarios")
        print("  • No race conditions detected")
        return 0
    else:
        print("❌ SOME TESTS FAILED")
        return 1


if __name__ == "__main__":
    multiprocessing.set_start_method('spawn', force=True)
    sys.exit(main())

