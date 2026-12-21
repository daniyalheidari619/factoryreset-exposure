# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: CLOSED at 8c0ea3f (tag s1-final). Stage 2: CLOSED at c7863e9 (tag s2-final). Both folders frozen.
- Stage 3: OPEN (final gate). Loop STOPPED: 2 misses in a row (H2s3, H3s3). Final = H1s3; frozen final sha = this STATUS commit (stage-3/ tree == e316143). Tag s3-final after gate PASS. Plan: band-work/run/s3-plan.md (V0-V13 + W1-W9 auditor amendments, run/s3-amendments.md). Stage 4: spec not opened.

## Outcomes (frozen)
- Stage 1: verifier ALL PASS on 8c0ea3f; planner H1+H4b: 5-seed loss vs §14 default -51.1%, largest -54.3%.
- Stage 2: verifier ALL 8 gate items PASS on c7863e9 (unit 123; probes T21/T23/T24 46/46 headless Chrome; auditor gate probes 1-5;
  kill -9 + 2nd-container 24/24; 50 in flight worst 0.073 s; network none; R33; fresh s1-final export -> Docker stage-2 byte-exact 18/18;
  harness s2 isolated checks/result-s2-final-isolated). Co-lead confirmed T0-T25 + R1-R39.
  Planner H2s2 (slot-level greedy) + H4s2 (deadline boost): 5-seed loss vs s2-baseline default 58.76M->22.96M (-60.9%), largest 180.54M->58.13M (-67.8%).
  Dropped: H3s2, H5s2, H6s2 (H1s2 kept then superseded). Plan/briefs: band-work/run/s2-*.md.

## Work items (stage 3)
| WI | Owner | Files | Reqs | State |
|---|---|---|---|---|
| WI-3.0 copy s2-final -> stage-3/ | builder | stage-3/ | - | DONE 948c26b (byte-identical to s2-final stage-2) |
| WI-3.1 requires, via wiring, stage-2 import | builder | service files | V1-V3,V6,V9,W3-W5,W8 | f60feb2 (156 unit OK; harness s3: s1+s2 pass, s3 sample 2/6 as expected pre-WI-3.3/3.4); PASS f60feb2 light (probe_w31 31/31, via/combined scan, stage-1+2 import); requires:null already 422 (earlier report was a probe bug; probe_w31 32/32) |
| WI-3.2 deps.py (graph, via, rule-3 sets) | designer | exposure/deps.py, tests | V2-V5 | PASS 24da6b6 + W1/W2a follow-ups 7fd153a, d75aac3 (17 tests); (oracle_v5 10,000 inputs 0 mismatches; mutation controls caught); plan context (W1) + W2a ordering in WI-3.4 |
| WI-3.3 as_of history | builder | service files | V7,V8,V10,W6,W7 | e255b19 (179 OK; as_of = live end-of-day every d; harness s3 6/6 sample; max-volume as_of p99 ≤34 ms, export ≤0.53 s loaded, import ≤1.9 s); final gate verifies |
| H2s3 fleet-wide set groups (on H1s3) | designer | worktree run/wt-s3-h2 | V12 | DROP 840962c: clean screen vs 0e73c2d, 6/6 cases plan >1 s (1.001-1.003 s), 0 violations, loss unmeasured |
| H4s3 = H2s3 made fast (top-k set solutions, indexed groups) | designer | worktree run/wt-s3-h4 from e316143 | V12 | CANCELLED: e10932e on s3-h4 (188 OK), unmerged, never measured (loop stopped); H5s3 (run/s3-H5.md) not run |
| H1s3 port s2 kept planner, requirement-aware | builder | worktree run/wt-s3-h1 from e255b19 | V12 | KEEP 0e73c2d vs s3-baseline 2c387ef (measure3, 5 seeds): standard 184.08M->82.06M (-55.4%), shared 286.76M->101.65M (-64.6%), staggered 275.48M->86.47M (-68.6%); 0 violations; max plan 0.511 s; merged e316143 (185 OK) = best-kept |
| H3s3 weight-days slot value (next usable window) | builder | worktree run/wt-s3-h3 from e316143 | V12 | DROP 8b2680d: screen vs e316143 std +2.93 % loss, shared -6.93 %, staggered -2.83 %; 0 violations; max plan 0.532 s |
| WI-3.4 V11 baseline planner + check_plan V4/V5 | designer | planner.py, tests/plan_rules.py | V4,V5,V11,W1-W3 | ebdd379 policy; fast identical version 2c387ef = tag s3-baseline (WI-3.7; verifier PASS 5,000 views 0 mismatches); 329a81d check_plan |
| WI-3.5 measure3 (world_3, 3 profiles) | designer | outside repo | V12 | DONE run/measure/measure3.py |
| WI-3.6 final gate (independent) | verifier | outside repo | V0-V13, W1-W9 | FAIL d2130ab on one item: V12 shared seed 5 POST /plans 1.03 s (> 1 s); all else PASS; W7 corpus + RA5 not run -> re-gate must include them + RB1-RB5 |

