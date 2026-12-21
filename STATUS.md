# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: CLOSED at 8c0ea3f (tag s1-final). stage-1/ is frozen.
- Stage 2: OPENING (spec challenges/exposure/spec/stage-2.md). Stages 3-4: specs not opened.

## Outcomes (frozen)
- Stage 1: verifier ALL PASS on 8c0ea3f (unit 70, HTTP 117/117, kill -9, 50 in flight worst 0.106 s,
  2nd-container import, auditor gaps 1-5, R33, harness s1 pass -> checks/result-s1-final). Co-lead confirmed R1-R39.
  Planner H1 + H4b: 5-seed mean loss vs §14 default 71.74M -> 35.12M (-51.1%), largest 228.38M -> 104.38M (-54.3%).
  Dropped: H2 (+14%/+16% vs H1), H3 (+2.6%/+2.1%). Plan/brief files: band-work/run/s1-*.md.

## Open requests
- auditor: stage-1 retro (proposals applied at stage-2 start)

## Decisions (still binding)
- D0 Built from scratch in this room; nothing copied from practice runs.
- D1 Python 3.12 stdlib + one state lock. D2 fsynced journal before reply. D3 /tokens role XOR team_id.
- D4/R38 HMAC-signed export, fixed key + format version. D5 Idempotency-Key checked at body step.
- D8 Plans are judged by tests/plan_rules.check_plan (rule 3/4), never by equality with §14.
- Hypothesis loop: screen 2 seeds, full 5 seeds, KEEP needs ≥2% mean gain, 0 check_plan failures, plan <1 s;
  stop after 2 misses in a row; author never judges its own hypothesis (co-lead measures).
- Work in worktrees for hypotheses; lead merges kept branches with --no-ff.

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none.
