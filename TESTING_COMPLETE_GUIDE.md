# Complete Testing Guide for Cache Lock Cleanup

This is the master guide for testing all aspects of the cache lock cleanup changes in vLLM.

## Quick Start

### Option 1: Run All Tests (Recommended)

```bash
# Make script executable (first time only)
chmod +x run_cache_lock_tests.sh

# Run all tests
./run_cache_lock_tests.sh

# Run with stress tests
./run_cache_lock_tests.sh --slow
```

### Option 2: Individual Test Commands

```bash
# 1. Multi-process simulation (realistic vLLM scenario)
python test_multiprocess_vllm_simulation.py

# 2. Basic pytest tests
python -m pytest tests/compilation/test_cache_locks.py -v

# 3. Helper function tests
python -m pytest tests/compilation/test_cache_lock_helpers.py -v

# 4. Multi-process tests
python -m pytest tests/compilation/test_multiprocess_cache_locks.py -v
```

### Option 3: Using uv

```bash
# Run specific test file
uv run pytest tests/compilation/test_cache_lock_helpers.py -v

# Run all compilation tests
uv run pytest tests/compilation/ -v

# Run simulation
uv run python test_multiprocess_vllm_simulation.py
```

## Test Files Overview

| File | Type | Purpose | Processes | Duration |
|------|------|---------|-----------|----------|
| `test_cache_locks.py` | Pytest | Basic lock functionality | Multi-threaded | ~5s |
| `test_cache_lock_helpers.py` | Pytest | Helper functions | Single | ~3s |
| `test_multiprocess_cache_locks.py` | Pytest | Multi-process locks | Multi-process | ~10s |
| `test_multiprocess_vllm_simulation.py` | Standalone | Realistic vLLM simulation | Multi-process | ~5s |

## What Gets Tested

### 1. Lock File Naming (No Hashing)

**Test:** `test_cache_lock_helpers.py::TestGetLockPath`

**Verifies:**
- ✅ Simple filenames become readable locks: `file.py` → `file.py.lock`
- ✅ Special characters sanitized: `path/to/file` → `path_to_file.lock`
- ✅ Long names truncated to fit filesystem limits
- ✅ No MD5 hashing used
- ✅ `.locks` directory created automatically

**Example outputs:**
```
vllm_compile_cache.py → vllm_compile_cache.py.lock  ✅ Readable!
computation_graph.py  → computation_graph.py.lock   ✅ Readable!
file:with*chars       → file_with_chars.lock        ✅ Sanitized!
```

### 2. Directory Creation with Locking

**Test:** `test_cache_lock_helpers.py::TestLockedDirectoryCreation`

**Verifies:**
- ✅ Directories created with proper locking
- ✅ Nested directories work (parents created)
- ✅ Idempotent (no error on existing dir)
- ✅ Thread-safe concurrent creation
- ✅ Real vLLM use cases (cache_dir, local_cache_dir, etc.)

### 3. Basic Lock Functionality

**Test:** `test_cache_locks.py`

**Verifies:**
- ✅ Lock acquisition and release
- ✅ Concurrent thread serialization
- ✅ Direct file locking without manager
- ✅ Cache file read/write operations
- ✅ Fallback to SoftFileLock on unsupported filesystems

### 4. Multi-Process Scenarios

**Test:** `test_multiprocess_cache_locks.py`

**Verifies:**
- ✅ Multiple processes writing to same file
- ✅ Multiple processes creating directories
- ✅ Realistic compilation artifact creation
- ✅ Mixed read/write operations
- ✅ Stress test: 20 processes, shared counter

**Key insight:** Tests actual race conditions that can occur in distributed vLLM:
```python
# Without proper locking:
Process 1: Read counter (0) → Write 1
Process 2: Read counter (0) → Write 1  # Lost update!
Final: 1 (should be 2) ❌

# With proper locking:
Process 1: Lock → Read (0) → Write 1 → Unlock
Process 2: Lock → Read (1) → Write 2 → Unlock
Final: 2 ✅
```

### 5. Realistic vLLM Simulation

