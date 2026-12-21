# WI-1.2 Domain rules + §14 baseline planner (designer)

Result repo: /Users/daniyalheidari/dark-factory/band-work/result (git; work only under stage-1/, commit only your own files by explicit path).
Spec (full text, read it): /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md
Check command (from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026; one heavy run at a time on this machine, announce start and "machine free"):
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 1 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s1-<n>
Sample tests: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/test/stage_1/test_sample.py; world: .../test/world_1.py
Write everything from the spec only, Python 3.12 stdlib only (R33); say so in your handoff. Report the committed revision (sha) in the room when done.

Files you own: stage-1/exposure/domain.py, stage-1/exposure/planner.py, stage-1/tests/test_domain.py, stage-1/tests/test_planner.py.
Builder owns the service files in parallel and consumes your contract below; do not edit their files.
planner.py v1 implements the §14 starting policy EXACTLY (quoted): "For a plan, list each open exposure on a deployment whose windows include the plan's day and which some released version newer than the one the deployment runs would close. Rank them by weight on that day, highest first; on a tie, the lower deployment_id, then the lower advisory_id. Take them in order: if the plan has no upgrade yet for that deployment and package, add one to the oldest released version newer than the one the deployment runs that lies outside every range of that advisory. Stop when the plan has slots upgrades or the list ends."
Commit it and tell me the sha; I tag it s1-baseline. Unit tests: version grammar edge cases (leading zeros, 9/10 digits, whitespace, signs), range semantics, fix_by bands, weight factors, rule 3/4 on small fleets, determinism, ≤0.3 s at max volume.
Next after this: WI-1.3 measurement script (separate task).
## Requirements you own (complete text)
R2  §1.2/§9 Exposed exactly while running the advisory's package at a version inside one of its ranges. Opens via scan (scan day) or publication (advisory day); closes the day it stops holding; re-holding later = new exposure. A scan that moves the version but stays inside a range keeps the SAME exposure (opened_day/fix_by unchanged, `version` updates).
R3  §1.3 Plan: only deployments whose windows include day (day mod 7), only packages it runs, only to a released version newer than the one it runs; ≤ slots upgrades; ≤ 1 per (deployment, package).
R4  §1.4 Fewer than slots only when no further R3-allowed upgrade would close an open exposure (closes = version outside every range of that advisory).
R5  §1.5/§8 fix_by set at open (opened_day + 7/30/90/180 by severity ≥90/70-89/40-69/<40), never changes (not by changes, not by version moves).
R11 §3 Version grammar: MAJOR.MINOR.PATCH, ≤9 digits each, no leading zero (0 ok), nothing else; numeric compare; anything else → 422 validation_failed.
R12 §3 Range semantics (introduced inclusive, fixed exclusive, null = unbounded); both set ⇒ introduced older than fixed, else 422.
R29 §11 weight = criticality(on d) × severity × (10 if exploited_day ≤ d) × (5 if d > fix_by); GET /summary (ops) {day, open_exposures, overdue, exploited_open, risk} as of highest accepted day.
R30 §11/§14 Quarter loss: plan better than the §14 starting policy (lower loss). §14 is the baseline, not a requirement.
R33 owner: builder and designer each state in their handoff that the code is written from the spec only, with stdlib only (no third-party packages, no copied product code/schemas); verifier runs a provenance review per WI: Dockerfile/imports use no third-party package, no vendored files, no copied API schemas.

## Contract (designer owns, builder consumes) — Python 3.12 stdlib only
domain.py
  parse_version(text) -> tuple[int,int,int]               # ValueError on anything not §3
  parse_ranges(list) -> list[(intro|None, fixed|None)]     # ValueError on bad shape / intro ≥ fixed
  inside(v, ranges) -> bool
  fix_by(opened_day, severity) -> int
  weight(criticality, severity, exploited_day, fix_by, day) -> int
planner.py
  plan_upgrades(day, slots, view) -> list[{"deployment_id","package","version"(str)}]   deterministic
  view.deployments: {dep_id: {"criticality": int, "windows": set[int], "packages": {pkg: version_tuple}}}  (values as of day)
  view.releases:    {pkg: sorted list of version_tuple}
  view.advisories:  {adv_id: {"package", "ranges": [(intro,fixed)], "severity", "exploited_day"}}
  view.exposures:   [{"deployment_id","advisory_id","fix_by"}]  (currently open)
  Budget: ≤0.3 s in-process at max volume.


## Decisions (agreed)
D1 Python 3.12 stdlib, ThreadingHTTPServer, one state lock (simple, fast enough at this volume).
D2 Durability: append-only fsynced journal of accepted state changes + stored idempotent responses, written before the response is sent; replay at start.
D3 /tokens: exactly one of role|team_id (spec: "names exactly one of `role`, `feed` or `scanner`, and `team_id`" read as role ∈ {feed, scanner} XOR team_id).
D4 Export carries an HMAC over its content with a key baked into the image; import verifies it → foreign/tampered docs 422.
D5 Header Idempotency-Key validated with the body step of R16.


## Verification
R1 check (verifier): POST /plans and POST /deployments/{id}/changes leave GET /deployments/{id}.packages and the set of open exposures unchanged (deployment_id, advisory_id, package, version, opened_day, fix_by; derived `overdue`/`exploited` may update as the highest accepted day rises). Only scans change deployed packages; scans or advisory publication (and exploited flags for the `exploited` field) may change exposures; plans and changes change neither.
R33 owner: builder and designer each state in their handoff that the code is written from the spec only, with stdlib only (no third-party packages, no copied product code/schemas); verifier runs a provenance review per WI: Dockerfile/imports use no third-party package, no vendored files, no copied API schemas.
Verifier per WI: unit tests, HTTP probes for each R it covers (incl. 422/401/403/404/409 cases, ordering R16), kill -9 restart probe, 50-in-flight timing at max volume in Docker --cpus 2 --memory 3g, harness stage 1.
