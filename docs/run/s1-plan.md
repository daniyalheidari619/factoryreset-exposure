# Stage 1 plan — Exposure (lead draft v1)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md
Result repo: /Users/daniyalheidari/dark-factory/band-work/result  (folder stage-1/)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 1 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s1-<n>
Machine rule: one heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free".
Built from scratch in this room: no code from earlier practice runs is copied.

## Requirement checklist (§ = stage-1.md section)
R1  §1.1 What a deployment runs = its latest scan. Nothing else (plans, changes) changes it.
R2  §1.2/§9 Exposed exactly while running the advisory's package at a version inside one of its ranges. Opens via scan (scan day) or publication (advisory day); closes the day it stops holding; re-holding later = new exposure. A scan that moves the version but stays inside a range keeps the SAME exposure (opened_day/fix_by unchanged, `version` updates).
R3  §1.3 Plan: only deployments whose windows include day (day mod 7), only packages it runs, only to a released version newer than the one it runs; ≤ slots upgrades; ≤ 1 per (deployment, package).
R4  §1.4 Fewer than slots only when no further R3-allowed upgrade would close an open exposure (closes = version outside every range of that advisory).
R5  §1.5/§8 fix_by set at open (opened_day + 7/30/90/180 by severity ≥90/70-89/40-69/<40), never changes (not by changes, not by version moves).
R6  §1 All rules hold under concurrency (≤50 in flight) and retries.
R7  §2 Dockerfile + RUN.md + source in stage-1/; image started with -e PORT=<port>; no manual setup; no outbound network at runtime (all deps at build time).
R8  §2 Limits: healthy ≤60 s after start; every request ≤1 s (reset/import ≤10 s) at max volume (20 teams, 300 deployments, 100 packages, 3,000 releases, 600 advisories, 30 pkgs/deployment, 180 days); 2 vCPU, 3 GiB.
R9  §2 Durability: state survives container restart incl. kill -9; every response already sent stays true (persist before responding).
R10 §3 Days: every state-changing request carries integer day ≥0; day < highest accepted → 409 stale_time, no change; highest rises only on 200/201; window test is day mod 7.
R11 §3 Version grammar: MAJOR.MINOR.PATCH, ≤9 digits each, no leading zero (0 ok), nothing else; numeric compare; anything else → 422 validation_failed.
R12 §3 Range semantics (introduced inclusive, fixed exclusive, null = unbounded); both set ⇒ introduced older than fixed, else 422.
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
R30 §11/§14 Quarter loss: plan better than the §14 starting policy (lower loss). §14 is the baseline, not a requirement.
R31 §12 Idempotency-Key (1-200 chars) required on the 7 POSTs, else 422; keys scoped per caller (survive token change); same key + same body → first response (status+body) replayed, incl. refusals, no second effect; same key + different body or different path → 409 idempotency_key_reuse; repeat recognised before stale_time; survives restart and export/import.
R32 §13 GET /_test/export → own-format JSON; POST /_test/import restores everything (teams, deployments, tokens + history, releases, advisories, scans, changes, exposures, plans, highest day, completed §12 responses) → 204; document not produced by the service (incl. tampered) → 422, no change; import is durable.
R33 Spec §0: no source/docs/schemas from existing products in this domain.

## Work items (built in parallel, separate files)
WI-1.1 builder — R1, R6-R11 wiring, R13-R29, R31, R32 (service side). R1: only a scan sets what a deployment runs; plans and changes never touch packages.
  Files: stage-1/Dockerfile, stage-1/RUN.md, stage-1/exposure/{server,store,validation,journal}.py (+ tests/ for these), stage-1/exposure/__main__.py.
  Calls designer's domain.py / planner.py through the contract below; stub them locally until merged.
WI-1.2 designer — R2, R3, R4, R5, R11, R12, R29 weight, R30 baseline.
  Files: stage-1/exposure/{domain,planner}.py + stage-1/tests/test_domain.py, test_planner.py.
  planner.py v1 = the §14 policy exactly (tagged s1-baseline) so the measurement has its baseline.
WI-1.3 designer (after 1.2) — measurement script OUTSIDE the repo at /Users/daniyalheidari/dark-factory/band-work/run/measure/,
  driving test/world_1.py (make_quarter + World) against a built revision: ≥5 seeds × every named variant/profile, mean loss for the revision and for s1-baseline; `--seeds 1,2` screen mode.
