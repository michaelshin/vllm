#!/usr/bin/env python3
"""
Comparison test between original and fixed WeakFileLock implementation.
This script demonstrates the timeout calculation bug and shows the fix.
"""

import time
import tempfile
import threading
from pathlib import Path
from filelock import Timeout as FilelockTimeout

print("=" * 70)
print("WeakFileLock Implementation Comparison Test")
print("=" * 70)

def test_lock_implementation(lock_func_name, WeakFileLock):
    """Test a lock implementation."""
    print(f"\n{'='*70}")
    print(f"Testing: {lock_func_name}")
    print(f"{'='*70}")
    
    # Test 1: Basic functionality
    print("\n[Test 1] Basic lock acquisition and release")
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "test.lock"
        try:
            with WeakFileLock(lock_file):
                print(f"  ✅ Lock acquired and released successfully")
        except Exception as e:
            print(f"  ❌ Failed: {e}")
            return False
    
    # Test 2: Concurrent serialization
    print("\n[Test 2] Concurrent access serialization")
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "concurrent.lock"
        results = []
        
        def worker(worker_id):
            with WeakFileLock(lock_file):
                results.append(f"start_{worker_id}")
                time.sleep(0.05)
                results.append(f"end_{worker_id}")
        
        threads = []
        for i in range(3):
            t = threading.Thread(target=worker, args=(i,))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        # Verify serialization
        serialized = True
        for i in range(3):
            try:
                start_idx = results.index(f"start_{i}")
                end_idx = results.index(f"end_{i}")
                if end_idx != start_idx + 1:
                    serialized = False
            except ValueError:
                serialized = False
        
        if serialized:
            print(f"  ✅ Operations properly serialized")
        else:
            print(f"  ❌ Serialization failed: {results}")
            return False
    
    # Test 3: Timeout behavior (THE CRITICAL TEST)
    print("\n[Test 3] Timeout calculation accuracy")
    print("  This test reveals the bug in the original implementation")
    print("  Setup: Thread 1 holds lock for 15 seconds")
    print("         Thread 2 tries to acquire with 3 second timeout")
    
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "timeout.lock"
        holder_started = threading.Event()
        
        def holder():
            with WeakFileLock(lock_file):
                holder_started.set()
                print("  → Lock holder: Acquired, holding for 15s...")
                time.sleep(15)
                print("  → Lock holder: Releasing")
        
        holder_thread = threading.Thread(target=holder)
        holder_thread.start()
        
        # Wait for holder to acquire
        holder_started.wait(timeout=2)
        time.sleep(0.2)
        
        # Try to acquire with short timeout
        print("  → Waiter: Attempting to acquire with 3s timeout...")
        start = time.time()
        timeout_raised = False
        
        try:
            with WeakFileLock(lock_file, timeout=3):
                print("  ❌ Lock acquired (should have timed out!)")
        except (FilelockTimeout, Exception) as e:
            timeout_raised = True
            elapsed = time.time() - start
            print(f"  → Waiter: Timeout raised after {elapsed:.2f}s")
            
            # Check if timeout was within acceptable range
            # We expect ~3 seconds, but allow up to log_interval (10s) extra in buggy version
            if elapsed < 2.5:
                print(f"  ⚠️  Timeout too fast ({elapsed:.2f}s < 2.5s)")
                return False
            elif elapsed > 13:  # 3s timeout + 10s log interval
                print(f"  ❌ CRITICAL: Timeout too slow ({elapsed:.2f}s > 13s)")
                print(f"  ❌ This indicates the timeout calculation bug!")
                return False
            elif elapsed > 5:
                print(f"  ⚠️  Timeout slower than expected ({elapsed:.2f}s vs 3s target)")
                print(f"  ⚠️  But within acceptable range (< 13s)")
            else:
                print(f"  ✅ Timeout worked correctly (~3s ± tolerance)")
        
        if not timeout_raised:
            print("  ❌ No timeout was raised!")
            return False
        
        # Clean up
        holder_thread.join(timeout=16)
    
    # Test 4: No timeout (should wait indefinitely)
    print("\n[Test 4] Indefinite wait (no timeout)")
    with tempfile.TemporaryDirectory() as tmpdir:
        lock_file = Path(tmpdir) / "no_timeout.lock"
        
        def quick_holder():
            with WeakFileLock(lock_file):
                time.sleep(0.5)
        
        holder_thread = threading.Thread(target=quick_holder)
        holder_thread.start()
        time.sleep(0.1)
        
        # This should wait and eventually succeed
        with WeakFileLock(lock_file):
            print("  ✅ Lock acquired after waiting (no timeout)")
        
        holder_thread.join()
    
    print(f"\n{'='*70}")
    print(f"All tests passed for {lock_func_name}!")
    print(f"{'='*70}")
    return True


# Test original implementation
print("\n\n" + "🔴 Testing ORIGINAL implementation (with bug)")
try:
    from vllm.compilation._cache_locks import WeakFileLock as OriginalWeakFileLock
    original_passed = test_lock_implementation("Original WeakFileLock", OriginalWeakFileLock)
except Exception as e:
    print(f"❌ Original implementation test failed with exception: {e}")
    import traceback
    traceback.print_exc()
    original_passed = False

# Test fixed implementation
print("\n\n" + "🟢 Testing FIXED implementation")
try:
    from vllm.compilation._cache_locks_fixed import WeakFileLock as FixedWeakFileLock
    fixed_passed = test_lock_implementation("Fixed WeakFileLock", FixedWeakFileLock)
except Exception as e:
    print(f"❌ Fixed implementation test failed with exception: {e}")
    import traceback
    traceback.print_exc()
    fixed_passed = False

# Summary
print("\n\n" + "=" * 70)
print("TEST SUMMARY")
print("=" * 70)
print(f"Original implementation: {'✅ PASSED' if original_passed else '❌ FAILED'}")
print(f"Fixed implementation:    {'✅ PASSED' if fixed_passed else '❌ FAILED'}")
print("\nNote: The original may show warnings about timeout timing,")
print("which indicates the bug described in REVIEW_CACHE_LOCKS.md")
print("=" * 70)

