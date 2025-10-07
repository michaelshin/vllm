# Compilation Cache Lock Flow Diagram

## Overview of Lock Usage

```
┌─────────────────────────────────────────────────────────────────────┐
│                     vLLM Compilation Process                         │
└─────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
        ┌─────────────────────────────────────────┐
        │    CompilerManager.initialize_cache()    │
        └─────────────────────────────────────────┘
                     │                    │
                     ▼                    ▼
        ┌──────────────────┐   ┌──────────────────┐
        │  Load Cache File  │   │ Create Cache Dir │
        │  🔒 LOCKED        │   │  🔒 LOCKED       │
        └──────────────────┘   └──────────────────┘
                │                         │
                └─────────┬───────────────┘
                          ▼
        ┌─────────────────────────────────────────┐
        │     VllmBackend.initialize_cache()       │
        └─────────────────────────────────────────┘
                          │
                 ┌────────┴────────┐
                 ▼                 ▼
    ┌──────────────────┐  ┌──────────────────┐
    │ Create Cache Dir │  │ Create Local Dir │
    │  🔒 LOCKED       │  │  🔒 LOCKED       │
    └──────────────────┘  └──────────────────┘
                          │
                          ▼
        ┌─────────────────────────────────────────┐
        │   InductorAdaptor.initialize_cache()     │
        └─────────────────────────────────────────┘
                          │
                 ┌────────┴────────┐
                 ▼                 ▼
    ┌──────────────────┐  ┌──────────────────┐
    │  Inductor Cache  │  │   Triton Cache   │
    │  🔒 LOCKED       │  │   🔒 LOCKED      │
    └──────────────────┘  └──────────────────┘
                          │
                          ▼
        ┌─────────────────────────────────────────┐
        │        Compilation Happens...            │
        └─────────────────────────────────────────┘
                          │
                 ┌────────┴────────┐
                 ▼                 ▼
    ┌──────────────────┐  ┌──────────────────┐
    │  Save Artifact   │  │  Save Cache File │
    │  🔒 LOCKED       │  │  🔒 LOCKED       │
    └──────────────────┘  └──────────────────┘
                          │
                          ▼
    ┌──────────────────────────────────────────────┐
    │  Load Artifact (when cached)                 │
    │  ⚠️  NOT LOCKED (should be!)                │
    └──────────────────────────────────────────────┘
```

---

## Lock File Structure

```
cache_dir/
├── .locks/                               # Lock files directory
│   ├── vllm_compile_cache.py.lock       # 🔒 Cache file operations
│   ├── dir_creation_abc123.lock         # 🔒 Directory creation
│   ├── dir_creation_def456.lock         # 🔒 Another directory
│   ├── artifact_graph_hash_xyz.lock     # 🔒 Artifact saving
│   └── computation_graph.py.lock        # 🔒 Graph file operations
├── vllm_compile_cache.py                # Compilation cache data
├── computation_graph.py                 # Graph representation
├── inductor_cache/                      # Inductor cache files
│   └── ...
├── triton_cache/                        # Triton cache files
│   └── ...
└── rank_0_0/                           # Per-rank cache
    └── ...
```

---

## Lock Types and Their Purpose

### 1. Cache File Lock
**Pattern:** `vllm_compile_cache.py.lock`
```python
locks_dir = os.path.join(cache_dir, ".locks")
lock_path = os.path.join(locks_dir, "vllm_compile_cache.py.lock")

with WeakFileLock(lock_path):
    # Safe to read/write cache file
    with open(cache_file, "w") as f:
        f.write(cache_data)
```

**Protects:** Read/write operations on `vllm_compile_cache.py`
**Used in:** `CompilerManager.initialize_cache()`, `CompilerManager.save_to_file()`

---

### 2. Directory Creation Lock
**Pattern:** `dir_creation_{hash}.lock`
```python
import hashlib
dir_hash = hashlib.md5(dir_path.encode()).hexdigest()[:10]
lock_path = os.path.join(locks_dir, f"dir_creation_{dir_hash}.lock")

with WeakFileLock(lock_path):
    os.makedirs(dir_path, exist_ok=True)
```

**Protects:** Directory creation to prevent race conditions
**Used in:** 
- `VllmBackend.initialize_cache()` (2 times)
- `InductorAdaptor.initialize_cache()` (2 times)

---

### 3. Artifact Storage Lock
**Pattern:** `artifact_{safe_key}.lock`
```python
safe_key = "".join(c for c in key if c.isalnum() or c in "._-")[:100]
lock_path = os.path.join(locks_dir, f"artifact_{safe_key}.lock")

with WeakFileLock(lock_path):
    compiled_graph.save(path=path, format="unpacked")
```

**Protects:** Saving compiled artifacts to disk
**Used in:** `InductorStandaloneAdaptor.compile()`
**⚠️ Should also be used in:** `InductorStandaloneAdaptor.load()`

---

## Concurrent Process Timeline

```
Process A                      Process B                      Lock Status
════════════════════════════════════════════════════════════════════════

[Start]
   │
   ├─ Try acquire lock ─────────────────────────────────────► 🔒 A holds lock
   │
   ├─ Write cache file
   │
   │                           [Start]
   │                              │
   │                              ├─ Try acquire lock ──────► 🕐 B waits...
   │
   ├─ Write complete              │
   │                              │
   ├─ Release lock ───────────────┼─────────────────────────► 🔓 Lock free
   │                              │
   │                              ├─ Acquire lock ──────────► 🔒 B holds lock
   │                              │
   │                              ├─ Write cache file
   │                              │
   │                              ├─ Write complete
   │                              │
   │                              ├─ Release lock ──────────► 🔓 Lock free
   │                              │
[End]                          [End]
```

