"""LLM-based extractor for SLA targets from Orange CFS dicts.

Two pieces:
- ``parse_extractor_response`` is a pure function that parses the LLM's
  text reply into a typed dict and surfaces parse errors.
- ``call_extractor`` makes the OpenRouter call with retries.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

_REQUIRED_ACCEPT_FIELDS = (
    "latency_ms",
    "uplink_mbps",
    "downlink_mbps",
    "source_keys",
)
_REQUIRED_SOURCE_KEYS = ("latency", "uplink", "downlink")

_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def _strip_fences(text: str) -> str:
    text = text.strip()
    m = _FENCE_RE.match(text)
    return m.group(1).strip() if m else text


def parse_extractor_response(raw: str) -> dict:
    """Parse an LLM extractor response string."""
    text = _strip_fences(raw)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return {"verdict": None, "parse_error": f"json decode failed: {exc}", "raw": raw}

    if not isinstance(obj, dict) or "verdict" not in obj:
        return {"verdict": None, "parse_error": "missing 'verdict' field", "raw": raw}

    verdict = obj["verdict"]
    if verdict == "DROP":
        return {
            "verdict": "DROP",
            "reason": obj.get("reason", ""),
            "parse_error": None,
            "raw": raw,
        }
    if verdict == "ACCEPT":
        missing = [f for f in _REQUIRED_ACCEPT_FIELDS if f not in obj]
        if missing:
            return {
                "verdict": None,
                "parse_error": f"ACCEPT missing required fields: {missing}",
                "raw": raw,
            }
        sk = obj["source_keys"]
        if not isinstance(sk, dict) or any(k not in sk for k in _REQUIRED_SOURCE_KEYS):
            return {
                "verdict": None,
                "parse_error": "source_keys missing one of latency/uplink/downlink",
                "raw": raw,
            }
        return {
            "verdict": "ACCEPT",
            "latency_ms": obj["latency_ms"],
            "uplink_mbps": obj["uplink_mbps"],
            "downlink_mbps": obj["downlink_mbps"],
            "source_keys": sk,
            "notes": obj.get("notes", ""),
            "parse_error": None,
            "raw": raw,
        }
    return {"verdict": None, "parse_error": f"unknown verdict: {verdict!r}", "raw": raw}


def render_prompt(template: str, target_dict: dict) -> str:
    return template.replace("{{TARGET_DICT}}", json.dumps(target_dict, indent=2))


def call_extractor(
    *,
    client,
    target_dict: dict,
    template: str,
    model: str,
    temperature: float = 0.0,
    max_tokens: int = 800,
    retries: int = 2,
    backoff: float = 1.0,
) -> dict:
    """Call the LLM extractor for one Orange target dict, with retry on parse failure."""
    prompt = render_prompt(template, target_dict)
    last_err: Exception | None = None
    parsed: dict = {}
    for attempt in range(retries + 1):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = resp.choices[0].message.content or ""
            parsed = parse_extractor_response(content)
            if parsed["parse_error"] is None:
                parsed["api_error"] = None
                parsed["model"] = model
                return parsed
            prompt = render_prompt(template, target_dict) + (
                "\n\nIMPORTANT: your previous reply was not valid JSON. "
                "Output ONLY the JSON object with no surrounding text or fences."
            )
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(backoff * (2**attempt))
    if last_err is not None:
        return {
            "verdict": None,
            "api_error": str(last_err),
            "parse_error": None,
            "model": model,
            "raw": "",
        }
    parsed["api_error"] = None
    parsed["model"] = model
    return parsed


def load_prompt(path: Path | str | None = None) -> str:
    if path is None:
        path = Path(__file__).resolve().parent / "prompt.md"
    return Path(path).read_text(encoding="utf-8")
