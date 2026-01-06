# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project
"""
Unit tests for lazy KV connector initialization.

This tests the lazy_init feature that allows deferring NIXL/UCX socket
binding until after checkpoint/restore, when the container may have
a new IP address.
"""

import pytest

from vllm.config.kv_transfer import KVTransferConfig
from vllm.distributed.kv_transfer.kv_transfer_state import (
    KVTransferState,
    ensure_kv_transfer_initialized,
    ensure_kv_transfer_shutdown,
    get_kv_transfer_state,
    has_kv_transfer_group,
    initialize_deferred_connector,
    is_kv_transfer_deferred,
)


class MockVllmConfig:
    """Mock VllmConfig for testing."""

    def __init__(self, kv_transfer_config=None):
        self.kv_transfer_config = kv_transfer_config


class TestKVTransferLazyInit:
    """Tests for lazy KV connector initialization."""

    def setup_method(self):
        """Reset state before each test."""
        ensure_kv_transfer_shutdown()

    def teardown_method(self):
        """Clean up after each test."""
        ensure_kv_transfer_shutdown()

    def test_lazy_init_field_default(self):
        """Test that lazy_init defaults to False."""
        config = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
        )
        assert config.lazy_init is False

    def test_lazy_init_field_enabled(self):
        """Test that lazy_init can be explicitly set to True."""
        config = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=True,
        )
        assert config.lazy_init is True

    def test_initial_state_is_uninitialized(self):
        """Test that initial state is UNINITIALIZED."""
        assert get_kv_transfer_state() == KVTransferState.UNINITIALIZED
        assert not has_kv_transfer_group()
        assert not is_kv_transfer_deferred()

    def test_no_config_does_nothing(self):
        """Test that ensure_kv_transfer_initialized does nothing with no config."""
        vllm_config = MockVllmConfig(kv_transfer_config=None)
        ensure_kv_transfer_initialized(vllm_config)
        assert get_kv_transfer_state() == KVTransferState.UNINITIALIZED

    def test_lazy_init_defers_initialization(self):
        """Test that lazy_init=True defers connector creation."""
        kv_config = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=True,
        )
        vllm_config = MockVllmConfig(kv_transfer_config=kv_config)

        ensure_kv_transfer_initialized(vllm_config)

        # Should be in DEFERRED state, not READY
        assert get_kv_transfer_state() == KVTransferState.DEFERRED
        assert is_kv_transfer_deferred()
        assert not has_kv_transfer_group()  # Connector not created yet

    def test_initialize_deferred_requires_deferred_state(self):
        """Test that initialize_deferred_connector fails if not in DEFERRED state."""
        # In UNINITIALIZED state
        with pytest.raises(RuntimeError, match="Cannot initialize deferred connector"):
            initialize_deferred_connector()

    def test_shutdown_resets_all_state(self):
        """Test that shutdown resets to UNINITIALIZED state."""
        kv_config = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=True,
        )
        vllm_config = MockVllmConfig(kv_transfer_config=kv_config)

        ensure_kv_transfer_initialized(vllm_config)
        assert get_kv_transfer_state() == KVTransferState.DEFERRED

        ensure_kv_transfer_shutdown()
        assert get_kv_transfer_state() == KVTransferState.UNINITIALIZED
        assert not is_kv_transfer_deferred()

    def test_deferred_state_does_not_re_defer(self):
        """
        Test that calling ensure_kv_transfer_initialized again
        doesn't change DEFERRED state.
        """
        kv_config = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=True,
        )
        vllm_config = MockVllmConfig(kv_transfer_config=kv_config)

        ensure_kv_transfer_initialized(vllm_config)
        assert get_kv_transfer_state() == KVTransferState.DEFERRED

        # Calling again should not change state
        ensure_kv_transfer_initialized(vllm_config)
        assert get_kv_transfer_state() == KVTransferState.DEFERRED


class TestKVTransferConfigLazyInit:
    """Tests for KVTransferConfig lazy_init field."""

    def test_config_with_lazy_init_true(self):
        """Test creating config with lazy_init=True."""
        config = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=True,
        )
        assert config.kv_connector == "NixlConnector"
        assert config.kv_role == "kv_both"
        assert config.lazy_init is True

    def test_config_lazy_init_does_not_affect_hash(self):
        """Test that lazy_init doesn't affect the computation graph hash."""
        config1 = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=False,
        )
        config2 = KVTransferConfig(
            kv_connector="NixlConnector",
            kv_role="kv_both",
            lazy_init=True,
        )
        # Both should have the same hash since lazy_init doesn't affect
        # the computation graph
        assert config1.compute_hash() == config2.compute_hash()
