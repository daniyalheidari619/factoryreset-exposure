# Stage 2 plan — Exposure: ecosystems and the dashboard (lead draft v1)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-2.md (read it in full)
Earlier spec (still applies): .../spec/stage-1.md; stage-1 checklist R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-2/ (stage-1/ is frozen at s1-final 8c0ea3f; never edit it)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 2 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s2-<n>
Sample tests: .../test/stage_2/test_sample.py; world: .../test/world_2.py. One heavy run at a time.

## Requirement checklist (stage 2; "pkg" = (ecosystem, name) everywhere)
T0  All stage-1 requirements R1-R39 keep holding, with package meaning (ecosystem, name) (§ intro: "Wherever §1-§14 speak of a package, they mean a package in its ecosystem").
T1  Ecosystems plain|wren|heron|crane. Optional "ecosystem" on a release, an advisory, each scan `packages` entry, a yank; absent = plain; any other value → 422. libz in wren ≠ libz in crane; a deployment may run both.
T2  Every record that names a package carries "ecosystem" beside it: release, advisory, deployment `packages` entries, exposure, plan upgrades, yank (field shapes exactly as the spec examples).
T3  Deployment `packages` ordered by ecosystem name, then package name (string compare).
T4  GET /exposures optional `ecosystem` query: only that ecosystem's exposures; any other value → 422 (query validation before the deployment lookup, as R36).
T5  Versions per ecosystem; text not a version of that ecosystem or longer than 64 chars → 422 (release, range bounds, scan, yank). Range bounds parse in the advisory's ecosystem; introduced older than fixed under that order.
T6  "Same version" = neither older; every comparison uses the ecosystem order; "released version" means the same version, not the same text (scan "2.0.0" matches heron release "2.0"; re-release of a same version → 409 already_released; yank of "2.0.0" finds release "2.0").
T7  Records keep version text as written: release as released, ranges as published, deployment packages and exposure `version` as the latest scan wrote them, an upgrade as the plan wrote it (plans name the release as it was released).
T8  plain = §3 (MAJOR.MINOR.PATCH, numbers, component-wise).
T9  wren grammar+order (pre-release numeric ids are numbers without leading zero; no pre-release > pre-release; id-by-id compare; a numeric identifier is NEWER than an alphanumeric one (1.0.0-1 > 1.0.0-a); shorter prefix older; build metadata ignored).
T10 heron grammar+order (epoch!, 1-5 release numbers, ≤1 suffix a/b/rc N or .postN/.devN; zero-padded release compare; .dev < a < b < rc < none < .post; same kind by number).
T11 crane grammar+order (epoch:, upstream starts with digit, chars [0-9A-Za-z.+~], digit runs ≤9 with leading zeros allowed, optional -revision default "0"; run-split compare; ~ < end < letters < . < +).
T12 Plans count slots: upgrades of one wren/heron/crane package to the same version share one slot across deployments; each plain upgrade is its own slot. Rule 3: ≤ slots SLOTS, ≤1 upgrade per (deployment, pkg). Rule 4: fewer than slots SLOTS only when no further allowed upgrade would close an open exposure.
T13 POST /yanks (feed) {ecosystem?, package, version, day} → 200 {"yank":{ecosystem,package,version as released,day}}; unreleased → 409 unknown_release; already yanked → 409 already_yanked; Idempotency-Key (§12), stale_time, export/import. From the yank on no plan upgrades to it (rule 3); scans may still report it.
T14 POST /freezes (team own deployments, ops) {deployment_id, from ≥ day, until ≥ from, day} → 201 {"freeze":{...}}; unknown / other team's deployment → 404; Idempotency-Key, stale_time, export/import. Frozen on every day from..until of each freeze: no plan upgrade of it on that day, whatever its windows.
T15 POST /_test/import also accepts a stage-1 export (all packages plain); the quarter continues; responses completed before the export replay exactly as they were (byte-identical stored bodies). Stage-2 exports still import; foreign docs still 422.
T16 GET /dashboard: no token; served by the service; loads nothing from any other host; all listed data-testids: dashboard-token, dashboard-open, dashboard-refresh (keeps token + filter), dashboard-error (visible with message when token is not the ops token, no fleet shown; absent/hidden otherwise), summary-day/-open-exposures/-overdue/-exploited-open/-risk (plain decimal integers), exposures-ecosystem select (5 options: "" + 4 ecosystems; choosing shows matching), exposures container whose children are the rows = first 50 of GET /exposures for the chosen ecosystem in order, exposure-{dep}/{adv} row, -package "heron libz", -version, -due (fix_by), -state (exploited > overdue > open). Before open succeeds no summary-*/exposure-* visible.
T17 Stage-2 starting policy (baseline, not a requirement): §14 per ecosystem, slots counted as T12, frozen deployments and yanked releases excluded; version = oldest closing release that keeps the plan within slots slots (joining an existing same-version slot costs nothing); exposures no such version closes are passed over and the walk continues to the end; upgrade names the release as released.
T18 Quarter loss (§11) better than T17 on world_2 (scored). 
T19 Delivery as stage 1: stage-2/ has its own Dockerfile, RUN.md, source; stdlib only, spec-only provenance (R33).

