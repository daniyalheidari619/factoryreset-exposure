# Stage 4 coverage (verifier), WI-4.6 final gate

Frozen sha: `579748771e51b05079ee5feb423a6d2710a8d77c` (builder's D30 fix, WI-4.1 5/n). Earlier 737a9e2 and 81e805d results do not carry over.
Clean git archive: `T/opencode/final-5797487`. Stage-4 tree `ebea07d`. Preflight: planner.py `82374d30` byte-identical to d34702a; stage-3 tree `125c1b3` = d2130ab; diff from 7996318 touches `api.py`, stage-4 tests, STATUS only.
Image: `exposure-s4-verify-5797487`. Containers `verify-s4-a`, `verify-s4-n`, `verify-s3-base`: all removed. Every check ran at `--cpus 2 --memory 3g`, one at a time. Load: 3.10 at start of measure4, 3.07 at end; 2.8–3.7 throughout.

Status key: PASS = run at the sha above, command and exit code recorded. Logs in `T/opencode/g5797487/`.

## Gate 1: unit and in-process

| Row | Command | Exit | Result |
|---|---|---|---|
| unittest | `python3 -m unittest discover -s tests` (stage-4) | 0 | 260 OK |
| check_wi24 (T12, T17, T22, T25) | `check_wi24.py <final>/stage-2` | 1 | 21/22. T17 non-gating per D13/D8 (lead ruling 923b99ec): the stage-2 planner changed on purpose after 0a541f7 (H2s2 slot greedy, H4s2 deadline boost). Rules 3/4 covered by check_plan, fuzz, world_4.audit. All other checks PASS |
| oracle_s4_modules | `oracle_s4_modules.py <final>/stage-4` | 0 | 48/48 |
| oracle_v5 (V5 seeds 1, 2) | `oracle_v5.py <final>/stage-4 5000 {1,2}` | 0 | ORACLE PASS both |
| probe_s3_spec_rules (V4, W1, W3) | `probe_s3_spec_rules.py <final>/stage-4` | 0 | 8/8 |
| fuzz (V11, W2) | `gen.py <final>/stage-4 6000` | 0 | 6000 cases, check_plan violations 0 |

## Gate 2: light probes and dashboard

| Row | Command | Exit | Result |
|---|---|---|---|
| probe_http (R1–R39 incl. R10, R26, R37 adapted) | `probe_http.py <base>` | 0 | 119/119 |
| probe_s4_records (X3, X4) | `probe_s4_records.py` | 0 | 15/15 |
| probe_s4_window (X5, X8) | `probe_s4_window.py` | 0 | 10/10 |
| probe_s4_known (X9) | `probe_s4_known.py` | 0 | 19/19 |
| probe_s4_acceptances (X10) | `probe_s4_acceptances.py` | 0 | 11/11 |
| probe_s4_accepted (X11) | `probe_s4_accepted.py` | 0 | 9/9 |
| probe_s4_ecosystem (X6, X12) | `probe_s4_ecosystem.py` | 0 | 13/13 |
| probe_s4_timeline (X5, X7) | `probe_s4_timeline.py` | 0 | 26/26 |
| probe_s4_retry (X19; (d) adapted: fresh 409 stale_time on A9 amendments/withdrawal, stored acceptance) | `probe_s4_retry.py <base> "docker restart … && sleep 5"` | 0 | 23/23 |
| probe_s2_lifecycle (T1–T6 etc.) | `probe_s2_lifecycle.py <base>` | 0 | 37/37 |
| probe_s2_versions | `probe_s2_versions.py <base>` | 0 | 162/162 |
| probe_s2_filter (T23) | `probe_s2_filter.py <base>` | 0 | 24/24 |
| probe_s2_yank_freeze (T21, T22 HTTP) | `probe_s2_yank_freeze.py <base>` | 0 | 32/32, FAILS 0 |
| probe_s3_via (V2, V3, V6) | `probe_s3_via.py <base>` | 0 | 11/11 |
| probe_w31 (V1, W8) | `probe_w31.py <base>` | 0 | 32/32 |
| probe_closeout (R-closeout) | `probe_closeout.py <base>` | 0 | CLOSEOUT PASS |
| probe_gaps (R-gaps) | `probe_gaps.py <base> 1234 <final>/stage-4` | 0 | GAPS PASS |
| probe_s3_asof (V7, V8, W6) | `probe_s3_asof.py <base> stage2_export.json` | 0 | 38/38 |
| dashboard headless (T16, T24) | `seed_dashboard.py` then `dash_check.mjs <base> 9233` | 0 | 46/46 |

Note: the first dashboard run had no seeded data (rows [] expected); the rerun after `seed_dashboard.py` is the result recorded.

## Gate 3: imports and round-trip

| Row | Command | Exit | Result |
|---|---|---|---|
| Import s1-final (V9, W5) | `probe_s2_import.py <base> stage1_export.json stage1_requests.json` | 0 | 20/20 |
| Import s2-final (V9, C2) | `probe_c2_s2.py <base> stage2_export.json stage2_requests.json` | 0 | 50/50 |
| Import s3-final (X13) | `probe_s4_import.py <s4> <s3 base> <fixtures>` | 0 | 13/13 |
| X14 round-trip | `probe_s4_roundtrip.py <base> <restart>` | 0 | 13/13 |
| RA4 token rotation | `ra4-rot.py <base> stage2_export.json` | 0 | PASS fails=0 |

## Gate 4 to 8

| Row | Command | Exit | Result |
|---|---|---|---|
| Gate 4: kill -9, stored refusal, second container | `gate4_docker.py exposure-s4-verify-5797487 <dir>` | 0 | GATE4 PASS, FAILS 0 |
| Gate 5: 50 in flight (auditor item 5) | `probe_s2_mix.py <base>` | 0 | 11/11 |
| Gate 5: max-volume load, reset, timing (X15) | `probe_load.py <base>` | 0 | LOAD PASS; max 0.222 s, nothing ≥ 1 s, reset 204 in 0.02 s (limit 10 s); load 3.35 → 3.15 |
| Gate 6: `--network none` | `docker run --network none …`, health 200, `probe_http` via stdin | 0 | health 200; probe_http 119/119 |
| Gate 7: provenance / R33 (V13, X18) | `probe_s4_delivery.py <final>/stage-4` | 0 | DELIVERY 6/6 (stdlib only, Dockerfile installs nothing, no cross-stage refs) |
| Gate 8: X18 Docker build | `docker build` of stage-4 | 0 | `exposure-s4-verify-5797487` built |
| Gate 8: harness isolated stage 4 | `python -m harness run --track exposure --repo <final> --stage 4 --mode isolated --out checks/result-s4-final-isolated` | 0 | stages 1–4 pass, highest contiguous 4 |

## Timing and planner evidence

| Row | Command | Exit | Result |
|---|---|---|---|
| X15 max volume | probe_load (above) | 0 | every request < 1 s |
| W7 / V10 latency and RA5 kill -9 | `probe_w7_ra5.py exposure-s4-verify-5797487 … standard|shared|staggered 1` | 0 each | TOTAL fails=0 for all three |
| X16 starting policy and X17 quarter loss | `measure4.py --rev 579748771e` (5 seeds, four profiles) | 0 | failures []; candidate mean loss < baseline on all four profiles (standard 92.4M vs 208.9M, shared 114.1M vs 308.6M, staggered 103.7M vs 292.4M, interrupted 130.5M vs 330.2M) |
| W9 planner timing | measure4 failures [] (world_4) | 0 | PASS |
| world_4 oracle, four profiles | `oracle_s4_world.py <base> <starfield test> 1 standard shared staggered interrupted` | 0 | ORACLE PASS 4/4 |

## Auditor's five probes (run after the gate, on the new sha)

| Item | Probe | Exit | Result |
|---|---|---|---|
| 1. Stage-1 import byte-exact replay | probe_s2_import (s1 export) | 0 | 20/20 |
| 2. B6 stored refusal after token rotation and kill -9 | `probe_s2_b6.py <final>/stage-4 18951 <data>` | 0 | B6 PASS |
| 3. Yank same-version identity, inclusive freeze boundaries | probe_s2_yank_freeze | 0 | 32/32 |
| 4. (revised) as_of=4&known=5 and known=10 on /exposures and /summary, stored state refusal, bytes after import and restart | `probe_aud4.py <base> restart-s4a.sh` | 0 | 10/10 |
| 5. 50-in-flight race and export cache at max volume | probe_s2_mix + probe_load | 0 | 11/11; LOAD PASS |

## Verdict basis

All rows above PASS on `579748771e`, with the single recorded exception of check_wi24 T17 (21/22), which the lead ruled non-gating (923b99ec). No FAIL findings remain open on this sha.
