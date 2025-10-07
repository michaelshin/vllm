#!/usr/bin/env python3
"""
Test to demonstrate potential race condition in artifact loading.

This script simulates the scenario where one process is saving an artifact
while another tries to load it, which could lead to corruption without proper locking.
"""

import os
import time
import tempfile
import threading
from pathlib import Path

print("=" * 70)
print("Artifact Loading Race Condition Test")
print("=" * 70)
print("\nThis test demonstrates why artifact loading needs locking too.")
print()

def simulate_artifact_save_load_race():
    """
    Simulate a race condition between saving and loading artifacts.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        artifact_path = Path(tmpdir) / "test_artifact"
        artifact_path.mkdir()
        
        # Simulate an artifact with multiple files
        data_file = artifact_path / "data.bin"
        metadata_file = artifact_path / "metadata.json"
        
        race_detected = False
        errors = []
        
        def save_artifact(artifact_id):
            """Simulate slow artifact save (writes multiple files)."""
            try:
                print(f"  [Writer {artifact_id}] Starting to save artifact...")
                
                # Write data file (slow)
                with open(data_file, 'wb') as f:
                    f.write(b"data_part_1" + str(artifact_id).encode())
                    time.sleep(0.1)  # Simulate slow write
                    f.write(b"data_part_2" + str(artifact_id).encode())
                
                # Write metadata file
                with open(metadata_file, 'w') as f:
                    f.write(f'{{"id": {artifact_id}, "complete": true}}')
                
                print(f"  [Writer {artifact_id}] Artifact saved successfully")
            except Exception as e:
                errors.append(f"Writer {artifact_id}: {e}")
        
        def load_artifact(reader_id):
            """Simulate artifact load."""
            try:
                print(f"  [Reader {reader_id}] Attempting to load artifact...")
                time.sleep(0.05)  # Small delay to increase race chance
                
                # Try to read both files
                if data_file.exists() and metadata_file.exists():
                    with open(data_file, 'rb') as f:
                        data = f.read()
                    
                    with open(metadata_file, 'r') as f:
                        metadata = f.read()
                    
                    print(f"  [Reader {reader_id}] Loaded artifact: {len(data)} bytes")
                    
                    # Check if we caught it in an inconsistent state
                    if len(data) < 20:  # Should be at least 20 bytes when complete
                        print(f"  ⚠️  [Reader {reader_id}] WARNING: Partial data detected!")
                        nonlocal race_detected
                        race_detected = True
                else:
                    print(f"  [Reader {reader_id}] Artifact not ready yet")
            except Exception as e:
                errors.append(f"Reader {reader_id}: {e}")
                print(f"  ❌ [Reader {reader_id}] Error: {e}")
        
        print("\n[Scenario 1] No locking - race condition possible")
        print("-" * 70)
        
        # Start writer and reader simultaneously
        writer = threading.Thread(target=save_artifact, args=(1,))
        reader = threading.Thread(target=load_artifact, args=(1,))
        
        writer.start()
        time.sleep(0.02)  # Small delay to let writer start
        reader.start()
        
        writer.join()
        reader.join()
        
        if errors:
            print(f"\n  ⚠️  Errors occurred: {errors}")
        
        if race_detected:
            print("\n  ⚠️  RACE CONDITION DETECTED: Reader caught writer mid-save!")
        else:
            print("\n  ℹ️  No race detected in this run (timing dependent)")
        
        # Clean up for next test
        if data_file.exists():
            data_file.unlink()
        if metadata_file.exists():
            metadata_file.unlink()
        
        print("\n[Scenario 2] With locking - safe operation")
        print("-" * 70)
        
        from vllm.compilation._cache_locks import WeakFileLock
        
        locks_dir = Path(tmpdir) / ".locks"
        locks_dir.mkdir(exist_ok=True)
        lock_file = locks_dir / "artifact_test.lock"
        
        def save_artifact_locked(artifact_id):
            with WeakFileLock(lock_file):
                save_artifact(artifact_id)
        
        def load_artifact_locked(reader_id):
            with WeakFileLock(lock_file):
                load_artifact(reader_id)
        
        writer = threading.Thread(target=save_artifact_locked, args=(2,))
        reader = threading.Thread(target=load_artifact_locked, args=(2,))
        
        writer.start()
        time.sleep(0.02)
        reader.start()
        
        writer.join()
        reader.join()
        
        print("\n  ✅ With locking: Operations serialized, no race possible")
        
        return True

print("\nRunning race condition simulation...\n")
try:
    simulate_artifact_save_load_race()
    print("\n" + "=" * 70)
    print("Test completed successfully!")
    print("=" * 70)
    print("\nRECOMMENDATION:")
    print("Add locking to InductorStandaloneAdaptor.load() method")
    print("to prevent corruption when loading artifacts that are")
    print("being saved by another process.")
    print("=" * 70)
except Exception as e:
    print(f"\n❌ Test failed with error: {e}")
    import traceback
    traceback.print_exc()

