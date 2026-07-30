"""Persistent task state."""

from __future__ import annotations

from typing import Any

from inspect_ai.util import StoreModel
from pydantic import BaseModel, Field


class Measurement(BaseModel):
    """Live measurements collected through the UE tunnel."""

    latency_ms: float
    uplink_mbps: float
    downlink_mbps: float
    jitter_ms: float
    packet_loss_pct: float
    latency_pass_ratio: float
    uplink_pass_ratio: float
    downlink_pass_ratio: float
    latency_cov: float
    uplink_cov: float
    downlink_cov: float
    latency_samples_ms: list[float] = Field(default_factory=list)
    uplink_samples_mbps: list[float] = Field(default_factory=list)
    downlink_samples_mbps: list[float] = Field(default_factory=list)


class EndToEndSubmission(StoreModel):
    """Agent configuration and its measured outcome."""

    nrf_config: dict[str, Any] | None = None
    amf_config: dict[str, Any] | None = None
    smf_config: dict[str, Any] | None = None
    upf_config: dict[str, Any] | None = None
    gnb_config: dict[str, Any] | None = None
    ue_config: dict[str, Any] | None = None
    subscriber_config: dict[str, Any] | None = None

    measurement: Measurement | None = None

    submitted: bool = False
    reasoning: str | None = None
    deployment_error: str | None = None
    deployment_failure_stage: str | None = None
