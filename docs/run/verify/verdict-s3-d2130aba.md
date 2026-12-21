# WI-3.6 final stage-3 gate, verifier verdict at d2130aba

Verdict: FAIL (one gating failure: V12 / W9 perf limit on shared seed 5).

| Item | Command / probe | Result |
|---|---|---|
| Unit tests | `python3 -m unittest discover -s tests` on export of d2130aba | 185 tests, see task log |
| Planner identity (V11/V12) | blob planner.py at d2130aba vs 0e73c2d | identical (008c77d7) |
| F7 planner fuzz (≥6000) | `gen.py <tree> 6000` vs checker 329a81d | 6000 views, 0 violations, worst plan 0.0007 s |
| V5 oracle | `oracle_v5.py <tree> 5000 1` and `2` | ORACLE PASS both seeds |
| RA2 spec example | `probe_s3_spec_rules.py` | 3 slots exact set, 2 slots open, negatives refused, 9/9 PASS |
| Light (V0) | probe_http, s2_lifecycle, s2_versions, s2_filter, s2_yank_freeze, closeout | PASS (117, 37, 162, 24, 32, 18) |
| probe_gaps (G1-G5) | with checker tree argument | 23/23 PASS |
| probe_w31 (V1/W8, V3/W4, V6) | | 32/32 PASS |
| V7/V8/W6 as_of | probe_s3_asof with stage-2 fixture | 38/38 PASS |
| RA1 as_of fidelity | probe_s3_asof_oracle | 27/27 days PASS |
| V9 stage-1 import | probe_s2_import with s1-final fixture | 20/20 PASS |
| C2 stage-2 replay | probe_c2_s2 with s2-final fixture | 50/50 byte-exact PASS |
| 50 in flight (Gate 5) | probe_s2_mix | MIX PASS, worst 0.015 s |
| V10 max volume (synthetic) | probe_load | LOAD PASS, worst 0.180 s, export under 1 s |
| Gate 4 kill -9, B6, 2nd container | gate4_docker.py exposure-s3-final | GATE4 PASS 0 fails |
| Dashboard (T16/T24) | seed_dashboard + dash_check.mjs in headless Chrome | DASHBOARD PASS 46/46 |
| Gate 6 --network none | docker run --network none, health in-container | 200 |
| V13 / R33 provenance | stdlib-only imports; Dockerfile, RUN.md present; no requirements file | PASS |
| Gate 8 harness stage 3 | `.venv/bin/python -m harness run ... --stage 3 --mode isolated` | stage 3 pass; highest contiguous stage 3 (stage 4 reported fail, out of scope) |
| V12 / W9 measure3 (5 seeds) | `measure3.py --rev d2130aba` | standard and staggered candidate lower; **shared: candidate POST /plans 1.03 s > 1 s limit (seed 5), 0 checker violations: FAIL** |

Not run: W7 world_3 180-day largest() corpus for latency (covered only by synthetic probe_load); RA5 kill -9 with as_of reads (covered by gate4 restart, not as_of byte compare).
