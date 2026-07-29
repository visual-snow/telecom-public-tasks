"""Tests for end-to-end YAML compilers."""

from __future__ import annotations

import pytest
import yaml

from network_deployment.tools.compiler import (
    compile_amf,
    compile_gnb,
    compile_nrf,
    compile_smf,
    compile_ue,
    compile_upf,
)


def _load(yaml_str: str) -> dict:
    """Parse YAML string and assert it produced a dict."""
    doc = yaml.safe_load(yaml_str)
    assert isinstance(doc, dict), f"Expected dict, got {type(doc)}"
    return doc


# ── NRF ──────────────────────────────────────────────────────────────────────


class TestCompileNrf:
    @pytest.fixture
    def config(self) -> dict:
        return {"plmn_mcc": "999", "plmn_mnc": "70", "sbi_port": 7777}

    def test_produces_valid_yaml(self, config: dict) -> None:
        doc = _load(compile_nrf(config))
        assert "nrf" in doc
        assert doc["nrf"]["sbi"][0]["port"] == 7777

    def test_plmn_set_correctly(self, config: dict) -> None:
        doc = _load(compile_nrf(config))
        serving = doc["nrf"]["serving"][0]["plmn_id"]
        assert serving["mcc"] == "999"
        assert serving["mnc"] == "70"

    def test_custom_sbi_port(self, config: dict) -> None:
        config["sbi_port"] = 9999
        doc = _load(compile_nrf(config))
        assert doc["nrf"]["sbi"][0]["port"] == 9999


# ── AMF ──────────────────────────────────────────────────────────────────────


class TestCompileAmf:
    @pytest.fixture
    def config(self) -> dict:
        return {
            "plmn_mcc": "999",
            "plmn_mnc": "70",
            "tac": 1,
            "supported_snssai": [{"sst": 1, "sd": "000001"}],
            "integrity_order": ["NIA2", "NIA1", "NIA0"],
            "ciphering_order": ["NEA0", "NEA1", "NEA2"],
        }

    def test_produces_valid_yaml(self, config: dict) -> None:
        doc = _load(compile_amf(config))
        assert "amf" in doc

    def test_tai_configured(self, config: dict) -> None:
        doc = _load(compile_amf(config))
        tai = doc["amf"]["tai"][0]
        assert tai["tac"] == 1
        assert tai["plmn_id"]["mcc"] == "999"

    def test_snssai_configured(self, config: dict) -> None:
        doc = _load(compile_amf(config))
        s_nssai = doc["amf"]["plmn_support"][0]["s_nssai"]
        assert len(s_nssai) == 1
        assert s_nssai[0]["sst"] == 1

    def test_security_configured(self, config: dict) -> None:
        doc = _load(compile_amf(config))
        security = doc["amf"]["security"]
        assert "NIA2" in security["integrity_order"]

    def test_nrf_reference_present(self, config: dict) -> None:
        doc = _load(compile_amf(config))
        assert doc["nrf"]["sbi"]["addr"] == "nrf"


# ── SMF ──────────────────────────────────────────────────────────────────────


class TestCompileSmf:
    @pytest.fixture
    def config(self) -> dict:
        return {
            "dnn": "internet",
            "subnet": "10.45.0.0/16",
            "snssai": [{"sst": 1, "sd": "000001"}],
        }

    def test_produces_valid_yaml(self, config: dict) -> None:
        doc = _load(compile_smf(config))
        assert "smf" in doc

    def test_subnet_gateway(self, config: dict) -> None:
        doc = _load(compile_smf(config))
        subnet = doc["smf"]["subnet"][0]
        assert subnet["addr"] == "10.45.0.1/16"
        assert subnet["dnn"] == "internet"

    def test_upf_reference(self, config: dict) -> None:
        doc = _load(compile_smf(config))
        assert doc["upf"]["pfcp"][0]["addr"] == "upf"


# ── UPF ──────────────────────────────────────────────────────────────────────


class TestCompileUpf:
    @pytest.fixture
    def config(self) -> dict:
        return {"dnn": "internet", "subnet": "10.45.0.0/16"}

    def test_produces_valid_yaml(self, config: dict) -> None:
        doc = _load(compile_upf(config))
        assert "upf" in doc

    def test_subnet_gateway(self, config: dict) -> None:
        doc = _load(compile_upf(config))
        subnet = doc["upf"]["subnet"][0]
        assert subnet["addr"] == "10.45.0.1/16"


# ── gNB ──────────────────────────────────────────────────────────────────────


class TestCompileGnb:
    @pytest.fixture
    def config(self) -> dict:
        return {
            "plmn_mcc": "999",
            "plmn_mnc": "70",
            "tac": 1,
            "snssai": [{"sst": 1, "sd": "000001"}],
        }

    def test_produces_valid_yaml(self, config: dict) -> None:
        doc = _load(compile_gnb(config))
        assert doc["mcc"] == "999"
        assert doc["tac"] == 1

    def test_amf_reference(self, config: dict) -> None:
        doc = _load(compile_gnb(config))
        assert doc["amfConfigs"][0]["address"] == "amf"

    def test_slices_configured(self, config: dict) -> None:
        doc = _load(compile_gnb(config))
        assert len(doc["slices"]) == 1
        assert doc["slices"][0]["sst"] == 1


# ── UE ───────────────────────────────────────────────────────────────────────


class TestCompileUe:
    @pytest.fixture
    def config(self) -> dict:
        return {
            "imsi": "999700000000001",
            "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
            "opc": "E8ED289DEBA952E4283B54E88E6183CA",
            "plmn_mcc": "999",
            "plmn_mnc": "70",
            "snssai": [{"sst": 1, "sd": "000001"}],
            "dnn": "internet",
        }

    def test_produces_valid_yaml(self, config: dict) -> None:
        doc = _load(compile_ue(config))
        assert doc["supi"] == "imsi-999700000000001"

    def test_session_configured(self, config: dict) -> None:
        doc = _load(compile_ue(config))
        sessions = doc["sessions"]
        assert len(sessions) == 1
        assert sessions[0]["apn"] == "internet"

    def test_nssai_configured(self, config: dict) -> None:
        doc = _load(compile_ue(config))
        nssai = doc["configured-nssai"]
        assert len(nssai) == 1
        assert nssai[0]["sst"] == 1

    def test_crypto_keys(self, config: dict) -> None:
        doc = _load(compile_ue(config))
        assert doc["key"] == "465B5CE8B199B49FAA5F0A2EE238A6BC"
        assert doc["op"] == "E8ED289DEBA952E4283B54E88E6183CA"
        assert doc["opType"] == "OPC"
