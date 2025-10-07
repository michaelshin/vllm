# vLLM Compilation Cache Locking

This document describes the lock mechanisms implemented in vLLM for compilation graphs, based on Hugging Face Hub's cache locking approach.

## Overview

vLLM's compilation system now includes robust file locking mechanisms to prevent race conditions during concurrent compilation cache operations. This is especially important in multi-process or multi-node scenarios where multiple vLLM instances might access the same cache directory simultaneously.

## Problem Statement

Without proper locking, concurrent compilation operations can lead to:

1. **Cache file corruption**: Multiple processes writing to `vllm_compile_cache.py` simultaneously
2. **Directory creation races**: Multiple processes trying to create the same cache directories
3. **Artifact storage conflicts**: Compiled artifacts being saved/loaded concurrently
4. **Metadata inconsistency**: Graph metadata being updated by multiple processes

## Solution: WeakFileLock-based Locking

Our implementation is based on Hugging Face Hub's `WeakFileLock` mechanism, which provides:

- **Cross-platform compatibility**: Works on Windows, Linux, and macOS
- **Filesystem fallback**: Automatically falls back to `SoftFileLock` when `flock` is not supported
- **Graceful failure handling**: Won't crash if lock release fails
- **Timeout support**: Configurable timeouts for lock acquisition
- **Detailed logging**: Progress logging for long-running lock acquisitions

## Key Components

### 1. WeakFileLock

```python
from vllm.compilation._cache_locks import WeakFileLock

with WeakFileLock(lock_file_path, timeout=60):
    # Critical section - safe file operations
    pass
```

Features:
- Automatic fallback to `SoftFileLock` if filesystem doesn't support `flock`
- Logs progress every 10 seconds during lock acquisition
- Graceful cleanup even if release fails

### 2. CompilationCacheLock

```python
from vllm.compilation._cache_locks import CompilationCacheLock

cache_lock = CompilationCacheLock("/path/to/cache")

# Lock cache file operations
with cache_lock.lock_cache_file("vllm_compile_cache.py"):
    # Safe to read/write cache file
    pass

# Lock directory creation
with cache_lock.lock_directory_creation("/path/to/new/dir"):
    os.makedirs("/path/to/new/dir", exist_ok=True)

# Lock artifact storage
with cache_lock.lock_artifact_storage("artifact_key"):
    # Safe to save/load compilation artifacts
    pass

# Lock metadata operations
with cache_lock.lock_compilation_metadata("graph_hash"):
    # Safe to update compilation metadata
    pass
```

## Integration Points

The locking mechanisms are integrated at key points in the compilation pipeline:

### 1. Cache File Operations (CompilerManager)

```python
# Loading cache
with self.cache_lock.lock_cache_file(self.cache_file_path):
    if os.path.exists(self.cache_file_path):
        with open(self.cache_file_path) as f:
            self.cache = ast.literal_eval(f.read())

# Saving cache
with self.cache_lock.lock_cache_file(self.cache_file_path):
    with open(self.cache_file_path, "w") as f:
        f.write(data)
```

### 2. Directory Creation (VllmBackend)

```python
# Cache directory creation
with cache_lock.lock_directory_creation(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)

# Local cache directory creation  
with cache_lock.lock_directory_creation(local_cache_dir):
    os.makedirs(local_cache_dir, exist_ok=True)
```

### 3. Inductor Cache Setup (InductorAdaptor)

```python
# Inductor cache directory
with cache_lock.lock_directory_creation(inductor_cache):
    os.makedirs(inductor_cache, exist_ok=True)

# Triton cache directory
with cache_lock.lock_directory_creation(triton_cache):
    os.makedirs(triton_cache, exist_ok=True)
```

### 4. Artifact Storage (InductorStandaloneAdaptor)

```python
# Saving compiled artifacts
with cache_lock.lock_artifact_storage(key):
    compiled_graph.save(path=path, format="unpacked")
```

### 5. Graph and Code Saving

```python
# Computation graph saving
with cache_lock.lock_cache_file(graph_path):
    if not os.path.exists(graph_path):
        with open(graph_path, "w") as f:
            f.write(src)

# Transformed code saving
with cache_lock.lock_cache_file(decompiled_file):
    if not os.path.exists(decompiled_file):
        with open(decompiled_file, "w") as f:
            f.write(src)
```

## File Structure

The lock implementation creates a `.locks` directory within each cache directory:

