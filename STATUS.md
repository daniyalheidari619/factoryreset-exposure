# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: CLOSED at 8c0ea3f (tag s1-final). stage-1/ is frozen.
- Stage 2: OPEN (final gate). Loop ended (H5s2, H6s2 misses). Final candidate = main c7863e9 (service as c90d3e8; planner = 232ed4e H2s2+H4s2; export fix; dashboard error clears rows). vs s2-baseline: default 58.76M->22.96M (-60.9%), largest 180.54M->58.13M (-67.8%). Plan: band-work/run/s2-plan.md (T0-T25; T20-T25 auditor, run/s2-amendments.md). Stages 3-4: specs not opened.

## Outcomes (frozen)
- Stage 1: verifier ALL PASS on 8c0ea3f (unit 70, HTTP 117/117, kill -9, 50 in flight worst 0.106 s,
  2nd-container import, auditor gaps 1-5, R33, harness s1 pass -> checks/result-s1-final). Co-lead confirmed R1-R39.
  Planner H1 + H4b: 5-seed mean loss vs §14 default 71.74M -> 35.12M (-51.1%), largest 228.38M -> 104.38M (-54.3%).
  Dropped: H2 (+14%/+16% vs H1), H3 (+2.6%/+2.1%). Plan/brief files: band-work/run/s1-*.md.

## Work items (stage 2)
| WI | Owner | Files | Reqs | State |
|---|---|---|---|---|
| WI-2.0 copy s1-final -> stage-2/ | builder | stage-2/ | - | DONE 1ddc2b4 (byte-identical to s1-final stage-1) |
| WI-2.1 versions.py + domain ranges | designer | exposure/{versions,domain}.py, tests/test_versions.py | T5,T6,T8-T11 | owned files PASS c6c40d2 (83 checks, 1600-input oracle fuzz); integration via WI-2.2 |
| WI-2.2 service changes | builder | api/store/validation/journal/transfer | T0-T4,T6,T7,T13-T15 | PASS 95b51f2 (106 unit; versions 161/162, lifecycle, import 17/17, R1-R39 115/117, closeout 18/18; misses are plan checks waiting on WI-2.4) |
| WI-2.3 dashboard | designer | exposure/dashboard.py (+1 route line) | T16 | PASS 7376281 (headless Chrome 38/38, no external host) |
| WI-2.4 T17 baseline planner + check_plan slots | builder | planner.py, tests/plan_rules.py | T12,T17,T22,T25 | 0a541f7 = tag s2-baseline; light PASS (102 unit, versions 162/162, lifecycle 37/37, R1-R39 117/117, closeout, gaps 23/23); in-process PASS 22/22 (T17 = reference on 400 views, T25 controls, T22) |
| WI-2.6 byte-exact stage-1 replay | builder | transfer.py (+tests) | T15/D12 | eae5776 (byte-exact replay vs real s1-final bytes, 14 requests; 111 unit OK) + edc20da (T22/T23/T25 tests); light PASS at eae5776 (111 unit, all light probes, import 20/20 byte-exact on fixture); fresh s1-final export at final gate |
| WI-2.7 export latency margin (R8: GET /_test/export must answer <1 s; one 2.0 s spike seen at 13.5 MB) | builder | transfer.py/store.py export path | R8/T0 | DONE c90d3e8: export 0.075->0.019 s in-process at 16.6 MB, bytes unchanged (test vs old path), 122 OK; 2.0 s spike was machine contention |
| WI-2.8 dashboard clears rows+summary on error (spec: "No part of the fleet is shown with it"; insurance beyond hidden) | designer | dashboard.py (+tests) | T16/T24 | c7863e9 (123 OK); verifier T24 + harness on it |
| WI-2.5 measure world_2 | designer | outside repo run/measure | T18 | DONE run/measure/measure2.py (baseline screen after s2-baseline tag) |
| H1s2 port stage-1 kept planner + slot sharing | designer | worktree run/wt-s2-h1, planner.py | T18 | KEEP a90c784, merged 217da09: 5-seed vs s2-baseline default 58.76M->28.31M (-51.8%), largest 180.54M->70.09M (-61.2%), 0 failures, plan max 0.055 s |
| H2s2 slot-level greedy | builder | worktree run/wt-s2-h2 from s2-baseline | T18 | KEEP 148313d vs H1s2: default 28.31M->24.14M (-14.7%), largest 70.09M->59.93M (-14.5%), 0 failures, plan max 0.041 s; merged 315809a (113 OK) = best-kept |
| H3s2 freeze-aware urgency | designer | worktree run/wt-s2-h3 | T18 | DROP d3c158a: screen vs 315809a default +0.84%, largest +0.63% (miss 1) |
| H4s2 deadline-crossing boost | builder | worktree run/wt-s2-h4 from 315809a | T18 | KEEP 7478ee1 vs H2s2: default 24.14M->22.96M (-4.9%), largest 59.93M->58.13M (-3.0%), 0 failures; merged 232ed4e (118 OK) = best-kept |
| H5s2 exact deadline ratio (on H4s2) | designer | worktree run/wt-s2-h5 from 232ed4e | T18 | DROP 1cfc8bf: screen vs 232ed4e default -1.01%, largest -1.97% (below 2% gate; miss 1) |