## Work items (parallel, separate files)
WI-2.0 builder — copy stage-1 @ s1-final into stage-2/ unchanged (one commit), first, before anything else.
WI-2.1 designer — exposure/versions.py: per-ecosystem parse/order (T5, T6, T8-T11) + tests/test_versions.py; domain.py range parsing per ecosystem. Contract below.
WI-2.2 builder — service: T1-T4, T6, T7, T13, T14, T15, T0 (api/store/validation/journal/transfer). Planner view per contract.
WI-2.3 designer (after WI-2.1) — dashboard: exposure/dashboard.py (+ route in server, one line, builder told) serving one self-contained HTML page with inline JS/CSS (T16) + tests.
WI-2.4 builder (after WI-2.2) — planner.py: T17 baseline exactly (tag s2-baseline) + tests/plan_rules.check_plan with slot counting, yanks, freezes (T12).
WI-2.5 designer (after WI-2.3) — measurement: extend run/measure to world_2 (measure2.py), all named profiles, ≥5 seeds, check_plan on every plan, plan_seconds_max, JSON with exact command + revisions.
Hypotheses (after s2-baseline + WI-2.5): H1s2 = port stage-1 kept planner (H1+H4b) with slot sharing; then alternate designer/builder; co-lead measures.

## Contract (designer owns versions.py/domain.py; builder consumes)
versions.py
  ECOSYSTEMS = ("crane", "heron", "plain", "wren")
  key(ecosystem, text) -> comparable tuple     # ValueError if not a version of that ecosystem or len(text) > 64
  same version  ⇔ key(a) == key(b);  older ⇔ key(a) < key(b)
domain.py
  parse_ranges(ecosystem, ranges) -> [(intro_key|None, fixed_key|None)]   # ValueError on bad shape / intro ≥ fixed
  inside(key, ranges), fix_by, weight unchanged
planner.plan_upgrades(day, slots, view) -> [{"deployment_id","ecosystem","package","version"(release text)}]
  view.deployments: {dep: {"criticality","windows","frozen": bool (on day),"packages": {(eco,pkg): key}}}
  view.releases:    {(eco,pkg): sorted [(key, text)]}  (yanked releases removed)
  view.advisories:  {adv: {"ecosystem","package","ranges":[(ik,fk)],"severity","exploited_day","likelihood","published_day"}}
  view.exposures:   [{"deployment_id","advisory_id","fix_by"}]

## Retro applied (co-lead's stage-1 retro)
A1 Measurement protocol frozen before experiments (STATUS: best-kept sha, seeds 1-5, all profiles, ≥2% gate, 0 checker failures, plan <1 s).
A2 Each hypothesis is an isolated branch from the current best-kept sha; parent recorded.
A3 Screen 2 seeds → full 5 only if both screen gates pass.  A4 Machine holder + queue in STATUS.
A5 Runner JSON holds per-seed losses, checker outcomes, plan_seconds_max, command and revisions.
A6 Probes assert normative invariants (check_plan), never a §14/T17 choice (D8).  A7 Final verification only on the merged frozen sha.

