# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project
import logging
from enum import Enum
from typing import TYPE_CHECKING, Optional

from vllm.distributed.kv_transfer.kv_connector.base import KVConnectorBaseType
from vllm.distributed.kv_transfer.kv_connector.factory import KVConnectorFactory
from vllm.distributed.kv_transfer.kv_connector.v1 import (
    KVConnectorBase_V1,
    KVConnectorRole,
)

if TYPE_CHECKING:
    from vllm.config import VllmConfig
    from vllm.v1.kv_cache_interface import KVCacheConfig

logger = logging.getLogger(__name__)


class KVTransferState(Enum):
    """State machine for KV transfer initialization."""

    UNINITIALIZED = "uninitialized"
    DEFERRED = "deferred"  # Config registered but not initialized (lazy_init=True)
    READY = "ready"


_KV_CONNECTOR_AGENT: KVConnectorBaseType | None = None
_KV_TRANSFER_STATE: KVTransferState = KVTransferState.UNINITIALIZED
_DEFERRED_CONFIG: tuple["VllmConfig", Optional["KVCacheConfig"]] | None = None


def get_kv_transfer_group() -> KVConnectorBaseType:
    assert _KV_CONNECTOR_AGENT is not None, (
        "disaggregated KV cache transfer parallel group is not initialized"
    )
    return _KV_CONNECTOR_AGENT


def has_kv_transfer_group() -> bool:
    return _KV_CONNECTOR_AGENT is not None


def is_kv_transfer_deferred() -> bool:
    """Check if KV transfer initialization is deferred (lazy_init=True)."""
    return _KV_TRANSFER_STATE == KVTransferState.DEFERRED


def get_kv_transfer_state() -> KVTransferState:
    """Get the current KV transfer state."""
    return _KV_TRANSFER_STATE


def is_v1_kv_transfer_group(connector: KVConnectorBaseType | None = None) -> bool:
    """Check if the KV connector is the v1 connector.
    If the argument is None, it will check the global KV connector

    Args:
        connector: The KV connector to check. If None, it will check the
            global KV connector.

    Note:
        This function will no-longer be needed after the v1 KV connector
        becomes the default.
    """
    if connector is None:
        connector = _KV_CONNECTOR_AGENT

    if connector is None:
        return False

    return isinstance(connector, KVConnectorBase_V1)


def ensure_kv_transfer_initialized(
    vllm_config: "VllmConfig", kv_cache_config: Optional["KVCacheConfig"] = None
) -> None:
    """
    Initialize KV cache transfer parallel group.

    If lazy_init=True in the KVTransferConfig, initialization is deferred
    until initialize_deferred_connector() is explicitly called. This is
    useful for checkpoint/restore workflows where network bindings must
    happen after container restoration.
    """

    global _KV_CONNECTOR_AGENT, _KV_TRANSFER_STATE, _DEFERRED_CONFIG

    if vllm_config.kv_transfer_config is None:
        return

    # Already initialized or deferred
    if _KV_TRANSFER_STATE == KVTransferState.READY:
        return

    if not vllm_config.kv_transfer_config.is_kv_transfer_instance:
        return

    # Handle lazy initialization - defer if requested
    kv_config = vllm_config.kv_transfer_config
    if kv_config.lazy_init and _KV_TRANSFER_STATE == KVTransferState.UNINITIALIZED:
        _DEFERRED_CONFIG = (vllm_config, kv_cache_config)
        _KV_TRANSFER_STATE = KVTransferState.DEFERRED
        logger.info(
            "KV connector initialization deferred (lazy_init=True). "
            "Call initialize_deferred_connector() to complete initialization."
        )
        return

    # Already deferred, don't re-defer
    if _KV_TRANSFER_STATE == KVTransferState.DEFERRED:
        return

    # Normal initialization
    if _KV_CONNECTOR_AGENT is None:
        _KV_CONNECTOR_AGENT = KVConnectorFactory.create_connector(
            config=vllm_config,
            role=KVConnectorRole.WORKER,
            kv_cache_config=kv_cache_config,
        )
        _KV_TRANSFER_STATE = KVTransferState.READY


def initialize_deferred_connector() -> None:
    """
    Explicitly initialize a deferred KV connector.

    This should be called after checkpoint restore to bind to the new
    container IP address. Only valid when the connector was configured
    with lazy_init=True and is in the DEFERRED state.

    Raises:
        RuntimeError: If the connector is not in the DEFERRED state.
    """
    global _KV_CONNECTOR_AGENT, _KV_TRANSFER_STATE, _DEFERRED_CONFIG

    if _KV_TRANSFER_STATE != KVTransferState.DEFERRED:
        raise RuntimeError(
            f"Cannot initialize deferred connector: current state is "
            f"{_KV_TRANSFER_STATE.value}. "
            f"Expected state: {KVTransferState.DEFERRED.value}"
        )

    if _DEFERRED_CONFIG is None:
        raise RuntimeError(
            "Cannot initialize deferred connector: no deferred config available"
        )

    vllm_config, kv_cache_config = _DEFERRED_CONFIG

    logger.info("Initializing deferred KV connector...")

    _KV_CONNECTOR_AGENT = KVConnectorFactory.create_connector(
        config=vllm_config,
        role=KVConnectorRole.WORKER,
        kv_cache_config=kv_cache_config,
    )
    _KV_TRANSFER_STATE = KVTransferState.READY
    _DEFERRED_CONFIG = None

    logger.info("Deferred KV connector initialized successfully")


def ensure_kv_transfer_shutdown() -> None:
    global _KV_CONNECTOR_AGENT, _KV_TRANSFER_STATE, _DEFERRED_CONFIG
    if _KV_CONNECTOR_AGENT is not None:
        _KV_CONNECTOR_AGENT.shutdown()
        _KV_CONNECTOR_AGENT = None
    _KV_TRANSFER_STATE = KVTransferState.UNINITIALIZED
    _DEFERRED_CONFIG = None
