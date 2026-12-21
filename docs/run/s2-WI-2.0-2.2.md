# WI-2.0 copy + WI-2.2 service changes (builder)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-2.md (read it in full)
Earlier spec (still applies): .../spec/stage-1.md; stage-1 checklist R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-2/ (stage-1/ is frozen at s1-final 8c0ea3f; never edit it)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 2 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s2-<n>
Sample tests: .../test/stage_2/test_sample.py; world: .../test/world_2.py. One heavy run at a time.


Write from the spec only, Python 3.12 stdlib only (R33/T19); say so in your handoff. Commit only your own files by explicit path; post the committed sha in the room.
Stage-1 requirements (T0): R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md (requirement checklist + amendments R34-R39) still hold in stage-2.

WI-2.0 FIRST: copy stage-1/ at tag s1-final into stage-2/ unchanged (e.g. git archive s1-final stage-1 | tar -x, then move to stage-2/), one commit, post the sha so the designer can start in stage-2/.
WI-2.2: you own stage-2/Dockerfile, RUN.md, exposure/{__init__,__main__,server,api,store,validation,journal,transfer}.py and tests/test_service*.py.
Designer owns stage-2/exposure/{versions,domain}.py (contract below; stub key() with plain-only parsing until it lands) and later dashboard.py.
The planner view must follow the contract (frozen flag on the plan day, yanked releases removed, releases keyed by (eco,pkg) with (key,text)).
Next after this: WI-2.4 (T17 baseline planner + slot-counting check_plan) - separate brief.
Done when: stage-2 harness passes, unit tests pass, kill -9 keeps sent responses true, a stage-1 export (from the s1-final image) imports and replays byte-identically.
## Requirements you own (complete text)
T0  All stage-1 requirements R1-R39 keep holding, with package meaning (ecosystem, name) (§ intro: "Wherever §1-§14 speak of a package, they mean a package in its ecosystem").
T1  Ecosystems plain|wren|heron|crane. Optional "ecosystem" on a release, an advisory, each scan `packages` entry, a yank; absent = plain; any other value → 422. libz in wren ≠ libz in crane; a deployment may run both.
T2  Every record that names a package carries "ecosystem" beside it: release, advisory, deployment `packages` entries, exposure, plan upgrades, yank (field shapes exactly as the spec examples).
T3  Deployment `packages` ordered by ecosystem name, then package name (string compare).
T4  GET /exposures optional `ecosystem` query: only that ecosystem's exposures; any other value → 422 (query validation before the deployment lookup, as R36).
T6  "Same version" = neither older; every comparison uses the ecosystem order; "released version" means the same version, not the same text (scan "2.0.0" matches heron release "2.0"; re-release of a same version → 409 already_released; yank of "2.0.0" finds release "2.0").
T7  Records keep version text as written: release as released, ranges as published, deployment packages and exposure `version` as the latest scan wrote them, an upgrade as the plan wrote it (plans name the release as it was released).
T13 POST /yanks (feed) {ecosystem?, package, version, day} → 200 {"yank":{ecosystem,package,version as released,day}}; unreleased → 409 unknown_release; already yanked → 409 already_yanked; Idempotency-Key (§12), stale_time, export/import. From the yank on no plan upgrades to it (rule 3); scans may still report it.
T14 POST /freezes (team own deployments, ops) {deployment_id, from ≥ day, until ≥ from, day} → 201 {"freeze":{...}}; unknown / other team's deployment → 404; Idempotency-Key, stale_time, export/import. Frozen on every day from..until of each freeze: no plan upgrade of it on that day, whatever its windows.
T15 POST /_test/import also accepts a stage-1 export (all packages plain); the quarter continues; responses completed before the export replay exactly as they were (byte-identical stored bodies). Stage-2 exports still import; foreign docs still 422.
T19 Delivery as stage 1: stage-2/ has its own Dockerfile, RUN.md, source; stdlib only, spec-only provenance (R33).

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