---

## WeakFileLock Internal Flow

```
┌─────────────────────────────────────────────────────────────┐
│              WeakFileLock Context Manager                    │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
                  ┌──────────────┐
                  │ Start Timer  │
                  └──────────────┘
                          │
              ┌───────────▼───────────┐
              │  Check if timeout     │ ◄─────────┐
              │     exceeded?         │           │
              └───────────┬───────────┘           │
                          │                       │
                   ┌──────┴──────┐                │
                   │             │                │
                  No            Yes               │
                   │             │                │
                   ▼             ▼                │
        ┌──────────────┐  ┌──────────┐           │
        │ Try acquire  │  │  Raise   │           │
        │ lock with    │  │ Timeout  │           │
        │ remaining    │  │ Exception│           │
        │ time         │  └──────────┘           │
        └──────┬───────┘                         │
               │                                 │
      ┌────────┴────────┐                        │
      │                 │                        │
  Success          Timeout                       │
      │            (10s)                         │
      │                 │                        │
      ▼                 ▼                        │
  ┌────────┐      ┌──────────┐                  │
  │ LOCKED │      │   Log    │                  │
  │  ✓     │      │ Progress │                  │
  └────────┘      └──────┬───┘                  │
      │                  │                       │
      │                  └───────────────────────┘
      │                     (loop back)
      ▼
  ┌────────────────────┐
  │  Execute Critical  │
  │     Section        │
  └────────────────────┘
      │
      ▼
  ┌────────────────────┐
  │  Release Lock      │
  │  (even if error)   │
  └────────────────────┘
```

---

## Bug: Timeout Calculation Issue

### Current Implementation (BUGGY) ❌

```python
while True:
    elapsed_time = time.time() - start_time
    if timeout is not None and elapsed_time >= timeout:
        raise Timeout(str(lock_file))
    
    # BUG: This can be negative!
    lock.acquire(timeout=min(log_interval, timeout - elapsed_time) 
                 if timeout else log_interval)
```

**Problem Scenario:**
```
Time  0s: Start, timeout=5s
Time  4s: elapsed=4s, acquire with timeout=min(10, 5-4)=1s ✓
Time  5s: Timeout in acquire, log progress
Time  5s: elapsed=5s >= 5s timeout ✓ SHOULD RAISE
Time  5s: But continues to acquire(timeout=min(10, 5-5)=0) ❌
Time  5s: acquire(0) might fail immediately or wait...
```

### Fixed Implementation ✅

```python
while True:
    elapsed_time = time.time() - start_time
    
    if timeout is not None and elapsed_time >= timeout:
        raise Timeout(str(lock_file))
    
    # Calculate remaining time safely
    if timeout is not None:
        remaining_time = timeout - elapsed_time
        if remaining_time <= 0:  # Double check
            raise Timeout(str(lock_file))
        acquire_timeout = min(log_interval, remaining_time)
    else:
        acquire_timeout = log_interval
    
    lock.acquire(timeout=acquire_timeout)  # Always positive!
```

---

## Missing Lock: Artifact Loading

### Current (VULNERABLE) ⚠️

```python
def load(self, handle, ...):
    path = handle[1]
    # NO LOCK!
    compiled = torch._inductor.CompiledArtifact.load(path=path)
    return compiled
```

**Race Condition:**
```
Process A                      Process B
═══════════════════════════════════════════════════════

Compile graph...
   │
   ├─ Acquire lock
   ├─ Start saving artifact ──────────┐
   │    - Write file 1/10             │
   │    - Write file 2/10             │
   │                                  │        Load cached graph...
   │                                  │            │
   │    - Write file 3/10             │            ├─ Try load artifact
   │                                  │            │    (NO LOCK!)
   │    - Write file 4/10             │            │
   │                                  │            ├─ Reads partial data
   │                                  │            │    ❌ CORRUPTION!
   │    - Write file 5/10             │            │
   │    ...                           │            └─ [Crash or wrong result]
   │    - Write file 10/10            │
   ├─ Release lock ───────────────────┘
   │
```

### Fixed (SAFE) ✅

```python
def load(self, handle, ...):
    path = handle[1]
    
    # Add lock!
    locks_dir = os.path.join(self.cache_dir, ".locks")
    safe_key = os.path.basename(path)
    lock_path = os.path.join(locks_dir, f"artifact_{safe_key}.lock")
    
    with WeakFileLock(lock_path):
        compiled = torch._inductor.CompiledArtifact.load(path=path)
    
    return compiled
```

---

## Summary

### ✅ Locks Correctly Placed
1. Cache file read/write
2. Directory creation (4 places)
3. Artifact saving
4. Graph file operations

### 🔴 Critical Issues
1. Timeout calculation bug (line 63)
2. Missing lock on artifact loading

### ⚠️ Recommendations
1. Fix timeout calculation
2. Add artifact loading lock
3. Consider default timeouts
4. Add telemetry for contention

---

**Visual Key:**
- 🔒 = Locked operation
- 🔓 = Lock released
- 🕐 = Waiting for lock
- ✅ = Correct implementation
- ❌ = Bug/issue
- ⚠️ = Warning/missing


