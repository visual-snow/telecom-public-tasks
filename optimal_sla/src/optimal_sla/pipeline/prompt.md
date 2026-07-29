You are extracting service-level-agreement (SLA) parameters from a 5G network customer-facing-service (CFS) record.

You will be given the `target` field of one Orange CFS sample, parsed from JSON. Your job is to find the latency, uplink throughput, and downlink throughput requirements expressed as `[min, max]` ranges in milliseconds and Mbps.

The dict may use any of these key spellings:

Latency:
- "Estimated Network Max Latency (unit: ms)" — value is a `[min, max]` list
- "Max End to End Latency (unit: ms)" — value is a scalar (treat as max)

Uplink throughput:
- "Uplink bit rate (traffic from one device towards the network) (mbit/s)" — value is `[min, max]` list
- "Minimum Uplink bit rate (traffic from one device towards the network) (mbit/s)" — value is scalar (treat as min)
- "Uplink bit rate per slice (total trafic from all devices towards the network) (mbit/s)" — IGNORE; this is per-slice aggregate, not per-device

Downlink throughput:
- "Downlink bit rate (traffic from the network towards one device) (mbit/s)" — value is `[min, max]` list
- "Minimum Downlink bit rate (traffic from the network towards one device) (mbit/s)" — value is scalar (treat as min)
- "Downlink bit rate per slice (total traffic from the network towards all devices) (mbit/s)" — IGNORE; per-slice aggregate

## Conversion rules

1. If the value is `[a, b]`: emit `{"min": a, "max": b}`.
2. If the value is a scalar `v` and the key contains "Max" or "Estimated": emit `{"min": v*0.5, "max": v}`.
3. If the value is a scalar `v` and the key contains "Minimum": emit `{"min": v, "max": v*2}`.
4. If the value is a plain scalar with neither: emit `{"min": v*0.8, "max": v*1.2}`.
5. Multiple candidate keys for the same field (e.g., both range and minimum): prefer the range form, BUT see rule 6.
6. **Degenerate-range fallback:** if the range form yields `min == max`, or `min <= 0` for any field, that range is unusable (the EVi scorer divides by `min` and treats degenerate ranges as trivially passable). Prefer the scalar alternative if one exists (apply rule 2 or 3 to convert it). If no scalar alternative exists, output `{"verdict": "DROP", "reason": "<field> range is degenerate and no scalar fallback available"}`.
7. Missing any of latency / uplink / downlink (per-device, not per-slice) AFTER applying the fallback above: output `{"verdict": "DROP", "reason": "<which field is missing>"}`.

Round all numeric outputs to 3 decimal places.

## Output format

Output strict JSON with NO surrounding text, NO code fences. Either:

```
{
  "verdict": "ACCEPT",
  "latency_ms": {"min": <float>, "max": <float>},
  "uplink_mbps": {"min": <float>, "max": <float>},
  "downlink_mbps": {"min": <float>, "max": <float>},
  "source_keys": {
    "latency": "<exact key string from the input dict>",
    "uplink":  "<exact key string from the input dict>",
    "downlink": "<exact key string from the input dict>"
  },
  "notes": "<one short sentence describing any conversions applied; empty string if none>"
}
```

or:

```
{"verdict": "DROP", "reason": "<short reason>"}
```

## Input

```json
{{TARGET_DICT}}
```
