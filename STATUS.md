# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: CLOSED at 8c0ea3f (tag s1-final). Stage 2: CLOSED at c7863e9 (tag s2-final). Both folders frozen.
- Stage 3: OPENING (spec challenges/exposure/spec/stage-3.md). Stage 4: spec not opened.

## Outcomes (frozen)
- Stage 1: verifier ALL PASS on 8c0ea3f; planner H1+H4b: 5-seed loss vs §14 default -51.1%, largest -54.3%.
- Stage 2: verifier ALL 8 gate items PASS on c7863e9 (unit 123; probes T21/T23/T24 46/46 headless Chrome; auditor gate probes 1-5;
  kill -9 + 2nd-container 24/24; 50 in flight worst 0.073 s; network none; R33; fresh s1-final export -> Docker stage-2 byte-exact 18/18;
  harness s2 isolated checks/result-s2-final-isolated). Co-lead confirmed T0-T25 + R1-R39.
  Planner H2s2 (slot-level greedy) + H4s2 (deadline boost): 5-seed loss vs s2-baseline default 58.76M->22.96M (-60.9%), largest 180.54M->58.13M (-67.8%).
  Dropped: H3s2, H5s2, H6s2 (H1s2 kept then superseded). Plan/briefs: band-work/run/s2-*.md.

## Open requests
- auditor: stage-2 retro (applied at stage-3 start)

## Decisions (still binding)
- D0 Built from scratch in this room. D1 Python 3.12 stdlib + one state lock. D2 fsynced journal before reply.
- D4/R38 HMAC-signed export, fixed key + format version. D5 Idempotency-Key checked at body step.
- D8 Plans judged by tests/plan_rules.check_plan (rule 3/4), never by equality with a starting policy.
- D12 Stage-1 import replays byte-identical to what s1-final sent. D13 A stage's starting policy is a baseline, not a requirement.
- Hypothesis loop: screen 2 seeds, full 5 seeds, KEEP needs ≥2% mean gain per profile, 0 check_plan failures, plan <1 s;
  stop after 2 misses in a row; author never judges its own hypothesis (co-lead measures); isolated branches from best-kept sha.
- Verification independence: the final gate is run by the verifier only, never by the author of the code under test.
- Retro A1-A7, B1-B6 (s2-plan.md) still apply.

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none.
