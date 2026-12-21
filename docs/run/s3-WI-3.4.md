# WI-3.4 V11 baseline planner + check_plan V4/V5 (designer) — and WI-3.5 measure3 after it

Repo /Users/daniyalheidari/dark-factory/band-work/result, folder stage-3/. Files you own: stage-3/exposure/planner.py, stage-3/tests/test_planner.py,
stage-3/tests/plan_rules.py (and deps.py if you extend it). Python 3.12 stdlib only, from the spec. Commit planner.py on its own so lead tags s3-baseline.

Requirements (complete text in run/s3-plan.md and run/s3-amendments.md):
- V4 rule 3 third sentence (requirements of and on upgraded packages hold after the deployment's upgrades together) + W3 holds-cases
  (required package not run / never released → not allowed; untouched pre-existing violations never block).
- V5 rule 4 with SETS + W1/W1a: a set S of one deployment counts when rule 3 holds for (that deployment's plan upgrades ∪ S) and the plan-wide slot
  cost (joining an existing same-version shared slot costs 0) stays within slots. Your committed closing_sets (24da6b6) works per deployment with no plan
  context: add the plan context (wrapper or parameters) here, with tests: an existing plan upgrade makes a set invalid; spec example 3 slots → set,
  2 slots → none; shared-slot join costs 0.
- V11 baseline EXACTLY, with W2 walk semantics (a walk goes through the whole list; re-walk if it added anything; when a walk adds nothing, add the
  first listed exposure's minimal rule-3-allowed set, then walk again; stop when none) and W2a tie-break (fewest upgrades, fewest new slots, then the
  sorted (ecosystem, package, version_key) list lexicographically). Stage-2 conditions remain: windows, freezes, yanks, slot sharing, release text.
- check_plan(day, slots, view, upgrades): V4 + V5 + all stage-2 rule-3 clauses, with a negative control per clause (incl. upgrade alone breaking a
  requirement, libz 2.0.0 with worker 2.0.0, required package not run, underfilled plan when a set exists) and positive controls (unrelated pre-existing
  violation accepted; 2-slot spec case underfill accepted).
- Budget: plan ≤ 0.3 s at max volume (world_3 largest per profile); report timing.
WI-3.5 next: run/measure/measure3.py for world_3 (PROFILES standard, shared, staggered), 5 seeds, baseline = s3-baseline overlaying planner.py (+deps.py
if changed), check_plan pinned at s3-baseline, JSON with command/revisions/plan_seconds_max.
