# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: CLOSED at 8c0ea3f (tag s1-final). Stage 2: CLOSED at c7863e9 (tag s2-final). Stage 3: CLOSED at d2130ab (tag s3-final). All three folders frozen.
- Stage 4: OPEN (building). Plan run/s4-plan.md (X0-X18, WI-4.0..4.6, D21-D24). Co-lead AGREE after objection 1 resolved (D24). Retro G1-G5 applied.

## Outcomes (frozen)
- Stage 1: verifier ALL PASS on 8c0ea3f; planner H1+H4b: 5-seed loss vs §14 default -51.1%, largest -54.3%.
- Stage 2: verifier ALL 8 gate items PASS on c7863e9 (unit 123; probes T21/T23/T24 46/46 headless Chrome; auditor gate probes 1-5;
  kill -9 + 2nd-container 24/24; 50 in flight worst 0.073 s; network none; R33; fresh s1-final export -> Docker stage-2 byte-exact 18/18;
  harness s2 isolated checks/result-s2-final-isolated). Co-lead confirmed T0-T25 + R1-R39.
  Planner H2s2 (slot-level greedy) + H4s2 (deadline boost): 5-seed loss vs s2-baseline default 58.76M->22.96M (-60.9%), largest 180.54M->58.13M (-67.8%).
  Dropped: H3s2, H5s2, H6s2 (H1s2 kept then superseded). Plan/briefs: band-work/run/s2-*.md.
- Stage 3: verifier WI-3.6 PASS on d2130ab (run/verify/coverage-s3.md final table: V0-V13, W1-W9, RA1-RA5, RB1-RB5 62/62, Gates 1-8, quiet measure3,
  W7/RA5 3 profiles 720/720 as_of byte-identical, RA4 token rotation 401). Co-lead CONFIRMED. Planner H1s3 (requirement-aware slot greedy + deadline boost):
  5-seed loss vs s3-baseline standard 184.08M->82.06M (-55.4%), shared 286.76M->101.65M (-64.6%), staggered 275.48M->86.47M (-68.6%).
  Dropped: H2s3 (time), H3s3 (standard +2.93%); H4s3 e10932e not measured (stop rule, D19). Plan/briefs: band-work/run/s3-*.md.

## Work items (stage 4)
| WI-4.0 copy s3-final -> stage-4/ | builder | stage-4/ | - | DONE 7ccb42c (blobs identical to s3-final stage-3, lead-checked) |
| WI-4.1 moment timeline core + new routes | builder | store/history/domain/journal/transfer/api/validation | X5-X9,X12-X15,X19 | d98b141 (237 OK; samples s1-s4 pass; world_4 audit 8 quarters; round trip byte-identical; s3 import fixture; X15 in-process: plans 0.52-0.71 s baseline, reads <= 0.29 s, export 0.18 s, import <= 3.7 s); verifier light probes on d98b141 all pass except X19 (d) 21/23 + roundtrip 13/13; X13 probe_s4_import 13/13 + world_4.audit oracle 2/2 PASS (d98b141); 81e805d light PASS: retry 23/23 (X19 closed), import 13/13, roundtrip 13/13, records/window/known/acceptances/ecosystem 0 FAIL |
| WI-4.2 revisions + acceptances modules | designer | revisions.py, acceptances.py + tests | X1-X4,X10,X11 | PASS d0d3fc9 module level (oracle_s4_modules 48/48); per-ecosystem amendment ranges -> WI-4.1 route probes |
| WI-4.3 starting policy (fast) + check_plan | designer | planner.py, plan_rules.py, test_planner.py | X16,X11 | PASS f7efde5 = tag s4-baseline (confirmed): plans byte-identical to 2c387ef on 4,500 no-acceptance views; rule-4 negatives caught; world_4 max timing in first measure4 run |
| WI-4.4 measure4 | designer | outside repo | X17 | DONE run/measure/measure4.py (smoke 90 plans checked, max 0.072 s); full baseline run after WI-4.1 |
| H1s4 port H1s3 + stage-4 rules | designer | worktree run/wt-s4-h1 from f7efde5 | X17 | 1131757 (214 OK; max plan 0.159 s); screen PASS (2 seeds): -40.9 % std, -55.1 % shared, -53.6 % stag, -51.3 % interrupted; 0 violations; max plan 0.905 s (risk); 5-seed run in progress |
| H2s4 bounded joint choice (singles + sets) under slot budget | designer | worktree run/wt-s4-h2 from 1131757 | X17 | 46040d2 (215 OK); matched H1 vs H2 timing + plan diff pending; measure after H1s4 verdict |
| WI-4.7 POST /plans service-side perf (X15) | builder | worktree run/wt-s4-perf from 81e805d; store/history/api | X15 | profiled: service side 0.01-0.05 s; planner 0.27-0.73 s at largest (load 5-6). No s4-perf commit. D26: identity memo (patch run/s4-perf-planner-state-memo.patch, 0.76->0.60 s, 0 diffs/270 calls) on main after H1s4 KEEP; H3s4 cap/prune (builder) |
| WI-4.5/4.6 probes, final gate | verifier | outside repo | X0-X18 | coverage-s4.md being prepared |

## Open requests
- builder: memo after H1s4 verdict; H3s4 cap/prune on s4-h3 (unless H2s4 already <= 0.4 s)
- designer: H2s4 build (<=0.3 s best of 3, deterministic work cap)
- co-lead: measure H1s4 1131757 vs s4-baseline (screen 2 seeds, then 5), G1/G3
- verifier: write X5-X7, X12, X16, X18 timeline content probes after co-lead machine free (G3: ran light probes during co-lead's run)
- auditor: coverage done (X19 retry contract added)

## Decisions (still binding)
- D26 Plan time is planner-bound (H1s4 up to 0.73 s at largest standard, in-process, load 5-6): apply builder's identity-preserving closing-set state memo after the H1s4 verdict (not a hypothesis: 0 plan diffs); deterministic cap/prune is H3s4 (changes plans, measured).
- D25 Unit budget test (0.3 s internal margin, spec limit 1 s) asserts best of 3 runs < 0.3 s at the same volume: it measured 0.3012 s once (host noise); applied on the post-H1s4-verdict merge, stage-3 test frozen.
- D21-D24 stage 4 (run/s4-plan.md): withdrawn precedence; not_exposed at highest day; late scan keeps highest day; known cutoff by global acceptance seq then (day, seq) replay (co-lead objection).
- Retro G1-G5 (run/s3-retro.md) applied from stage 4: all five adopted (G2 not applied retroactively to stage 3: its gate already passed on a frozen sha).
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