## Verification
Verifier per WI and at the end: R1-R39 carried to stage-2 (probe_http etc. against the stage-2 image), plus T1-T17 probes (each ecosystem's grammar/order edge cases incl. spec examples, same-version semantics, text preserved, slot sharing via check_plan, yanks, freezes, stage-1 export import into stage-2 with replay byte-identical, dashboard in a headless browser if available else DOM via HTTP + JS reading), kill -9, 50 in flight Docker --cpus 2 --memory 3g, --network none start, harness stage 2 (suites 1+2).

## Retro applied (auditor's stage-1 retro)
B1 Verifier keeps run/verify/coverage-s2.md: every T-id and carried R-id -> named automated check (positive + negative); each WI handoff lists uncovered ids.
B2 Plans judged by an independent checker with a negative control showing it rejects a bad plan (with D8).
B3 One shared probe file per requirement group with fixed fixtures/tokens (run/verify/), usable by auditor, builder and verifier.
B4 Every mutating probe also asserts: refusals change no state and no highest day; plans/changes never alter packages or open exposures.
B5 Hypotheses are gated by check_plan before any loss is read; timing recorded both in-process and over HTTP at max volume.
B6 Every stage's final gate includes kill -9 restart, second-container export/import, stored-refusal replay.
# Stage 2 amendments from auditor coverage check (T20-T25; full inputs/expected outputs in the auditor's room message of 2026-12-21 ~00:47)

T20 (T9) wren build metadata: identifiers [0-9A-Za-z-]+, all-digit build ids MAY have leading zeros / >9 digits ("Build metadata is ignored"); pre-release numeric ids must be numbers. 1.0.0+001.1234567890 accepted, same version as 1.0.0+01 (409 already_released on re-release); 1.0.0-01 and 1.0.0-1234567890 → 422. (Lead spot-check on versions.key at 7376281: already correct.)
T21 (T13/T14) Yanks and freezes follow R37 exactly: refusals after the key step (unknown_release, already_yanked, stale_time, freeze 404) are stored and replayed per caller (feed key survives a feed token rotation); body 422s (freeze from<day, until<from) are not stored; refusals never raise the highest day; 200/201 do. Feed on /freezes → 403; ops may freeze any team's deployment; another team's → 404.
T22 (T12-T14) Effect boundaries: yanked release never an upgrade target from the yank day on (plan picks the next closing release; if none, upgrades [] and rule 4 holds); scans may report a yanked release (200). Freeze from..until inclusive: plan on from-1 and until+1 may upgrade, on from and until may not; a frozen-only closure never forces a rule-4 upgrade.
T23 (T4) GET /exposures?ecosystem filters BEFORE ordering, `after` and `has_more` (has_more counts only matching exposures); combines with deployment_id; ecosystem="" or unknown → 422, validated before the deployment lookup (R36); permission before query (feed → 403).
T24 (T16) Dashboard checked in a real headless browser (the sample suite already uses page.locator): exactly 50 direct row children in order for >50 matching exposures; refresh keeps select + token and updates summary; bad token after a good one clears rows and shows dashboard-error with text; restoring the ops token hides the error; every browser request same-origin.
T25 (T15/T12) After stage-1 import every new read carries "ecosystem":"plain"; pre-export stored replays have no added field (D12: same status+JSON); plain upgrades cost one slot each; check_plan has negative controls for every rule-3 clause (window, frozen, yanked, not run, not newer, duplicate, slot overflow) and positive controls: any valid closing version accepted, underfill when only frozen/yanked/nonexistent closures remain, slot identity per (ecosystem, package, same version) - wren libz 2.0.0 on d1+d2 = 1 slot, crane libz 2.0.0 on d3 = another, plain libz 2.0.0 on d1+d2 = 2 slots.

Owners: verifier adds T20-T25 probes (T24 in a headless browser); builder folds T22 (frozen-only closure) and T25 check_plan controls into WI-2.4; any probe failure goes back to the owning seat.