**Test:** `test_multiprocess_vllm_simulation.py`

**Simulates two real scenarios:**

**Scenario A: Distributed Compilation (4 ranks)**
```
Rank 0: Create cache_dir → Compile 6 graphs → Save cache
Rank 1: Create cache_dir → Compile 6 graphs → Save cache
Rank 2: Create cache_dir → Compile 6 graphs → Save cache
Rank 3: Create cache_dir → Compile 6 graphs → Save cache
```

**Scenario B: Inductor Cache Setup (6 workers)**
```
Worker 0-5: Create inductor_cache/ → Create triton_cache/ → Write cache files
```

**Verifies:**
- ✅ All ranks complete successfully
- ✅ All cache files created
- ✅ All artifacts present
- ✅ No race conditions
- ✅ Lock files properly named

## Expected Test Results

### Success Indicators

```
✅ All workers completed successfully
✅ No race conditions detected
✅ All cache operations properly serialized
✅ Lock files have readable names
✅ Correct number of cache entries/artifacts
✅ No timeouts or hangs
```

### Failure Indicators

```
❌ Worker X timed out (deadlock?)
❌ Counter should be N, got M (race condition!)
❌ Missing cache entries (lost writes)
❌ Duplicate entries (concurrent write collision)
❌ Directory creation failed (permissions?)
```

## Common Testing Scenarios

### Test 1: Fresh Installation

```bash
# Clone and install vllm
cd /path/to/vllm
pip install -e .

# Run tests
./run_cache_lock_tests.sh
```

**Expected:** All tests pass, ~20 seconds total

### Test 2: After Code Changes

```bash
# Make changes to _cache_locks.py, compiler_interface.py, or backends.py

# Check linting first
ruff check vllm/compilation/

# Run tests
./run_cache_lock_tests.sh

# If tests fail, run with more verbosity
python -m pytest tests/compilation/ -v -s --tb=long
```

### Test 3: Specific Platform/Filesystem

```bash
# Test on NFS
export TMPDIR=/nfs/mount
python test_multiprocess_vllm_simulation.py

# Test on specific temp location
python -m pytest tests/compilation/test_multiprocess_cache_locks.py --basetemp=/custom/tmp
```

### Test 4: Stress Testing

```bash
# Run stress tests (marked as slow_test)
./run_cache_lock_tests.sh --slow

# Or specifically
python -m pytest tests/compilation/test_multiprocess_cache_locks.py::TestMultiprocessStress -v
```

## Debugging Failed Tests

### Timeout/Hang

**Symptoms:**
```
test_multiprocess_cache_file_writes ... [hanging]
```

**Debug:**
```bash
# Run with timeout
python -m pytest tests/compilation/ --timeout=60 -v

# Check for hung processes
ps aux | grep python | grep test_

# Kill if needed
pkill -f test_multiprocess
```

**Common causes:**
- Deadlock in lock acquisition
- Process crashed while holding lock
- Lock file not released

### Race Condition Detected

**Symptoms:**
```
❌ Counter should be 20, got 18 (race condition!)
```

**This is BAD** - means lock not protecting critical section properly.

**Debug:**
```python
# Add logging to _cache_locks.py WeakFileLock
logger.info(f"[PID {os.getpid()}] Acquiring lock: {lock_file}")
# ... before lock.acquire()

logger.info(f"[PID {os.getpid()}] Acquired lock: {lock_file}")
# ... after lock.acquire()

logger.info(f"[PID {os.getpid()}] Released lock: {lock_file}")
# ... after lock.release()
```

**Check:**
1. Is lock acquired before critical section?
2. Is lock held during entire critical section?
3. Is lock released properly?
4. Are multiple locks being used correctly?

### Import Errors

**Symptoms:**
```
ImportError: cannot import name 'get_lock_path'
```

**Fix:**
```bash
# Reinstall vllm
pip install -e . --no-build-isolation

# Or
python setup.py develop

# Verify
python -c "from vllm.compilation._cache_locks import get_lock_path; print('OK')"
```

## Performance Expectations

### Typical Timing

