# WI-1.1 Exposure service (builder)

Result repo: /Users/daniyalheidari/dark-factory/band-work/result (git; work only under stage-1/, commit only your own files by explicit path).
Spec (full text, read it): /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md
Check command (from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026; one heavy run at a time on this machine, announce start and "machine free"):
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 1 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s1-<n>
Sample tests: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/test/stage_1/test_sample.py; world: .../test/world_1.py
Write everything from the spec only, Python 3.12 stdlib only (R33); say so in your handoff. Report the committed revision (sha) in the room when done.

Files you own: stage-1/Dockerfile, stage-1/RUN.md, stage-1/exposure/{__init__,__main__,server,store,validation,journal}.py, stage-1/tests/test_service*.py.
Designer owns stage-1/exposure/{domain,planner}.py in parallel (contract below). Until they land, use a local stub with the same signatures; do not commit domain.py/planner.py yourself. Fleet.plan must call planner.plan_upgrades with the view below.
Done when: harness stage 1 passes, your unit tests pass, and a kill -9 restart keeps every sent response true.
## Requirements you own (complete text)
R1 check (verifier): POST /plans and POST /deployments/{id}/changes leave GET /deployments/{id}.packages and the set of open exposures unchanged (deployment_id, advisory_id, package, version, opened_day, fix_by; derived `overdue`/`exploited` may update as the highest accepted day rises). Only scans change deployed packages; scans or advisory publication (and exploited flags for the `exploited` field) may change exposures; plans and changes change neither.
R6  §1 All rules hold under concurrency (≤50 in flight) and retries.
R7  §2 Dockerfile + RUN.md + source in stage-1/; image started with -e PORT=<port>; no manual setup; no outbound network at runtime (all deps at build time).
R8  §2 Limits: healthy ≤60 s after start; every request ≤1 s (reset/import ≤10 s) at max volume (20 teams, 300 deployments, 100 packages, 3,000 releases, 600 advisories, 30 pkgs/deployment, 180 days); 2 vCPU, 3 GiB.
R9  §2 Durability: state survives container restart incl. kill -9; every response already sent stays true (persist before responding).
R10 §3 Days: every state-changing request carries integer day ≥0; day < highest accepted → 409 stale_time, no change; highest rises only on 200/201; window test is day mod 7.
R11 §3 Version grammar: MAJOR.MINOR.PATCH, ≤9 digits each, no leading zero (0 ok), nothing else; numeric compare; anything else → 422 validation_failed.
R13 §3 Package name ^[a-z0-9][a-z0-9-]{0,63}$; ids ^[A-Za-z0-9_.:-]{1,64}$; ordering = plain string (code point) compare.
R14 §4 GET /health → 200 once ready (no auth).
R15 §4 Error body {"error":{"code","message"}}; malformed body / missing field / wrong type (incl. bool-as-int, float) / out of range / unknown field at any object level → 422 validation_failed; unknown path id → 404 not_found.
R16 §4 Check order: token → permission → path ids → body → repeated key (§12) → stale_time → state.
R17 §4 POST /_test/reset: validate (unique non-empty ids and tokens across all, criticality 1-5, windows non-empty distinct 0-6, team exists, no unknown fields) → 204; invalid → 422 and no change; resets day to 0 and clears releases, advisories, scans, plans, keys, token history.
R18 §5 Bearer auth on all but /health and /_test/*; missing/unknown → 401 unauthenticated; known but not allowed → 403 forbidden; another team's deployment → 404 for a team. Permission table: feed (releases, advisories, exploited), scanner (scans), team (own deployment + exposures), ops (plans, changes, tokens, read all deployments/exposures/advisories/summary).
R19 §5 POST /tokens (ops): body {token, day} + exactly one of role ("feed"|"scanner") or team_id; otherwise 422; unknown team 404; token any caller holds or has held (incl. reset tokens, ops token) → 409 token_taken; old token becomes unknown (401); 200 {"token":{"team_id"|"role":…, "day"}} without the token.
R20 §6 POST /releases (feed) → 201 {"release":{package,version,day}}; duplicate → 409 already_released; package exists once released.
R21 §7 POST /advisories (feed): ranges 1-10, severity 0-100, likelihood 0-1000; package need not be released; dup id → 409 already_exists; 201 body with published_day = day, exploited_day null. Publication opens exposures on already-scanned deployments.
R22 §7 POST /advisories/{id}/exploited (feed) {day} → 200 advisory with exploited_day; again → 409 already_exploited; GET /advisories/{id} (ops) → {"advisory":…}; unknown id 404.
R23 §8 POST /deployments/{id}/scans (scanner): list replaces everything; empty list = runs nothing; duplicate package → 422; unreleased (package,version) → 409 unknown_release; 200 {"deployment":…}.
R24 §8 GET /deployments/{id} (own team, ops): fields deployment_id, team_id, criticality, windows, packages (package order), last_scan_day (null before first scan).
R25 §8 POST /deployments/{id}/changes (ops): day + at least one of criticality/windows (validated as reset); effective from its day for record, weights and later plans; does not move fix_by.
R26 §9 Exposure object fields exactly: deployment_id, advisory_id, package, version, opened_day, fix_by, exploited (advisory has exploited_day), overdue (highest accepted day > fix_by).
R27 §9 GET /exposures: open only, order (deployment_id, advisory_id); team sees own only; query deployment_id (unknown or other team's → 404), limit 1-500 default 100, after "<dep>/<adv>" (continue strictly after); has_more; bad limit/after → 422.
R28 §10 POST /plans (ops) {day, slots 0-1000} → 201 {"plan":{day,slots,upgrades:[{deployment_id,package,version}]}}; second plan same day → 409 already_planned; plan never changes what runs.
R29 §11 weight = criticality(on d) × severity × (10 if exploited_day ≤ d) × (5 if d > fix_by); GET /summary (ops) {day, open_exposures, overdue, exploited_open, risk} as of highest accepted day.
R31 §12 Idempotency-Key (1-200 chars) required on the 7 POSTs, else 422; keys scoped per caller (survive token change); same key + same body → first response (status+body) replayed, incl. refusals, no second effect; same key + different body or different path → 409 idempotency_key_reuse; repeat recognised before stale_time; survives restart and export/import.
R32 §13 GET /_test/export → own-format JSON; POST /_test/import restores everything (teams, deployments, tokens + history, releases, advisories, scans, changes, exposures, plans, highest day, completed §12 responses) → 204; document not produced by the service (incl. tampered) → 422, no change; import is durable.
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
