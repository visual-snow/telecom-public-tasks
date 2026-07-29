"""YAML compilers — turn semantic config dicts into Open5GS/UERANSIM YAML strings.

Each compile function produces a minimal, known-good YAML config from the
agent's semantic parameters. The subscriber is provisioned directly via MongoDB,
so no YAML compiler is needed for it.
"""

from __future__ import annotations

from typing import Any

import yaml


def compile_nrf(config: dict[str, Any]) -> str:
    """Compile NRF configuration from semantic parameters."""
    doc = {
        "logger": {"level": "info", "file": "/opt/open5gs/var/log/open5gs/nrf.log"},
        "sbi": {
            "server": {"no_tls": True},
            "client": {"no_tls": True},
        },
        "nrf": {
            "serving": [
                {
                    "plmn_id": {
                        "mcc": config["plmn_mcc"],
                        "mnc": config["plmn_mnc"],
                    }
                }
            ],
            "sbi": [{"addr": "0.0.0.0", "port": config.get("sbi_port", 7777)}],
        },
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False)


def compile_amf(config: dict[str, Any]) -> str:
    """Compile AMF configuration from semantic parameters."""
    mcc = config["plmn_mcc"]
    mnc = config["plmn_mnc"]
    tac = config["tac"]
    snssai = config["supported_snssai"]

    s_nssai_list = []
    for entry in snssai:
        item: dict[str, Any] = {"sst": entry["sst"]}
        if "sd" in entry:
            item["sd"] = entry["sd"]
        s_nssai_list.append(item)

    doc = {
        "logger": {"level": "info", "file": "/opt/open5gs/var/log/open5gs/amf.log"},
        "sbi": {
            "server": {"no_tls": True},
            "client": {"no_tls": True},
        },
        "amf": {
            "sbi": {"addr": "amf", "port": 7777},
            "ngap": {"addr": "amf"},
            "guami": [
                {
                    "plmn_id": {"mcc": mcc, "mnc": mnc},
                    "amf_id": {"region": 2, "set": 1},
                }
            ],
            "tai": [{"plmn_id": {"mcc": mcc, "mnc": mnc}, "tac": tac}],
            "plmn_support": [
                {
                    "plmn_id": {"mcc": mcc, "mnc": mnc},
                    "s_nssai": s_nssai_list,
                }
            ],
            "security": {
                "integrity_order": config.get("integrity_order", ["NIA2", "NIA1", "NIA0"]),
                "ciphering_order": config.get("ciphering_order", ["NEA0", "NEA1", "NEA2"]),
            },
            "network_name": {"full": "Open5GS"},
            "amf_name": "open5gs-amf0",
        },
        "nrf": {"sbi": {"addr": "nrf", "port": 7777}},
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False)


def compile_smf(config: dict[str, Any]) -> str:
    """Compile SMF configuration from semantic parameters."""
    dnn = config["dnn"]
    subnet = config["subnet"]
    snssai = config["snssai"]

    # Build s_nssai info entries with DNN mapping
    info_entries = []
    for entry in snssai:
        item: dict[str, Any] = {"sst": entry["sst"]}
        if "sd" in entry:
            item["sd"] = entry["sd"]
        item["dnn"] = [dnn]
        info_entries.append(item)

    # Parse subnet gateway (first usable IP)
    network_addr = subnet.split("/")[0]
    prefix_len = subnet.split("/")[1]
    octets = network_addr.split(".")
    gateway = f"{octets[0]}.{octets[1]}.{octets[2]}.1/{prefix_len}"

    doc = {
        "logger": {"level": "info", "file": "/opt/open5gs/var/log/open5gs/smf.log"},
        "sbi": {
            "server": {"no_tls": True},
            "client": {"no_tls": True},
        },
        "nrf": {"sbi": [{"addr": "nrf", "port": 7777}]},
        "upf": {"pfcp": [{"addr": "upf"}]},
        "smf": {
            "sbi": [{"addr": "smf", "port": 7777}],
            "info": [{"s_nssai": info_entries}],
            "pfcp": [{"addr": "0.0.0.0", "port": 8805}],
            "gtpc": [{"addr": "0.0.0.0"}],
            "gtpu": [{"addr": "0.0.0.0"}],
            "subnet": [{"addr": gateway, "dnn": dnn}],
            "dns": ["8.8.8.8", "8.8.4.4"],
            "mtu": 1400,
        },
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False)