| Test Suite | Tests | Duration |
|------------|-------|----------|
| Basic locks | 6 | 2-5s |
| Helper functions | 15+ | 3-5s |
| Multi-process | 5 | 10-15s |
| Stress tests | 1 | 5-10s |
| Simulation | 2 | 5-10s |
| **Total** | **30+** | **~30s** |

### Performance Red Flags

⚠️ **Watch for:**
- Individual test > 30s (should timeout or complete faster)
- Total runtime > 2 minutes (something is wrong)
- Log messages "Still waiting to acquire lock..." repeatedly
- CPU usage stuck at 100% on one core (potential deadlock)

## Integration with CI/CD

### GitHub Actions Example

```yaml
name: Test Cache Locks

on: [push, pull_request]

jobs:
  test-locks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      
      - name: Set up Python
        uses: actions/setup-python@v2
        with:
          python-version: '3.10'
      
      - name: Install dependencies
        run: |
          pip install -e .
          pip install pytest pytest-timeout
      
      - name: Run cache lock tests
        run: |
          chmod +x run_cache_lock_tests.sh
          ./run_cache_lock_tests.sh
        timeout-minutes: 5
```

### Local Pre-commit

```bash
# .git/hooks/pre-commit
#!/bin/bash
echo "Running cache lock tests..."
./run_cache_lock_tests.sh --pytest-only
if [ $? -ne 0 ]; then
    echo "Tests failed! Commit aborted."
    exit 1
fi
```

## Manual Verification

After automated tests pass, verify manually:

### 1. Check Lock File Names

```bash
# Run a test
python test_multiprocess_vllm_simulation.py

# Check lock directory (during or after test)
ls -la /tmp/tmp*/torch_compile_cache/*/.locks/

# Should see readable names like:
# vllm_compile_cache.py.lock
# computation_graph.py.lock
# artifact_shape_0_subgraph_0.lock
```

### 2. Inspect Cache Structure

```bash
# After running simulation
tree /tmp/tmp*/torch_compile_cache/ -L 4

# Should see:
# cache_root/
#   .locks/           ← Lock files here
#   rank_0_0/
#     backbone/
#       vllm_compile_cache.py
#       computation_graph.py
#       artifact_*/
```

### 3. Test with Real vLLM

```bash
# Enable torch.compile
export VLLM_USE_TORCH_COMPILE=1

# Run a simple vLLM workload
python examples/offline_inference.py

# Check cache was created
ls -la ~/.cache/vllm/torch_compile_cache/
```

## Checklist for Complete Testing

Before considering testing complete:

- [ ] All pytest tests pass
- [ ] Multi-process simulation passes
- [ ] Stress tests pass (optional but recommended)
- [ ] No linter errors
- [ ] Lock files have readable names (verified manually)
- [ ] Cache directory structure correct
- [ ] No timeouts or hangs
- [ ] No race conditions detected
- [ ] Tested on target platform/filesystem
- [ ] Integration with real vLLM works

## Next Steps After Testing

1. **Document changes** in CHANGELOG or release notes
2. **Update deployment docs** if needed
3. **Monitor in production** for any issues
4. **Benchmark performance** to ensure no regression
5. **Share test results** with team

## Getting Help

If tests fail and you can't figure out why:

1. **Check logs:** Run with `-v -s --tb=long`
2. **Review guides:** See `MULTIPROCESS_TESTING_GUIDE.md`
3. **Run individual tests:** Isolate the failing test
4. **Check filesystem:** Try different temp directory
5. **Verify installation:** `pip install -e . --no-build-isolation`

## Summary

The testing suite provides comprehensive coverage:

- ✅ **Unit tests:** Individual functions work correctly
- ✅ **Integration tests:** Components work together
- ✅ **Multi-threaded tests:** Thread safety verified
- ✅ **Multi-process tests:** Process safety verified
- ✅ **Stress tests:** Performance under load
- ✅ **Realistic scenarios:** Actual vLLM use cases

Run `./run_cache_lock_tests.sh` and look for:
```
🎉 ALL TESTS PASSED! 🎉
```

That's your signal that everything is working correctly!