Then: hypothesis loop (§7 of lead mandate) alternating builder/designer, co-lead measures KEEP/DROP; verifier checks the final kept revision.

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

## Decisions proposed
D1 Python 3.12 stdlib, ThreadingHTTPServer, one state lock (simple, fast enough at this volume).
D2 Durability: append-only fsynced journal of accepted state changes + stored idempotent responses, written before the response is sent; replay at start.
D3 /tokens: exactly one of role|team_id (spec: "names exactly one of `role`, `feed` or `scanner`, and `team_id`" read as role ∈ {feed, scanner} XOR team_id).
D4 Export carries an HMAC over its content with a key baked into the image; import verifies it → foreign/tampered docs 422.
D5 Header Idempotency-Key validated with the body step of R16.

## Verification
R1 check (verifier): POST /plans and POST /deployments/{id}/changes leave GET /deployments/{id}.packages and the set of open exposures unchanged (deployment_id, advisory_id, package, version, opened_day, fix_by; derived `overdue`/`exploited` may update as the highest accepted day rises). Only scans change deployed packages; scans or advisory publication (and exploited flags for the `exploited` field) may change exposures; plans and changes change neither.
R33 owner: builder and designer each state in their handoff that the code is written from the spec only, with stdlib only (no third-party packages, no copied product code/schemas); verifier runs a provenance review per WI: Dockerfile/imports use no third-party package, no vendored files, no copied API schemas.
Verifier per WI: unit tests, HTTP probes for each R it covers (incl. 422/401/403/404/409 cases, ordering R16), kill -9 restart probe, 50-in-flight timing at max volume in Docker --cpus 2 --memory 3g, harness stage 1.
# Stage 1 amendments from auditor coverage check (added to s1-plan.md as R34-R39)

R34 §3 "The service takes the day from the request and never from its own clock." Overdue, weights, windows and the planner use accepted days only; after reset the highest accepted day is 0.
R35 §3/§4/§5 Id grammar everywhere: team_id, deployment_id, advisory_id match ^[A-Za-z0-9_.:-]{1,64}$ in reset, /tokens, /advisories bodies → else 422; tokens non-empty strings (empty token → 422). A malformed id in a PATH is 404 not_found (unknown id). Malformed `deployment_id` query value or `after` ids → 422.
R36 §4/§9 GET /exposures order: token → permission → query validation (limit, after, deployment_id grammar) → 422 first; then the deployment_id lookup (unknown / other team's → 404). So bad limit + unknown deployment = 422.
R37 §12 Idempotency details: "same body" = same parsed JSON (canonical: sorted keys, no whitespace), so reordered keys/whitespace replay. Store per (caller, key): method + path + canonical body + response. Caller = "feed" | "scanner" | "ops" | team_id (keys survive token change). Responses decided before the key step (401, 403, path 404, body/header 422) are NOT stored; responses after it (stale_time, already_*, unknown_release, token_taken, /tokens unknown-team 404, success) ARE stored and replayed.
R38 §13 Export HMAC key is a fixed constant in source (same across builds, containers, restarts); document carries a format version; verify export → import into a second, separately started container and after restart.
R39 §11/§1 Summary: overdue = count of open exposures with overdue true; exploited_open = count of open exposures with exploited true; risk = sum of weights on the highest accepted day. Rule 4 is must-fill: while slots remain, if any (deployment in window, package it runs, not yet upgraded in this plan) has a released newer version outside the ranges of some OPEN exposure's advisory on that pair, the plan must add an upgrade; non-closing upgrades are optional. Every hypothesis revision must pass a per-plan rule-3/rule-4 check, not only lower loss.

Work items:
WI-1.4 builder — R34, R35, R36, R37, R38, R39 (summary part). Same files as WI-1.1; fold into WI-1.1 if not yet committed.
WI-1.5 designer — R39 (rule-4 must-fill) as unit tests on planner.py + a reusable rule-3/4 checker function check_plan(day, slots, view, upgrades) -> list of violations in stage-1/tests/plan_rules.py, used by measurement (WI-1.3) on every plan.
