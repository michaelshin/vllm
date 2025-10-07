# Testing Guide: Cache Lock Cleanup Changes

This document describes how to test the cache lock cleanup changes made to vLLM's compilation cache implementation.

## Summary of Changes

The writer locks implementation for compilation caches has been cleaned up:

1. **Removed hashing mechanism**: Lock file names now use direct sanitization instead of MD5 hashing
2. **Added helper functions**: `get_lock_path()` and `locked_directory_creation()`
3. **Centralized lock management**: All lock operations now use consistent patterns
4. **Fixed bugs**: Timeout calculation and indentation issues

## Quick Verification

### Option 1: Simple Verification Script

Run the quick verification script to check that everything imports and works:

```bash
python verify_changes.py
```

This will:
- Verify all functions import correctly
- Check that hashing has been removed
- Test basic functionality
- Confirm integration with other modules

### Option 2: Standalone Test

Run the comprehensive standalone test (no pytest needed):

```bash
python test_cache_locks_simple.py
```

This will test:
- `get_lock_path()` sanitization behavior
- `locked_directory_creation()` functionality
- `WeakFileLock` thread safety
- Integration scenarios

## Full Test Suite

### Using uv (recommended)

```bash
# Run all compilation tests
uv run pytest tests/compilation/ -v

# Run only cache lock tests
uv run pytest tests/compilation/test_cache_locks.py -v
uv run pytest tests/compilation/test_cache_lock_helpers.py -v
```

### Using pytest directly

```bash
# Run all compilation tests
python -m pytest tests/compilation/ -v

# Run only cache lock tests
python -m pytest tests/compilation/test_cache_locks.py -v
python -m pytest tests/compilation/test_cache_lock_helpers.py -v

# Run with more details
python -m pytest tests/compilation/ -v --tb=short
```

## Test Files

### 1. `tests/compilation/test_cache_locks.py`
Existing tests for basic lock functionality:
- Basic lock acquisition and release
- Concurrent access serialization
- Direct file locking
- Concurrent cache file operations
- Concurrent directory creation
- Fallback to SoftFileLock

### 2. `tests/compilation/test_cache_lock_helpers.py`
New tests for helper functions:

#### `TestGetLockPath` class:
- Simple filename handling
- Sanitization of spaces, path separators, special characters
- Handling of files already ending with `.lock`
- Long filename truncation (>250 chars)
- Actual vLLM use cases (cache files, artifacts, etc.)
- Locks directory auto-creation
- Consistent path generation

#### `TestLockedDirectoryCreation` class:
- Simple directory creation
- Nested directory creation
- Idempotent creation (existing dirs)
- Concurrent creation with locking
- Lock file creation verification
- Actual vLLM use cases (cache dirs, inductor cache, etc.)

#### `TestIntegration` class:
- Realistic compilation cache scenarios
- Lock path uniqueness across resources

### 3. `test_cache_locks_simple.py`
Standalone test script (no dependencies):
- All basic functionality
- Thread safety verification
- Integration scenarios
- Human-readable output

### 4. `verify_changes.py`
Quick verification script:
- Import checks
- Function signature checks
- Hashing removal verification
- Basic functionality tests

## Expected Lock File Names

After the cleanup, lock files have readable names:

| Resource | Lock File Name |
|----------|----------------|
| `vllm_compile_cache.py` | `vllm_compile_cache.py.lock` |
| `computation_graph.py` | `computation_graph.py.lock` |
| `artifact_shape_8_subgraph_0` | `artifact_shape_8_subgraph_0.lock` |
| `dir_creation_backbone` | `dir_creation_backbone.lock` |
| `path/to/file` | `path_to_file.lock` |
| `file with spaces` | `file_with_spaces.lock` |

**Before cleanup (with hashing):**
- `resource_a1b2c3d4ef.lock` ❌ (not human-readable)

**After cleanup (without hashing):**
- `vllm_compile_cache.py.lock` ✅ (clear and readable)

## Linter Checks

Run linter on modified files:

```bash
# Check specific files
ruff check vllm/compilation/_cache_locks.py
ruff check vllm/compilation/compiler_interface.py
ruff check vllm/compilation/backends.py

# Format check
ruff format --check vllm/compilation/

# Fix formatting if needed
ruff format vllm/compilation/
```

## Manual Testing Scenarios

### Scenario 1: Concurrent Directory Creation

```python
from pathlib import Path
from vllm.compilation._cache_locks import locked_directory_creation
import threading

def create_dir(dir_path):
    with locked_directory_creation(dir_path):
        print(f"Created: {dir_path}")

# Multiple threads creating same directory
threads = [threading.Thread(target=create_dir, args=(Path("/tmp/test_dir"),)) for _ in range(5)]
for t in threads: t.start()
for t in threads: t.join()
```

### Scenario 2: Lock File Naming

```python
from pathlib import Path
from vllm.compilation._cache_locks import get_lock_path

base = Path("/tmp")
print(get_lock_path(base, "file:with*special?chars").name)
# Output: file_with_special_chars.lock (not a hash!)
```

### Scenario 3: Cache File Operations

```python
from pathlib import Path
from vllm.compilation._cache_locks import WeakFileLock, get_lock_path

cache_dir = Path("/tmp/cache")
cache_dir.mkdir(exist_ok=True)

lock_path = get_lock_path(cache_dir, "vllm_compile_cache.py")
with WeakFileLock(lock_path):
    # Write cache file safely
    (cache_dir / "vllm_compile_cache.py").write_text("# Cache data")
```

## Troubleshooting

### Import Errors

If you get import errors, make sure you're in the vllm directory and the package is installed:

```bash
cd /path/to/vllm
pip install -e .
# or
uv pip install -e .
```

### Test Failures

1. Check that all three main files were updated:
   - `vllm/compilation/_cache_locks.py`
   - `vllm/compilation/compiler_interface.py`
   - `vllm/compilation/backends.py`

2. Verify no syntax errors:
   ```bash
   python -m py_compile vllm/compilation/_cache_locks.py
   ```

3. Check for linter issues:
   ```bash
   ruff check vllm/compilation/
   ```

### Thread Safety Issues

If you see race conditions or deadlocks, check that:
- All directory creation uses `locked_directory_creation()`
- All file writes use `WeakFileLock` with `get_lock_path()`
- No locks are held while waiting for other locks (no nested locks on same resource)

## Success Criteria

All tests should pass, showing:
- ✅ No hashing in lock file names
- ✅ Readable lock file names
- ✅ Proper sanitization of special characters
- ✅ Thread-safe concurrent operations
- ✅ Correct lock file creation and cleanup
- ✅ No linter errors
- ✅ Backward compatibility maintained

## Next Steps

After all tests pass:

1. Run the full vLLM test suite to ensure no regressions
2. Test with actual compilation workloads
3. Verify lock files are created with readable names in production
4. Monitor for any file system issues with lock files

