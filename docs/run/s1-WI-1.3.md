# WI-1.3 Measurement script (designer, after WI-1.2)

Result repo: /Users/daniyalheidari/dark-factory/band-work/result (git; work only under stage-1/, commit only your own files by explicit path).
Spec (full text, read it): /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md
Check command (from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026; one heavy run at a time on this machine, announce start and "machine free"):
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 1 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s1-<n>
Sample tests: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/test/stage_1/test_sample.py; world: .../test/world_1.py
Write everything from the spec only, Python 3.12 stdlib only (R33); say so in your handoff. Report the committed revision (sha) in the room when done.

Build OUTSIDE the result repo at /Users/daniyalheidari/dark-factory/band-work/run/measure/ a script that builds (or runs locally) a given revision of stage-1 and plays world_1 quarters against it (make_quarter(seed) + World from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/test/world_1.py), for ≥5 seeds and every named variant/profile world_1 offers, reporting per-seed loss and the mean, for the given revision and for the s1-baseline tag. Options: --rev <sha>, --seeds 1,2 (screen mode), output JSON + a one-line summary. Report any WorldError (rule violation) as a failure. Document usage in measure/README.md.
## Requirements you own (complete text)
R30 §11/§14 Quarter loss: plan better than the §14 starting policy (lower loss). §14 is the baseline, not a requirement.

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
