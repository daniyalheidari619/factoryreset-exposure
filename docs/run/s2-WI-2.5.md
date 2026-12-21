# WI-2.5 Stage-2 measurement (designer)

Build OUTSIDE the result repo, next to run/measure/measure.py: run/measure/measure2.py (+ README section), driving
/Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/test/world_2.py against committed stage-2/ source of a given revision.
- ≥5 seeds (default 1-5) × every named profile/variant world_2 offers; per-seed loss, per-profile mean; --seeds 1,2 screen mode.
- --rev <sha> (candidate) and --baseline-ref <sha> (default: tag s2-baseline, the T17 starting policy; overlay planner.py only, as in stage 1).
- Every /plans response checked with stage-2 tests/plan_rules.check_plan (slot counting, yanks, freezes) pinned at a reviewed revision (s2-baseline's) so a candidate cannot change its own checker; any violation or WorldError = failure, non-zero exit.
- JSON artifact: per-seed losses, checker outcomes, plan_seconds_max, exact command and revisions (retro A5).
Requirement T18 (stage-2 plan): quarter loss (§11) better than the T17 starting policy on world_2.
Until s2-baseline exists, develop against the current main; post the path and a baseline screen once s2-baseline is tagged.
