# Multi-Process Testing Guide for vLLM Cache Locks

This guide explains how to test the cache lock implementation with multiple vLLM processes, simulating real distributed training and inference scenarios.

## Overview

The cache lock implementation must handle concurrent access from multiple processes, similar to what happens in distributed vLLM deployments where multiple GPUs/ranks access shared compilation caches.

## Test Files

### 1. `tests/compilation/test_multiprocess_cache_locks.py`
Pytest-based multi-process tests using `multiprocessing` module.

**Test classes:**
- `TestMultiprocessCacheLocks`: Core multi-process lock tests
- `TestMultiprocessStress`: Stress tests with many processes

**Key tests:**
- Multiple processes writing to same cache file
- Concurrent directory creation (different and same directories)
- Realistic compilation simulation
- Mixed read/write operations
- Counter increment stress test (20 processes)

### 2. `test_multiprocess_vllm_simulation.py`
Standalone script simulating realistic vLLM scenarios.

**Simulations:**
- Distributed vLLM with multiple ranks
- Inductor cache setup with concurrent workers
- Real cache file operations (like VllmBackend and CompilerManager)

## Running the Tests

### Quick Standalone Test (Recommended First)

```bash
# Run realistic vLLM simulation
python test_multiprocess_vllm_simulation.py
```

This will:
- Simulate 4 ranks compiling 3 graphs at 2 shapes each
- Test 6 workers setting up inductor caches concurrently
- Show detailed progress and results
- Verify no race conditions occurred

**Expected output:**
```
======================================================================
vLLM Multi-Process Cache Lock Testing
======================================================================
...
✅ ALL TESTS PASSED!

Your cache lock implementation successfully handles:
  • Multiple processes compiling graphs concurrently
  • Shared cache file read/write operations
  • Concurrent directory creation
  • Complex lock coordination scenarios
  • No race conditions detected
```

### Pytest Multi-Process Tests

```bash
# Run all multi-process tests
python -m pytest tests/compilation/test_multiprocess_cache_locks.py -v

# Run with more output
python -m pytest tests/compilation/test_multiprocess_cache_locks.py -v -s

# Run specific test
python -m pytest tests/compilation/test_multiprocess_cache_locks.py::TestMultiprocessCacheLocks::test_multiprocess_cache_file_writes -v

# Run stress tests (marked as slow)
python -m pytest tests/compilation/test_multiprocess_cache_locks.py -v -m slow_test
```

### Using uv

```bash
# Run all multi-process tests
uv run pytest tests/compilation/test_multiprocess_cache_locks.py -v

# Run standalone simulation
uv run python test_multiprocess_vllm_simulation.py
```

## Test Scenarios Explained

### Scenario 1: Multiple Ranks Compiling Graphs

**What it tests:**
- Each rank (GPU) creates its own cache directory structure
- Each rank compiles multiple graphs at different shapes
- All ranks read/write to their own cache files
- Shared lock directory at cache root

**Code flow:**
```python
cache_root/
  .locks/                          # Shared lock directory
    vllm_compile_cache.py.lock     # Lock file
    computation_graph.py.lock
    artifact_*.lock
  rank_0_0/
    backbone/
      vllm_compile_cache.py        # Rank-specific cache
      computation_graph.py
      artifact_shape_0_subgraph_0/
      artifact_shape_1_subgraph_0/
  rank_1_0/
    backbone/
      ...
```

**Potential race conditions tested:**
- ✅ Multiple processes creating rank directories simultaneously
- ✅ Concurrent writes to cache files
- ✅ Artifact directory creation collisions
- ✅ Lock file management across processes

### Scenario 2: Shared Cache File Writes

**What it tests:**
- Multiple processes writing to the SAME file
- Read-modify-write operations
- Lock serialization across processes

**How it works:**
```python
# 4 workers, 10 iterations each = 40 total writes
Process 1: Read file → Add line → Write file (locked)
Process 2: Read file → Add line → Write file (locked)
...
# Verify: Exactly 40 lines, no duplicates, no missing entries
```

**Expected behavior:**
- All 40 entries present (no lost writes)
- No duplicate entries (no race conditions)
- Operations properly serialized

### Scenario 3: Concurrent Directory Creation

