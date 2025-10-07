#!/usr/bin/env python3
"""
Script to test and demonstrate the cache lock bug and fix.
This shows the timeout calculation issue in the current implementation.
"""

import time
import tempfile
from pathlib import Path

print("Testing cache lock implementation...")
print("=" * 60)

# Test 1: Import and basic functionality
print("\n1. Testing basic import and functionality...")
try:
    from vllm.compilation._cache_locks import WeakFileLock
    print("   ✅ Successfully imported WeakFileLock")
except ImportError as e:
    print(f"   ❌ Import failed: {e}")
    exit(1)

# Test 2: Basic lock acquisition and release
print("\n2. Testing basic lock acquisition...")
with tempfile.TemporaryDirectory() as tmpdir:
    lock_file = Path(tmpdir) / "test.lock"
    try:
        with WeakFileLock(lock_file):
            print(f"   ✅ Lock acquired: {lock_file}")
            assert lock_file.exists()
        print("   ✅ Lock released successfully")
    except Exception as e:
        print(f"   ❌ Failed: {e}")

# Test 3: Timeout behavior (this will reveal the bug)
print("\n3. Testing timeout behavior...")
print("   Setting up a scenario where timeout expires during wait...")

with tempfile.TemporaryDirectory() as tmpdir:
    lock_file = Path(tmpdir) / "timeout_test.lock"
    
    # First, acquire the lock in a way that blocks
    import threading
    from filelock import Timeout as FilelockTimeout
    
    lock_holder_released = False
    
    def hold_lock_for_duration(duration):
        global lock_holder_released
        with WeakFileLock(lock_file):
            print(f"   → Lock holder: Acquired lock, holding for {duration}s")
            time.sleep(duration)
            lock_holder_released = True
            print(f"   → Lock holder: Releasing lock")
    
    # Start a thread that holds the lock for 5 seconds
    holder_thread = threading.Thread(target=hold_lock_for_duration, args=(5,))
    holder_thread.start()
    
    # Wait a bit to ensure the first thread has the lock
    time.sleep(0.5)
    
    # Try to acquire with a 2 second timeout (should fail)
    print("   → Waiter: Trying to acquire lock with 2s timeout...")
    start = time.time()
    try:
        with WeakFileLock(lock_file, timeout=2):
            print("   ❌ Lock acquired (should have timed out!)")
    except (FilelockTimeout, Exception) as e:
        elapsed = time.time() - start
        print(f"   → Waiter: Timeout raised after {elapsed:.1f}s")
        if elapsed > 3:
            print(f"   ⚠️  WARNING: Timeout took longer than expected!")
            print(f"   ⚠️  Expected ~2s, got {elapsed:.1f}s")
            print("   ⚠️  This suggests the timeout calculation bug!")
        else:
            print(f"   ✅ Timeout worked correctly ({elapsed:.1f}s ≈ 2s)")
    
    holder_thread.join()

# Test 4: Concurrent access
print("\n4. Testing concurrent access serialization...")
with tempfile.TemporaryDirectory() as tmpdir:
    lock_file = Path(tmpdir) / "concurrent.lock"
    results = []
    
    def worker(worker_id):
        with WeakFileLock(lock_file):
            results.append(f"start_{worker_id}")
            time.sleep(0.1)
            results.append(f"end_{worker_id}")
    
    threads = []
    for i in range(3):
        t = threading.Thread(target=worker, args=(i,))
        threads.append(t)
        t.start()
    
    for t in threads:
        t.join()
    
    # Check serialization
    all_serialized = True
    for i in range(3):
        start_idx = results.index(f"start_{i}")
        end_idx = results.index(f"end_{i}")
        if end_idx != start_idx + 1:
            all_serialized = False
            break
    
    if all_serialized:
        print("   ✅ All operations were properly serialized")
    else:
        print("   ❌ Operations were NOT serialized correctly")
        print(f"   Results: {results}")

print("\n" + "=" * 60)
print("Testing complete!")
print("\nRecommendation: Fix the timeout calculation in _cache_locks.py")
print("See REVIEW_CACHE_LOCKS.md for detailed fix.")

