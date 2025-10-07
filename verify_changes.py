#!/usr/bin/env python3
"""
Quick verification script for the cache lock cleanup changes.
This checks that everything imports correctly and basic usage works.
"""

import sys
from pathlib import Path

print("=" * 60)
print("Verifying Cache Lock Cleanup Changes")
print("=" * 60)

# Test 1: Import the module
print("\n1. Testing imports...")
try:
    from vllm.compilation._cache_locks import (
        WeakFileLock,
        get_lock_path,
        locked_directory_creation,
    )
    print("   ✓ All functions imported successfully")
except ImportError as e:
    print(f"   ✗ Import failed: {e}")
    sys.exit(1)

# Test 2: Check that the functions exist and are callable
print("\n2. Testing function signatures...")
try:
    assert callable(WeakFileLock), "WeakFileLock should be callable"
    assert callable(get_lock_path), "get_lock_path should be callable"
    assert callable(locked_directory_creation), "locked_directory_creation should be callable"
    print("   ✓ All functions are callable")
except AssertionError as e:
    print(f"   ✗ {e}")
    sys.exit(1)

# Test 3: Verify no hashing in the implementation
print("\n3. Verifying no hashing mechanism...")
try:
    import inspect
    source = inspect.getsource(get_lock_path)
    assert "hashlib" not in source, "get_lock_path should not use hashlib"
    assert "md5" not in source, "get_lock_path should not use md5"
    assert "replace" in source, "get_lock_path should use string replacement"
    print("   ✓ Hashing mechanism removed, using sanitization")
except Exception as e:
    print(f"   ✗ {e}")
    sys.exit(1)

# Test 4: Basic functionality test
print("\n4. Testing basic functionality...")
try:
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        base_dir = Path(tmpdir)
        
        # Test get_lock_path
        lock_path = get_lock_path(base_dir, "test_file.py")
        assert lock_path.name == "test_file.py.lock", f"Expected test_file.py.lock, got {lock_path.name}"
        assert lock_path.parent.name == ".locks", "Lock should be in .locks directory"
        
        # Test with problematic characters
        lock_path = get_lock_path(base_dir, "path/to/file")
        assert "/" not in lock_path.name, "Path separator not sanitized"
        
        # Test locked_directory_creation
        test_dir = base_dir / "test_dir"
        with locked_directory_creation(test_dir) as created:
            assert created.exists(), "Directory should be created"
            assert created == test_dir, "Should return correct path"
        
        print("   ✓ Basic functionality works correctly")
except Exception as e:
    print(f"   ✗ {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Test 5: Check that the new imports work in the other modules
print("\n5. Verifying integration with other modules...")
try:
    from vllm.compilation import backends
    from vllm.compilation import compiler_interface
    print("   ✓ Other compilation modules import successfully")
except ImportError as e:
    print(f"   ✗ Import failed: {e}")
    sys.exit(1)

# Summary
print("\n" + "=" * 60)
print("✅ ALL VERIFICATIONS PASSED!")
print("=" * 60)
print("\nSummary of Changes:")
print("  • Removed MD5 hashing from lock file naming")
print("  • Added sanitization for special characters")
print("  • Created get_lock_path() helper function")
print("  • Created locked_directory_creation() helper function")
print("  • Centralized lock management logic")
print("  • Lock files now have readable names (e.g., 'vllm_compile_cache.py.lock')")
print("\nYou can now run the full test suite with:")
print("  uv run pytest tests/compilation/ -v")
print("or:")
print("  python -m pytest tests/compilation/ -v")