## Open requests
- builder: WI-2.4 sha (tag s2-baseline)
- designer: idle
- verifier: FINAL stage-2 gate. PASS on c90d3e8: unit 122, probes (http 117, versions 162, lifecycle 37, closeout 18, gaps 23), auditor 1 import byte-exact 18/18, 2 B6 14/14, 3 yank/freeze, 5 load worst 0.073 s + export 0.18 s + 2nd-container import. Remaining on c7863e9: auditor 5 exact mix (same-key concurrent pair), T23 filter, T24 dashboard, gates 4 (kill -9 in Docker), 6 (--network none), 7 (R33), 8 (harness)
- auditor: delivered 5 gate probes (import bytes, B6 refusal after rotation+kill -9, yank identity + freeze bounds, dashboard rows/error/same-origin, 50-in-flight race + export cache)
- builder: review designer's route seam 7376281
- verifier: T20-T25 probes + coverage-s2.md update; final stage-2 gate on the final main (after WI-2.6 + hypothesis loop) on the WI-2.4 sha (plans, stage-1 import, R1-R39, kill -9, xfer, refusal replay, load, network none, harness)
- verifier: run/verify/coverage-s2.md created (all PLANNED); stage-2 probes per WI as they land (stage-1 closeout R5 tiers / R15 nested / R7 --network none: PASS read-only on s1-final, probe_closeout.py; no stage-1 gaps)

## Decisions (still binding)
- D0 Built from scratch in this room; nothing copied from practice runs.
- D1 Python 3.12 stdlib + one state lock. D2 fsynced journal before reply. D3 /tokens role XOR team_id.
- D4/R38 HMAC-signed export, fixed key + format version. D5 Idempotency-Key checked at body step.
- D8 Plans are judged by tests/plan_rules.check_plan (rule 3/4), never by equality with §14.
- Hypothesis loop: screen 2 seeds, full 5 seeds, KEEP needs ≥2% mean gain, 0 check_plan failures, plan <1 s;
  stop after 2 misses in a row; author never judges its own hypothesis (co-lead measures).
- Work in worktrees for hypotheses; lead merges kept branches with --no-ff.

- D14 Stage-2 loop stopped after 2 misses (H5s2 -1.0%/-2.0%, H6s2 -1.25%/+3.7%). Kept: H1s2 -> superseded by H2s2, H4s2. Dropped: H3s2, H5s2, H6s2.
- D13 T17 (stage-2 starting policy) is a baseline, not a requirement: reference equality applies only to s2-baseline (PASS 0a541f7). Hypothesis and final planners are judged by check_plan (rule 3/4, D8) and measured loss (T18).
- D12 (revised) Stage-1 import replay must be byte-identical to what the s1-final service sent (spec: "A response completed before the export is repeated exactly as it was."). Stage-1 serialization is deterministic, so stage-2 re-serializes imported stage-1 bodies in s1-final's field order/separators. WI-2.6 builder, after WI-2.4; verifier compares bytes from a live s1-final container.
- D11 Stage-2 dispatched after co-lead's only objection (T9 wren: numeric identifier is NEWER than alphanumeric, spec §wren) was fixed in writing.
- D10 Stage 1 is closed and stage-2 spec is open, so stage-1 evidence gaps are checked read-only on s1-final; any failure is fixed in stage-2 and reported as a stage-1 known gap.
- Auditor retro B1-B6 (s2-plan.md) applied: coverage table, checker + negative control, shared probe files, post-request invariants, checker gate before loss, restart/xfer/refusal replay in every final gate.
- Retro A1-A7 (s2-plan.md) applied: frozen measurement protocol, isolated hypothesis branches from best-kept sha, screen gates, machine queue here, full JSON artifacts, invariant-based probes, final check on merged sha.

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none.