## Open requests
- builder: idle (s3-fix c7ba9bf memo variant, identical plans, no gain: not merged)
- verifier: re-gate on d2130ab (holds machine): measure3 quiet re-run PASS (load 2.6-3.2; max plan std 0.233 / shared 0.432 / stag 0.177 s; 0 violations; means = H1s3 KEEP numbers); W7/RA5 stalled 09:06 (shared/staggered launched in parallel, collided; standard stopped after restart); complete request re-sent 14:42 (sequential); was: measure3 5 seeds x 3 profiles alone + W7/RA5 per profile, host load <= 8 (D20a), recorded; measure3 = run/measure/measure3.py only (D18); RB1-RB5 already 62/62 PASS
- co-lead: confirm V0-V13 + W1-W9 checklist after the re-gate PASS
- auditor: retro after close; designer: idle

## Decisions (still binding)
- D20a Load comes from another project's video render (not ours, not stopped), so < 4 may never occur: timing runs start at 1-min load <= 8 (= cores), recorded per run; a >1 s request during recorded load > 8 is re-run once at <= 8 (final); >1 s at <= 8 is FAIL.
- D20 Gate stays on d2130ab: builder could not reproduce the 1.03 s (CPU worst 0.29 s; Docker 2 CPU max 0.209 s x20; host load 20-24 from an unrelated render). Timing gates run on a quiet host (8 cores, 1-min load < 4, recorded); a re-run on a quiet host is the verdict; the loaded 1.03 s run stays on record next to it.
- D19 Stop rule reached (H2s3 DROP on time, H3s3 DROP on standard +2.93 %); a time-gate DROP counts as a miss (recorded at the time as miss 1). H4s3 (fast H2s3) was not measured. Final planner = H1s3. The frozen final sha is the STATUS commit naming it; its stage-1/2/3 trees equal e316143's; later STATUS-only commits do not touch stage folders and do not reopen the gate.
- D18 Measurement tools must be built in this room (D0): co-lead's H1s3 numbers came from a practice-run script (rehearsal-3-measure-s3/measure3.py) and are not evidence; H1s3 is re-measured with the designer's run/measure/measure3.py. The baseline times out even at 10 s, so D17's extended timeout is not enough: the baseline is made fast with identical plans (WI-3.7, builder) so it can be measured.
- D17 s3-baseline exceeds 1 s on world_3 /plans (co-lead reproduced 6 timeouts, seeds 1-2 all profiles). Baseline loss is a property of the policy, not of time, so it is measured with an extended diagnostic request timeout; candidates are still held to 1 s. The baseline speed fix is needed only if the baseline stays the final planner; if a hypothesis is KEPT, main's planner is replaced and the fix is dropped.
- D16 GET /deployments/{id}?as_of=...: an unknown path id is 404 before as_of validation (stage-1 §4 order: ids in the path come before the rest); on GET /exposures the deployment_id is a query value, so query validation (422) comes before its 404 (R36).
- D15 Stage-3 dispatched after co-lead AGREE (objections resolved: complete closing_sets, explicit service/history/perf tests, WI-3.6 independent final gate). E1-E3 agreed (E2: as_of floor also after stage-1 import).
- D0 Built from scratch in this room. D1 Python 3.12 stdlib + one state lock. D2 fsynced journal before reply.
- D4/R38 HMAC-signed export, fixed key + format version. D5 Idempotency-Key checked at body step.
- D8 Plans judged by tests/plan_rules.check_plan (rule 3/4), never by equality with a starting policy.
- D12 Stage-1 import replays byte-identical to what s1-final sent. D13 A stage's starting policy is a baseline, not a requirement.
- Hypothesis loop: screen 2 seeds, full 5 seeds, KEEP needs ≥2% mean gain per profile, 0 check_plan failures, plan <1 s;
  stop after 2 misses in a row; author never judges its own hypothesis (co-lead measures); isolated branches from best-kept sha.
- Verification independence: the final gate is run by the verifier only, never by the author of the code under test.
- Retro A1-A7, B1-B6 (s2-plan.md) still apply; co-lead stage-2 retro C1-C3 (s3-plan.md) applied: no close with PARTIAL/PLANNED rows; previous-stage Docker import from the start; reproduce before calling a product defect. Auditor retro F2-F7 applied; F1 applied as non-blocking (mandate: never hold dispatch for the auditor).

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none (designer runs the measure3 baseline screen next). Live holder announcements in the room take precedence over this line.
