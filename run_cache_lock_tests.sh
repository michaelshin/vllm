#!/bin/bash
# Script to run all cache lock tests for vLLM

set -e  # Exit on error

echo "=================================================================="
echo "vLLM Cache Lock Test Suite"
echo "=================================================================="
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Track results
TESTS_PASSED=0
TESTS_FAILED=0

run_test() {
    local test_name="$1"
    local test_cmd="$2"
    
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "Running: $test_name"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    
    if eval "$test_cmd"; then
        echo ""
        echo -e "${GREEN}✅ PASSED: $test_name${NC}"
        TESTS_PASSED=$((TESTS_PASSED + 1))
    else
        echo ""
        echo -e "${RED}❌ FAILED: $test_name${NC}"
        TESTS_FAILED=$((TESTS_FAILED + 1))
    fi
    echo ""
}

# Parse arguments
RUN_SLOW=false
RUN_STANDALONE=true
RUN_PYTEST=true

while [[ $# -gt 0 ]]; do
    case $1 in
        --slow)
            RUN_SLOW=true
            shift
            ;;
        --pytest-only)
            RUN_STANDALONE=false
            shift
            ;;
        --standalone-only)
            RUN_PYTEST=false
            shift
            ;;
        --help)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --slow            Include slow/stress tests"
            echo "  --pytest-only     Only run pytest tests"
            echo "  --standalone-only Only run standalone simulations"
            echo "  --help            Show this help message"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

echo "Test Configuration:"
echo "  • Slow tests: $([ "$RUN_SLOW" = true ] && echo "enabled" || echo "disabled")"
echo "  • Standalone: $([ "$RUN_STANDALONE" = true ] && echo "enabled" || echo "disabled")"
echo "  • Pytest: $([ "$RUN_PYTEST" = true ] && echo "enabled" || echo "disabled")"
echo ""

# Standalone tests
if [ "$RUN_STANDALONE" = true ]; then
    run_test \
        "Multi-Process vLLM Simulation" \
        "python test_multiprocess_vllm_simulation.py"
fi

# Pytest tests
if [ "$RUN_PYTEST" = true ]; then
    run_test \
        "Basic Cache Lock Tests" \
        "python -m pytest tests/compilation/test_cache_locks.py -v --tb=short"
    
    run_test \
        "Cache Lock Helper Tests" \
        "python -m pytest tests/compilation/test_cache_lock_helpers.py -v --tb=short"
    
    run_test \
        "Multi-Process Cache Lock Tests" \
        "python -m pytest tests/compilation/test_multiprocess_cache_locks.py -v --tb=short"
    
    if [ "$RUN_SLOW" = true ]; then
        run_test \
            "Stress Tests (slow)" \
            "python -m pytest tests/compilation/test_multiprocess_cache_locks.py::TestMultiprocessStress -v --tb=short"
    fi
fi

# Summary
echo "=================================================================="
echo "Test Summary"
echo "=================================================================="
echo ""
TOTAL_TESTS=$((TESTS_PASSED + TESTS_FAILED))
echo "Total tests run: $TOTAL_TESTS"
echo -e "${GREEN}Passed: $TESTS_PASSED${NC}"
if [ $TESTS_FAILED -gt 0 ]; then
    echo -e "${RED}Failed: $TESTS_FAILED${NC}"
else
    echo -e "${GREEN}Failed: $TESTS_FAILED${NC}"
fi
echo ""

if [ $TESTS_FAILED -eq 0 ]; then
    echo "=================================================================="
    echo -e "${GREEN}🎉 ALL TESTS PASSED! 🎉${NC}"
    echo "=================================================================="
    echo ""
    echo "Your cache lock implementation is working correctly!"
    echo ""
    echo "Summary of verified functionality:"
    echo "  ✅ Single-process lock operations"
    echo "  ✅ Multi-threaded lock coordination"
    echo "  ✅ Multi-process lock serialization"
    echo "  ✅ Concurrent directory creation"
    echo "  ✅ Concurrent file read/write operations"
    echo "  ✅ Lock file naming without hashing"
    echo "  ✅ Helper function convenience"
    echo "  ✅ Real vLLM compilation scenarios"
    echo ""
    exit 0
else
    echo "=================================================================="
    echo -e "${RED}⚠️  SOME TESTS FAILED ⚠️${NC}"
    echo "=================================================================="
    echo ""
    echo "Please review the test output above for details."
    echo ""
    echo "Common issues:"
    echo "  • Import errors: Make sure vllm is installed (pip install -e .)"
    echo "  • Timeout errors: May indicate deadlock or hung process"
    echo "  • Race conditions: Check lock implementation"
    echo "  • File system issues: Try different temp directory"
    echo ""
    echo "For detailed debugging:"
    echo "  python -m pytest tests/compilation/ -v -s --tb=long"
    echo ""
    exit 1
fi