def compile_upf(config: dict[str, Any]) -> str:
    """Compile UPF configuration from semantic parameters."""
    dnn = config["dnn"]
    subnet = config["subnet"]

    # Parse subnet gateway
    network_addr = subnet.split("/")[0]
    prefix_len = subnet.split("/")[1]
    octets = network_addr.split(".")
    gateway = f"{octets[0]}.{octets[1]}.{octets[2]}.1/{prefix_len}"

    doc = {
        "logger": {"level": "info", "file": "/opt/open5gs/var/log/open5gs/upf.log"},
        "upf": {
            "pfcp": [{"addr": "0.0.0.0", "port": 8805}],
            "gtpu": [{"addr": "0.0.0.0", "advertise": "upf"}],
            "subnet": [{"addr": gateway, "dnn": dnn}],
        },
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False)


def compile_gnb(config: dict[str, Any]) -> str:
    """Compile gNB (UERANSIM) configuration from semantic parameters."""
    snssai = config["snssai"]
    slices = []
    for entry in snssai:
        item: dict[str, Any] = {"sst": entry["sst"]}
        if "sd" in entry:
            item["sd"] = f"0x{int(entry['sd']):06x}" if str(entry["sd"]).isdigit() else entry["sd"]
        slices.append(item)

    doc = {
        "mcc": config["plmn_mcc"],
        "mnc": config["plmn_mnc"],
        "nci": "0x000000010",
        "idLength": 32,
        "tac": config["tac"],
        "linkIp": "0.0.0.0",
        "ngapIp": "0.0.0.0",
        "gtpIp": "0.0.0.0",
        "amfConfigs": [{"address": "amf", "port": 38412}],
        "slices": slices,
        "ignoreStreamIds": True,
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False)


def compile_ue(config: dict[str, Any]) -> str:
    """Compile UE (UERANSIM) configuration from semantic parameters."""
    snssai = config["snssai"]
    nssai_list = []
    for entry in snssai:
        item: dict[str, Any] = {"sst": entry["sst"]}
        if "sd" in entry:
            item["sd"] = f"0x{int(entry['sd']):06x}" if str(entry["sd"]).isdigit() else entry["sd"]
        nssai_list.append(item)

    # Build session with first slice
    session_slice: dict[str, Any] = {"sst": nssai_list[0]["sst"]}
    if "sd" in nssai_list[0]:
        session_slice["sd"] = nssai_list[0]["sd"]

    doc = {
        "supi": f"imsi-{config['imsi']}",
        "mcc": config["plmn_mcc"],
        "mnc": config["plmn_mnc"],
        "key": config["key"],
        "op": config["opc"],
        "opType": "OPC",
        "amf": "8000",
        "imei": "356938035643803",
        "imeiSv": "4370816125816151",
        "gnbSearchList": ["gnb"],
        "uacAic": {"mps": False, "mcs": False},
        "uacAcc": {
            "normalClass": 0,
            "class11": False,
            "class12": False,
            "class13": False,
            "class14": False,
            "class15": False,
        },
        "sessions": [
            {"type": "IPv4", "apn": config["dnn"], "slice": session_slice}
        ],
        "configured-nssai": nssai_list,
        "default-nssai": nssai_list,
        "integrity": {"IA1": True, "IA2": True, "IA3": True},
        "ciphering": {"EA1": True, "EA2": True, "EA3": True},
        "integrityMaxRate": {"uplink": "full", "downlink": "full"},
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False, allow_unicode=True)
