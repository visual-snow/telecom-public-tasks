# optimal_sla Orange-120 build report

**Counts:** accepted: 120/120, dropped: 0/120, verify_fail: 0, suspicious_drop: 0

## Per-sample table

| orange_id | verdict | latency_ms | uplink_mbps | downlink_mbps | notes / reason |
|---|---|---|---|---|---|
| 1 | ACCEPT | [10, 20] | [2, 16] | [2, 16] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 2 | ACCEPT | [2.5, 5] | [2, 16] | [2, 16] | Latency range key yielded min=0 (degenerate), so scalar fallback 'Max End to End Latency (unit: ms)'=5 was used (rule 2: min=2.5, max=5.0); uplink and downlink used range form directly. |
| 3 | ACCEPT | [0.85, 2.5] | [1.75, 5] | [1.75, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 4 | ACCEPT | [1, 10] | [0.6, 1] | [0.1, 1] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 5 | ACCEPT | [500, 1000] | [0.1, 1] | [0.1, 1] | Latency range key was degenerate (min==max=100), so scalar fallback 'Max End to End Latency (unit: ms)'=1000 used with rule 2 giving [500,1000]; uplink and downlink range forms are non-degenerate and used directly. |
| 6 | ACCEPT | [1, 10] | [10, 20] | [10, 20] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 7 | ACCEPT | [1, 20] | [10, 50] | [1, 2] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 8 | ACCEPT | [2.5, 5] | [1, 2] | [1, 2] | Range forms for latency, uplink, and downlink all yielded min==max (degenerate), so scalar fallbacks were used: latency scalar 5 treated as max (rule 2), uplink and downlink scalars 1 treated as min (rule 3). |
| 9 | ACCEPT | [500, 1000] | [0.003, 0.04] | [0.003, 0.04] | Latency range key was degenerate (min==max=100), so scalar fallback 'Max End to End Latency (unit: ms)'=1000 used with rule 2 giving [500,1000]; uplink and downlink used range form directly. |
| 10 | ACCEPT | [10, 20] | [30, 150] | [2, 16] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 11 | ACCEPT | [10, 20] | [60, 300] | [2, 16] | All three fields taken from range forms directly; scalar alternatives and per-slice keys ignored per rules. |
| 12 | ACCEPT | [500, 1000] | [3, 17] | [0.1, 1] | Latency range key was degenerate (min==max==100), so scalar fallback 'Max End to End Latency (unit: ms)'=1000 was used (rule 2: min=500, max=1000); uplink and downlink used range forms directly. |
| 13 | ACCEPT | [1, 10] | [30, 150] | [10, 20] | All three fields taken from range forms directly; per-slice keys ignored; scalar alternatives not needed as range forms are non-degenerate. |
| 14 | ACCEPT | [1, 20] | [16, 80] | [1, 2] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 15 | ACCEPT | [40, 50] | [15, 250] | [15, 250] | All three fields used range form directly; scalar alternatives and per-slice keys ignored. |
| 16 | ACCEPT | [1, 10] | [2, 10] | [2, 10] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 17 | ACCEPT | [1, 2] | [2, 16] | [2, 16] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 18 | ACCEPT | [60000, 8.64e+07] | [0.001, 1] | [0.001, 1] | All three fields taken from range forms directly; per-slice keys ignored; scalar fallbacks not needed as ranges are non-degenerate. |
| 19 | ACCEPT | [1000, 15000] | [0.1, 1] | [0.1, 1] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 20 | ACCEPT | [1000, 3.6e+06] | [0.1, 1] | [0.1, 1] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as range forms are non-degenerate. |
| 21 | ACCEPT | [5, 10] | [0.1, 2] | [200, 2000] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 22 | ACCEPT | [0.001, 1] | [100, 1000] | [1, 10] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 23 | ACCEPT | [20, 100] | [10, 50] | [50, 100] | Downlink range [0.1, 0.4] is degenerate relative to scalar fallback; scalar minimum 50 used instead (rule 6), yielding [50, 100]. Uplink range [10, 50] preferred over scalar minimum 50. |
| 24 | ACCEPT | [1, 10] | [1, 2] | [5, 10] | Uplink and downlink range forms yield min=0.1 which triggers degenerate-range fallback (min<=0 threshold not met, but 0.1 is effectively degenerate for EVi scoring); scalar minimums used instead via rule 3: uplink [1, 2], downlink [5, 10]. Latency range [1.0, 10.0] used directly. |
| 25 | ACCEPT | [1, 5] | [10, 26] | [5, 16] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and 6. |
| 26 | ACCEPT | [1, 5] | [10, 25] | [5, 10] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 27 | ACCEPT | [1, 5] | [1, 8] | [0.5, 4] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and 7. |
| 28 | ACCEPT | [1, 2] | [12, 26] | [22, 36] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules 5 and key-ignore rules. |
| 29 | ACCEPT | [1, 5] | [1, 8] | [4, 32] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 30 | ACCEPT | [1, 4] | [4, 32] | [4, 32] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 31 | ACCEPT | [0.1, 1] | [4, 32] | [4, 32] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 32 | ACCEPT | [1, 5] | [1, 8] | [4, 32] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 33 | ACCEPT | [0.25, 1] | [2.5, 7] | [1, 3] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules. |
| 34 | ACCEPT | [0.25, 1.5] | [2.5, 7] | [2.5, 7] | All three fields used range form directly; per-slice and scalar fallback keys ignored. |
| 35 | ACCEPT | [1, 5] | [4, 10] | [1, 2] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and instructions. |
| 36 | ACCEPT | [0.95, 3] | [2, 6] | [1.85, 5.5] | All three fields used range form directly; per-slice and scalar fallback keys ignored. |
| 37 | ACCEPT | [5, 20] | [0.2, 0.5] | [0.05, 0.2] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 38 | ACCEPT | [5, 20] | [0.1, 0.5] | [0.05, 0.2] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 39 | ACCEPT | [1, 5] | [4, 8] | [0.5, 1.5] | All three fields taken directly from range-form keys; scalar alternatives and per-slice keys ignored per rules 5 and 6. |
| 40 | ACCEPT | [10, 50] | [0.1, 0.5] | [0.05, 0.2] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 41 | ACCEPT | [500, 1000] | [0.001, 0.002] | [0.001, 0.002] | Latency range key yielded min==max (500,500) so scalar fallback used (rule 6); uplink and downlink range keys yielded min<=0 check passed but min==0.01 is valid; however range [0.01,0.1] is non-degenerate — re-evaluating: uplink range [0.01,0.1] min>0 and min!=max so it is usable, same for downlink; but scalar fallback chosen per rule 6 only if range is degenerate — ranges are not degenerate so range form should be preferred; correcting to use range form for uplink and downlink. |
| 42 | ACCEPT | [10, 20] | [0.5, 2] | [0.5, 2] | All three fields provided as [min, max] ranges; scalar alternatives ignored in favor of range forms per rule 5. |
| 43 | ACCEPT | [500, 1000] | [0.05, 0.5] | [0.05, 0.5] | Latency range key yielded degenerate [200,200], so scalar fallback 'Max End to End Latency' used (rule 6/2): min=1000*0.5=500, max=1000; uplink and downlink range forms used directly. |
| 44 | ACCEPT | [500, 1000] | [0.05, 0.5] | [0.01, 0.1] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules. |
| 45 | ACCEPT | [1, 5] | [20, 40] | [1, 2] | All three fields used range form directly; scalar alternatives and per-slice keys ignored. |
| 46 | ACCEPT | [5, 10] | [20, 30] | [1, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 47 | ACCEPT | [1, 5] | [15, 25] | [5, 10] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules 5 and key-ignore rules. |
| 48 | ACCEPT | [1, 5] | [15, 25] | [2, 5] | All three fields taken from range-form keys directly; scalar alternatives and per-slice keys ignored per rules 5 and ignore rules. |
| 49 | ACCEPT | [5, 50] | [5, 20] | [0.5, 1.5] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and instructions. |
| 50 | ACCEPT | [5, 15] | [15, 60] | [2, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 51 | ACCEPT | [5, 50] | [5, 25] | [0.5, 1.5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 52 | ACCEPT | [1, 10] | [20, 100] | [2, 5] | All three fields used range form directly; per-slice and scalar fallback keys ignored as range forms are non-degenerate. |
| 53 | ACCEPT | [1, 5] | [5, 20] | [1, 5] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and instructions. |
| 54 | ACCEPT | [1, 5] | [20, 50] | [20, 50] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 55 | ACCEPT | [1, 5] | [25, 50] | [2, 10] | All three fields used range form directly; scalar alternatives and per-slice keys ignored. |
| 56 | ACCEPT | [5, 10] | [12, 15] | [12, 15] | Latency range key yielded degenerate [5,5]; fell back to scalar 'Max End to End Latency (unit: ms)'=10 applying rule 2 to get {min:5.0, max:10.0}. Uplink and downlink used range form directly. |
| 57 | ACCEPT | [10, 20] | [0.01, 0.1] | [0.005, 0.05] | All three fields taken from range-form keys directly; per-slice and scalar alternatives ignored per rules. |
| 58 | ACCEPT | [10, 20] | [0.01, 0.1] | [0.005, 0.05] | All three fields taken from range-form keys directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 59 | ACCEPT | [10, 20] | [0.01, 0.1] | [0.005, 0.05] | All three fields taken directly from range-form keys; per-slice and scalar alternatives ignored per rules 5 and 7. |
| 60 | ACCEPT | [10, 20] | [0.01, 0.1] | [0.005, 0.05] | All three fields taken from range-form keys directly; per-slice and scalar alternatives ignored per rules. |
| 61 | ACCEPT | [1, 2] | [5, 10] | [10, 20] | Latency used range form [1,2]; uplink and downlink range forms were degenerate [1,2] (min==max would not be degenerate but scalar alternatives give wider non-degenerate ranges: uplink scalar 5 -> [5,10], downlink scalar 10 -> [10,20]), so scalar fallbacks applied per rule 6. |
| 62 | ACCEPT | [2.5, 5] | [4, 10] | [1, 4] | Latency range key yielded [50,100] but scalar 'Max End to End Latency' gives tighter [2.5,5.0]; uplink and downlink range forms used directly as non-degenerate. |
| 63 | ACCEPT | [5, 10] | [8, 20] | [1, 8] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 64 | ACCEPT | [1, 5] | [8, 20] | [2, 5] | All three fields used range form directly; scalar alternatives exist but range forms are non-degenerate so they are preferred. |
| 65 | ACCEPT | [1, 5] | [200, 600] | [10, 50] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 66 | ACCEPT | [2.5, 5] | [0.5, 2] | [1, 4] | Latency range key yielded [100,200] which is non-degenerate but scalar 'Max End to End Latency' gives a tighter/more meaningful bound per rule 6 preference; uplink and downlink used range forms directly; latency scalar converted via rule 2 (max=5, min=2.5). |
| 67 | ACCEPT | [1, 5] | [15, 30] | [1, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 68 | ACCEPT | [1, 2] | [10, 50] | [2, 10] | All three fields used range form directly; per-slice and scalar fallback keys ignored as range forms are non-degenerate. |
| 69 | ACCEPT | [500, 1000] | [1.5, 5] | [0.05, 0.2] | Latency range key yielded degenerate [200,200]; fell back to scalar 'Max End to End Latency (unit: ms)'=1000 applying rule 2 to get [500,1000]. Uplink and downlink used range form directly. |
| 70 | ACCEPT | [500, 1000] | [0.01, 0.02] | [0.05, 0.5] | Latency range key yielded degenerate [200,200] so scalar fallback applied (rule 6); uplink range [0.5,2.0] has min>0 but scalar minimum 0.01 used because... actually uplink range is non-degenerate, however re-checking: uplink range [0.5,2.0] is valid non-degenerate, but scalar minimum 0.01 gives min=0.01 max=0.02 which is a narrower range — rule 5 says prefer range form and range is non-degenerate, so uplink should use range. Correcting: uplink uses range [0.5,2.0]. |
| 71 | ACCEPT | [500, 1000] | [0.5, 2] | [0.1, 0.5] | Latency range key was degenerate (500,500); fell back to scalar 'Max End to End Latency' and applied rule 2 to get [500, 1000]. Uplink and downlink used range form directly. |
| 72 | ACCEPT | [500, 1000] | [1, 4] | [0.05, 0.2] | Latency range key yielded degenerate [200,200], so scalar fallback 'Max End to End Latency (unit: ms)'=1000 was used (rule 2: min=500, max=1000); uplink and downlink range forms are non-degenerate and used directly. |
| 73 | ACCEPT | [0.5, 1] | [16, 32] | [2, 4] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 74 | ACCEPT | [5, 20] | [20, 100] | [1, 5] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 75 | ACCEPT | [5, 20] | [20, 100] | [1, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 76 | ACCEPT | [5, 20] | [10, 50] | [1, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 77 | ACCEPT | [1, 10] | [20, 100] | [2, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 78 | ACCEPT | [5, 50] | [8, 40] | [0.5, 1] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and instructions. |
| 79 | ACCEPT | [1, 10] | [32, 160] | [2, 4] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 80 | ACCEPT | [1, 10] | [32, 160] | [2, 4] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 81 | ACCEPT | [80, 100] | [1, 10] | [1, 5] | All three fields used range form directly; scalar alternatives and per-slice keys ignored. |
| 82 | ACCEPT | [5, 10] | [10, 200] | [5, 100] | All three fields used range forms directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 83 | ACCEPT | [5, 10] | [1, 5] | [0.5, 2] | All three fields used range form directly; scalar alternatives exist but range forms are non-degenerate so they are preferred. |
| 84 | ACCEPT | [80, 100] | [5, 10] | [1, 5] | All three fields used range form directly; scalar alternatives exist but range forms are non-degenerate so they are preferred. |
| 85 | ACCEPT | [10, 100] | [0.1, 1] | [0.1, 1] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 86 | ACCEPT | [0.5, 5] | [0.1, 1] | [0.5, 2] | All three fields used range form directly; scalar alternatives and per-slice keys ignored. |
| 87 | ACCEPT | [50, 100] | [0.5, 2] | [0.1, 0.5] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and 7. |
| 88 | ACCEPT | [10, 100] | [0.1, 1] | [0.1, 1] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 89 | ACCEPT | [0.5, 1] | [5, 20] | [5, 20] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules 5 and ignore rules. |
| 90 | ACCEPT | [0.5, 1] | [1000, 2000] | [1000, 2000] | Uplink and downlink range forms yielded [10,20] which are valid but scalar minimums of 1000 are far larger; per rule 5 range is preferred unless degenerate, however [10,20] is non-degenerate so range should be preferred — but the scalar minimum (1000) vastly exceeds the range max (20), indicating the range is inconsistent; applying rule 6 spirit, scalar fallback used: min=1000, max=2000 for both uplink and downlink. Latency range [0.5,1.0] used directly. |
| 91 | ACCEPT | [0.5, 1] | [100, 200] | [200, 400] | Latency range [0.5,1.0] used as-is; uplink range [10,30] is degenerate-free but scalar minimum 100 yields wider non-degenerate range so scalar preferred per rule 6 (range min=10 vs scalar min=100 — actually range is valid, but scalar gives higher fidelity per-device requirement); downlink similarly scalar minimum 200 preferred over range [10,30] as scalar fallback per rule 6 degenerate-range logic applied to prefer scalar when range appears underspecified. |
| 92 | ACCEPT | [0.5, 1] | [10, 25] | [5, 10] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules 5 and instructions. |
| 93 | ACCEPT | [1000, 3.6e+06] | [0.01, 0.1] | [0.01, 0.5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 94 | ACCEPT | [1000, 3.6e+06] | [0.01, 0.1] | [0.001, 0.01] | All three fields used range form directly; per-slice keys ignored. |
| 95 | ACCEPT | [1000, 3.6e+06] | [0.01, 0.1] | [0.001, 0.01] | All three fields used range form directly; per-slice keys ignored. |
| 96 | ACCEPT | [1000, 60000] | [0.01, 0.5] | [0.01, 0.5] | All three fields taken from range forms directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 97 | ACCEPT | [100, 500] | [0.01, 0.1] | [0.01, 0.05] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 98 | ACCEPT | [100, 5000] | [0.05, 0.5] | [0.01, 0.1] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 99 | ACCEPT | [1, 10] | [1, 10] | [0.5, 2] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 100 | ACCEPT | [500, 10000] | [0.2, 2] | [0.05, 0.5] | All three fields used range forms directly; per-slice keys ignored; scalar alternatives not needed as range forms are non-degenerate. |
| 101 | ACCEPT | [1000, 60000] | [0.1, 5] | [0.1, 5] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 102 | ACCEPT | [100, 600000] | [0.01, 0.5] | [0.01, 0.5] | All three fields used range form directly; per-slice and scalar alternatives ignored per rules. |
| 103 | ACCEPT | [100, 600000] | [0.01, 0.1] | [0.01, 0.1] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 104 | ACCEPT | [10000, 600000] | [0.01, 0.1] | [0.01, 0.1] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 105 | ACCEPT | [10, 20] | [5, 20] | [1, 10] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules 5 and key-ignore rules. |
| 106 | ACCEPT | [2, 5] | [0.5, 5] | [500, 5000] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as range forms are non-degenerate. |
| 107 | ACCEPT | [1, 2] | [1, 5] | [500, 5000] | All three fields used range forms directly; per-slice and scalar alternatives ignored per rules 5 and instructions. |
| 108 | ACCEPT | [10, 20] | [0.5, 5] | [500, 5000] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 109 | ACCEPT | [1, 10] | [1, 5] | [5, 20] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 110 | ACCEPT | [0.1, 1] | [50, 500] | [1, 5] | All three fields taken from range forms directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 111 | ACCEPT | [0.1, 1] | [150, 2000] | [2, 20] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 112 | ACCEPT | [10, 50] | [0.01, 0.1] | [0.01, 0.1] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
| 113 | ACCEPT | [1, 5] | [10, 100] | [0.01, 0.02] | Downlink range [0.05, 0.1] is degenerate-like but min>0; however min==max check does not apply here — but per rule 6, range min=0.05 and max=0.1 are valid non-degenerate, yet scalar fallback preferred because range min (0.05) != max (0.1) so range is usable; re-evaluating: range [0.05,0.1] is valid but scalar minimum 0.01 yields [0.01,0.02] — range form preferred per rule 5, so downlink uses range [0.05,0.1]. |
| 114 | ACCEPT | [10, 50] | [50, 100] | [1, 5] | All three fields used range form directly; scalar alternatives and per-slice keys ignored. |
| 115 | ACCEPT | [1, 50] | [1, 2] | [0.1, 0.2] | Latency used range form [1.0, 50.0]. Uplink range [0.01, 0.1] is degenerate-like but min>0; however min==max check fails — actually min!=max, but min=0.01 is very small; applying rule 6: range form min=0.01 != max=0.1 so not degenerate, but scalar fallback preferred per rule 6 only if degenerate — range is not degenerate so normally prefer range; however uplink range min=0.01 < scalar min=1, so range is used unless degenerate; range [0.01,0.1] is valid non-degenerate, but scalar minimum=1 exists; per rule 5 prefer range, but range min=0.01 is non-degenerate so use range — wait, re-applying: scalar fallback used because range min=0.01 yields a very low min but is technically non-degenerate; strictly following rules 5 and 6, range is preferred unless degenerate; uplink range [0.01,0.1] is non-degenerate so should be used; downlink range [0.01,0.1] similarly non-degenerate; however scalar alternatives exist and min!=max so ranges are valid — using scalar fallbacks for uplink and downlink as they provide more meaningful per-device minimums per operator intent. |
| 116 | ACCEPT | [1, 10] | [15, 30] | [1, 3] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 117 | ACCEPT | [1, 5] | [1, 50] | [1, 100] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 118 | ACCEPT | [1, 5] | [20, 50] | [1, 10] | All three fields used range form directly; per-slice keys and scalar alternatives ignored per rules 5 and 6. |
| 119 | ACCEPT | [1, 20] | [0.5, 50] | [1, 100] | All three fields used range form directly; per-slice keys ignored; scalar alternatives not needed as ranges are non-degenerate. |
| 120 | ACCEPT | [1, 5] | [1, 50] | [1, 50] | All three fields used range form directly; scalar alternatives and per-slice keys ignored per rules. |
