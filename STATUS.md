# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: CLOSED at 8c0ea3f (tag s1-final). Stage 2: CLOSED at c7863e9 (tag s2-final). Stage 3: CLOSED at d2130ab (tag s3-final). All three folders frozen.
- Stage 4: OPEN (building + hypothesis loop; misses in a row 1 (H2s4b); best-kept = main 8afb2dc = H3s4 merge). Plan run/s4-plan.md (X0-X18, WI-4.0..4.6, D21-D24). Co-lead AGREE after objection 1 resolved (D24). Retro G1-G5 applied.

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
| WI-4.1 moment timeline core + new routes | builder | store/history/domain/journal/transfer/api/validation | X5-X9,X12-X15,X19 | d98b141 (237 OK; samples s1-s4 pass; world_4 audit 8 quarters; round trip byte-identical; s3 import fixture; X15 in-process: plans 0.52-0.71 s baseline, reads <= 0.29 s, export 0.18 s, import <= 3.7 s); verifier light probes on d98b141 all pass except X19 (d) 21/23 + roundtrip 13/13; X13 probe_s4_import 13/13 + world_4.audit oracle 2/2 PASS (d98b141); 81e805d light PASS: retry 23/23 (X19 closed), import 13/13, roundtrip 13/13, records/window/known/acceptances/ecosystem 0 FAIL; probe_s4_timeline 26/26; per-call timing std s1 slowest 0.074 s (13,039 calls) |
| WI-4.2 revisions + acceptances modules | designer | revisions.py, acceptances.py + tests | X1-X4,X10,X11 | PASS d0d3fc9 module level (oracle_s4_modules 48/48); per-ecosystem amendment ranges -> WI-4.1 route probes |
| WI-4.3 starting policy (fast) + check_plan | designer | planner.py, plan_rules.py, test_planner.py | X16,X11 | PASS f7efde5 = tag s4-baseline (confirmed): plans byte-identical to 2c387ef on 4,500 no-acceptance views; rule-4 negatives caught; world_4 max timing in first measure4 run |
| WI-4.4 measure4 | designer | outside repo | X17 | DONE run/measure/measure4.py (smoke 90 plans checked, max 0.072 s); full baseline run after WI-4.1 |
| H1s4 port H1s3 + stage-4 rules | designer | s4-h1 from f7efde5 | X17 | KEEP 1131757 vs s4-baseline (5 seeds, 40/40 load-eligible): std 208.93M->102.54M (-50.9%), shared 308.60M->124.02M (-59.8%), stag 292.42M->114.45M (-60.9%), interrupted 330.21M->151.12M (-54.2%); 0 viol.; max plan 0.711 s; merged 5e275a1 (planner == 1131757, lead-checked) |
| H2s4 bounded joint choice (singles + sets) under slot budget | designer | worktree run/wt-s4-h2 from 1131757 | X17 | 46040d2 (215 OK); builder overlay at largest std: 0.53 s, loss 543.0M vs H1s4 467.2M (one quarter, not a verdict); H2s4b e8a8d91 on s4-h2b (from f31a9dc; 252 OK; matched timing 0.253/0.183 s vs H3s4 0.176/0.220 s); DROP e8a8d91: every candidate /plans timed out at 30 s (8/8 runs, load 3.2-5.7; hang); miss 1; designer diagnosing |
| WI-4.7 POST /plans service-side perf (X15) | builder | worktree run/wt-s4-perf from 81e805d; store/history/api | X15 | profiled: service side 0.01-0.05 s; planner 0.27-0.73 s at largest (load 5-6). No s4-perf commit. D26: identity memo (patch run/s4-perf-planner-state-memo.patch, 0.76->0.60 s, 0 diffs/270 calls) on main after H1s4 KEEP; H3s4 cap/prune (builder) |
| H3s4 shared closing-set searches by state, newest first, pair-local prune (no cap) | builder | s4-h3 | X17, X15 | KEEP cca2255 vs H1s4 (5 seeds, 20/20 load-eligible): std 102.54M->98.35M (-4.08%), shared 124.02M->117.71M (-5.09%), stag 114.45M->109.88M (-3.99%), int 151.12M->144.98M (-4.06%); 0 viol.; max plan 0.738 s; merged 8afb2dc (planner == cca2255, lead-checked; 251 OK) |
| H4s4 price candidates by chance the upgrade takes effect (recent unconfirmed plans, team) | builder | s4-h4 from f31a9dc; planner.py + Store.planner_view | X17 | d34702a (258 OK; fuzz 16k 0 viol.; worst plan 0.20 s largest; constants from unseen seed 7: fresh 90, retry 55, cut team x40 %); screen (2 seeds) improves all: +4.52/+1.67/+4.16/+6.18 %, 0 viol., max 0.533 s -> 5-seed run (D28); baseline f31a9dc had one 1.096 s plan (int s1), load asked |
| WI-4.5/4.6 probes, final gate | verifier | outside repo | X0-X18 | coverage-s4.md being prepared |