**What it tests:**
- Multiple processes creating the same directory
- Lock coordination for directory creation

**Test variations:**
- Different directories (each process creates its own)
- Same directory (all processes try to create identical path)

**Expected behavior:**
- No "File exists" errors
- No corruption from concurrent mkdir operations
- Lock properly serializes directory creation

### Scenario 4: Inductor Cache Setup

**What it tests:**
- Simulates `InductorAdaptor.initialize_cache()`
- Multiple workers setting up shared inductor/triton caches
- Concurrent writes to cache directories

**Real-world context:**
When vLLM starts multiple GPU workers, they all call `initialize_cache()` nearly simultaneously. Without proper locking, this could cause:
- Race conditions in directory creation
- Corrupted cache files
- Inconsistent environment variable settings

### Scenario 5: Counter Increment Stress Test

**What it tests:**
- 20 processes incrementing a shared counter
- Maximum lock contention scenario
- Correctness under heavy load

**How it verifies correctness:**
```python
counter_file = "0"
# 20 processes each do: read, increment, write (locked)
# Final value should be exactly 20
# Less than 20 = lost updates (race condition)
# More than 20 = impossible but indicates serious corruption
```

## Understanding the Output

### Successful Run

```
✅ Rank 0_0: 6 graphs in 0.45s
   Operations: 15
✅ Rank 1_0: 6 graphs in 0.47s
   Operations: 15
...
✅ Successful workers: 4/4
📊 Total graphs compiled: 24
⏱️  Total time: 0.50s
🔒 Lock operations: All serialized correctly
```

**What this means:**
- All ranks completed successfully
- Each performed all expected operations
- Total time reasonable (parallelism working)
- Lock serialization working correctly

### Failed Run (What to Look For)

```
❌ Rank 2: FAILED
   Error: Timeout waiting for lock
```

**Possible causes:**
- Deadlock in lock acquisition
- Process hung while holding lock
- Lock file corruption
- File system issues

```
❌ Counter should be 20, got 18 (race condition!)
```

**Indicates:**
- Lost updates due to improper locking
- Race condition in read-modify-write
- Lock not properly acquired or released

## Troubleshooting

### Test Hangs

**Symptoms:** Test runs for long time without completing

**Possible causes:**
1. Deadlock in lock acquisition
2. Process waiting indefinitely for lock
3. Lock file not released properly

**Debug steps:**
```bash
# Run with timeout
python -m pytest tests/compilation/test_multiprocess_cache_locks.py -v --timeout=60

# Check for zombie processes
ps aux | grep python

# Kill hung processes
pkill -f test_multiprocess
```

### Race Conditions Detected

**Symptoms:** 
- Missing cache entries
- Duplicate entries
- Counter not at expected value

**What this means:**
- Locks not properly protecting critical sections
- Read-modify-write operations not atomic
- Lock acquisition/release timing issues

**How to debug:**
```python
# Add more logging in _cache_locks.py
logger.info(f"Acquiring lock: {lock_file}")
# ... in WeakFileLock

# Run single test with output
python -m pytest tests/compilation/test_multiprocess_cache_locks.py::TestMultiprocessCacheLocks::test_multiprocess_cache_file_writes -v -s
```

### File System Issues

**Symptoms:**
- "Operation not supported" errors
- "File exists" errors despite locking
- Stale lock files

**Common causes:**
1. NFS or network file system issues
2. File system doesn't support flock
3. Permission issues

**Solutions:**
```python
# The implementation already handles this:
# - Falls back to SoftFileLock for unsupported filesystems
# - Cleans up stale lock files on release errors

# To test specific filesystem:
import tempfile
tmpdir = "/path/to/specific/fs"  # e.g., NFS mount
# Run tests with TMPDIR set
```

## Advanced Testing

### Custom Scenarios

Create your own test scenarios:

```python
import multiprocessing
from pathlib import Path
from vllm.compilation._cache_locks import WeakFileLock, get_lock_path

def custom_worker(cache_dir, worker_id, queue):
    # Your custom logic here
    cache_dir = Path(cache_dir)
    lock_path = get_lock_path(cache_dir, "my_resource")
    
    with WeakFileLock(lock_path, timeout=30):
        # Critical section
        pass
    
    queue.put((worker_id, "success"))

# Run your test
import tempfile
with tempfile.TemporaryDirectory() as tmpdir:
    queue = multiprocessing.Queue()
    processes = [
        multiprocessing.Process(target=custom_worker, args=(tmpdir, i, queue))
        for i in range(10)
    ]
    for p in processes: p.start()
    for p in processes: p.join()
    # Verify results...
```

### Stress Testing

Increase process counts to test limits:

```python
# Modify test_multiprocess_vllm_simulation.py
run_vllm_distributed_simulation(
    num_ranks=16,      # More ranks
    num_graphs=10,     # More graphs
    num_shapes=5       # More shapes
)
# This creates 16 * 10 * 5 = 800 compilation operations
```

### Network File Systems

Test on NFS or other network file systems:

```bash
# Set temp directory to NFS mount
export TMPDIR=/nfs/mount/point
python test_multiprocess_vllm_simulation.py

# Or use pytest
pytest tests/compilation/test_multiprocess_cache_locks.py -v --basetemp=/nfs/mount/point
```

## Performance Metrics

### What to Measure

1. **Total time**: Should scale reasonably with number of processes
2. **Lock wait time**: Watch for excessive waiting (logged every 10 seconds)
3. **Success rate**: Should be 100%
4. **Lock file count**: Should match number of unique resources

### Expected Performance

| Scenario | Processes | Operations | Typical Time |
|----------|-----------|------------|--------------|
| Cache file writes | 4 | 40 | < 2s |
| Directory creation | 8 | 8 | < 1s |
| Distributed compilation | 4 | 24 graphs | < 5s |
| Counter increment | 20 | 20 | < 3s |

**Note:** Times may vary based on:
- File system speed
- CPU cores available
- System load

## Integration with Full vLLM Tests

### Running with Real vLLM

```bash
# Run vLLM compilation tests
python -m pytest tests/compile/ -v

# Run specific compilation test
python -m pytest tests/compile/test_basic_correctness.py -v

# With torch.compile enabled
VLLM_USE_TORCH_COMPILE=1 python -m pytest tests/compile/ -v
```

### Environment Variables

```bash
# Disable compile cache (for testing)
export VLLM_DISABLE_COMPILE_CACHE=1

# Enable specific compiler
export VLLM_USE_STANDALONE_COMPILE=1  # For PyTorch 2.8+

# Set cache directory
export VLLM_CACHE_ROOT=/custom/cache/dir
```

## Success Criteria

Your multi-process testing should show:

✅ **All processes complete successfully**
- No timeouts
- No errors
- All operations performed

✅ **No race conditions**
- Correct file contents
- No missing data
- No duplicate entries

✅ **Proper lock management**
- Lock files created and cleaned up
- Readable lock file names (no hashes)
- Appropriate lock directory structure

✅ **Performance acceptable**
- Reasonable total execution time
- No excessive lock waiting
- Good parallelism

## Common Issues and Solutions

### Issue: Tests pass in pytest but fail in standalone script

**Solution:** Check multiprocessing start method
```python
# Add to script
multiprocessing.set_start_method('spawn', force=True)
```

### Issue: Lock files accumulate over time

**Solution:** This is expected behavior. Lock files are lightweight and cleaned up on process exit. If concerned:
```bash
# Clean up manually
rm -rf /tmp/cache_dir/.locks/*.lock
```

### Issue: Different results on different file systems

**Solution:** This is expected. The implementation handles different file system capabilities:
- ext4, xfs: Full flock support
- NFS: May use SoftFileLock fallback
- Windows: Different locking semantics

Test on your target deployment file system!

## Next Steps

After all multi-process tests pass:

1. ✅ Run full vLLM test suite
2. ✅ Test on production hardware/file systems
3. ✅ Test with real distributed workloads
4. ✅ Monitor lock files in production
5. ✅ Verify no performance regressions

## Summary

Multi-process testing ensures your cache lock implementation:
- Handles concurrent access correctly
- Prevents race conditions
- Works across process boundaries
- Scales to realistic workloads
- Maintains data integrity

Run these tests regularly, especially after any changes to lock-related code!