```
cache_dir/
├── .locks/                          # Lock files directory
│   ├── vllm_compile_cache.py.lock  # Cache file lock
│   ├── dir_creation_abc123.lock    # Directory creation lock
│   ├── artifact_xyz789.lock        # Artifact storage lock
│   └── metadata_def456.lock        # Metadata operation lock
├── vllm_compile_cache.py           # Compilation cache
├── computation_graph.py            # Graph representation
├── inductor_cache/                 # Inductor cache files
└── triton_cache/                   # Triton cache files
```

## Benefits

1. **Prevents Race Conditions**: Eliminates cache corruption from concurrent access
2. **Multi-Process Safety**: Safe to run multiple vLLM instances with shared cache
3. **Distributed Deployment Friendly**: Works across nodes with shared storage
4. **Minimal Performance Impact**: Locks are only held during file operations
5. **Robust Error Handling**: Graceful degradation when locks fail
6. **Cross-Platform**: Works consistently across different operating systems

## Usage Examples

### Basic Usage in Compilation Code

```python
from vllm.compilation._cache_locks import get_or_create_cache_lock

# Get lock manager for cache directory
cache_lock = get_or_create_cache_lock("/path/to/cache")

# Safe cache operations
with cache_lock.lock_cache_file("/path/to/cache/file.py"):
    # Read/write cache file safely
    pass
```

### Concurrent Process Example

```python
import multiprocessing
from vllm.compilation._cache_locks import CompilationCacheLock

def worker_process(worker_id, cache_dir):
    cache_lock = CompilationCacheLock(cache_dir)
    
    with cache_lock.lock_cache_file(f"{cache_dir}/shared_cache.py"):
        # Each process will acquire lock in turn
        print(f"Worker {worker_id} has exclusive access")
        # Safe to modify shared cache

# Start multiple processes
processes = []
for i in range(4):
    p = multiprocessing.Process(target=worker_process, args=(i, "/shared/cache"))
    processes.append(p)
    p.start()

for p in processes:
    p.join()
```

## Configuration

The locking behavior can be configured through environment variables:

- `FILELOCK_LOG_EVERY_SECONDS`: How often to log lock acquisition progress (default: 10 seconds)

## Testing

The implementation includes comprehensive tests covering:

- Basic lock functionality
- Concurrent access scenarios  
- Filesystem fallback behavior
- Lock manager caching
- Race condition prevention

Run tests with:
```bash
pytest vllm/tests/compilation/test_cache_locks.py
```

## Comparison with Hugging Face Hub

| Feature | Hugging Face Hub | vLLM Implementation |
|---------|------------------|-------------------|
| Base Lock | WeakFileLock | WeakFileLock (adapted) |
| Fallback | SoftFileLock | SoftFileLock |
| Use Cases | Model cache | Compilation cache |
| Lock Granularity | Per model file | Per cache operation type |
| Directory Structure | `.locks` in cache root | `.locks` per cache dir |
| Timeout Support | ✅ | ✅ |
| Progress Logging | ✅ | ✅ |
| Cross-Platform | ✅ | ✅ |

## Future Enhancements

Potential improvements for the locking system:

1. **Lock Analytics**: Track lock contention and performance metrics
2. **Distributed Locking**: Support for distributed lock managers (Redis, etc.)
3. **Lock Hierarchy**: Implement lock ordering to prevent deadlocks
4. **Adaptive Timeouts**: Dynamic timeout adjustment based on operation type
5. **Lock Monitoring**: Health checks and automatic lock cleanup

## Troubleshooting

### Common Issues

1. **Lock Files Not Cleaned Up**: This is expected behavior; lock files are reused
2. **Permission Errors**: Ensure proper write permissions on cache directory
3. **Timeout Errors**: Increase timeout or check for deadlocks
4. **Performance Issues**: Monitor lock contention in high-concurrency scenarios

### Debug Information

Enable debug logging to see lock operations:
```python
import logging
logging.getLogger("vllm.compilation._cache_locks").setLevel(logging.DEBUG)
```

### Manual Lock Cleanup

If needed, lock files can be safely deleted when no vLLM processes are running:
```bash
find /path/to/cache -name "*.lock" -delete
```

## Conclusion

The compilation cache locking system provides robust protection against race conditions while maintaining the performance and usability of vLLM's compilation pipeline. By adopting the proven approach from Hugging Face Hub, we ensure reliable operation in concurrent and distributed environments.