## Open requests
- builder: idle until H4s4 verdict (merges on KEEP)
- designer: H2s4c on s4-h2c from f31a9dc (bounded portfolio node budget + greedy fill; hang cause: unbounded DFS with deps checks, day 4 std largest); measured after H4s4
- co-lead: H4s4 d34702a vs f31a9dc (screen, then 5 seeds); then H2s4c
- verifier: X5-X7, X12 covered (timeline 26/26 + oracle); X18 static 6/6 (Docker build + dashboard in gate); probe_s4_accepted (X16/X11) 9/9 PASS on 81e805d
- auditor: coverage done (X19 retry contract added)

## Decisions (still binding)
- D28 Screen passes when every profile improves (gain > 0) with 0 failures/violations and plans < 1 s (mandate: full measurement on those that improve); >= 2 % per profile is the KEEP test on 5-seed means.
- D27 Load eligibility (G1) matters only for a timing FAIL: losses are deterministic and load only slows plans, so a pass on time under load > 8 stands; no rerun.
- D26 Plan time is planner-bound (H1s4 up to 0.73 s at largest standard, in-process, load 5-6): apply builder's identity-preserving closing-set state memo after the H1s4 verdict (not a hypothesis: 0 plan diffs); deterministic cap/prune is H3s4 (changes plans, measured).
- D25/D25a Planner budget unit test is an internal margin (spec limit 1 s is checked per request in the gate): best of 3 < 0.5 s at the same volume (0.3 s flaked at 0.301/0.411 s under load).
- D21-D24 stage 4 (run/s4-plan.md): withdrawn precedence; not_exposed at highest day; late scan keeps highest day; known cutoff by global acceptance seq then (day, seq) replay (co-lead objection).
- Retro G1-G5 (run/s3-retro.md) applied from stage 4: all five adopted (G2 not applied retroactively to stage 3: its gate already passed on a frozen sha).
- D20a Load comes from another project's video render (not ours, not stopped), so < 4 may never occur: timing runs start at 1-min load <= 8 (= cores), recorded per run; a >1 s request during recorded load > 8 is re-run once at <= 8 (final); >1 s at <= 8 is FAIL.
- D15-D20 (stage 3, closed; full text in git history of this file): baseline extended timeout for loss only (D17); room-built tools only (D18); stop rule counted time-only DROP (D19, revised by G2); 1.03 s judged contention on quiet re-run (D20). D16 path-id 404 before as_of validation.
- D0 Built from scratch in this room. D1 Python 3.12 stdlib + one state lock. D2 fsynced journal before reply.
- D4/R38 HMAC-signed export, fixed key + format version. D5 Idempotency-Key checked at body step.
- D8 Plans judged by tests/plan_rules.check_plan (rule 3/4), never by equality with a starting policy.
- D12 Stage-1 import replays byte-identical to what s1-final sent. D13 A stage's starting policy is a baseline, not a requirement.
- Hypothesis loop: screen 2 seeds, full 5 seeds, KEEP needs ≥2% mean gain per profile, 0 check_plan failures, plan <1 s;
  stop after 2 misses in a row; author never judges its own hypothesis (co-lead measures); isolated branches from best-kept sha.
- Verification independence: the final gate is run by the verifier only, never by the author of the code under test.
- Retro A1-A7, B1-B6 (s2-plan.md) still apply; co-lead stage-2 retro C1-C3 (s3-plan.md) applied: no close with PARTIAL/PLANNED rows; previous-stage Docker import from the start; reproduce before calling a product defect. Auditor retro F2-F7 applied; F1 applied as non-blocking (mandate: never hold dispatch for the auditor).

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none. Live holder announcements in the room take precedence over this line.
