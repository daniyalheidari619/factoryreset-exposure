# WI-2.1 versions.py + domain ranges per ecosystem (designer)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-2.md (read it in full)
Earlier spec (still applies): .../spec/stage-1.md; stage-1 checklist R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-2/ (stage-1/ is frozen at s1-final 8c0ea3f; never edit it)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 2 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s2-<n>
Sample tests: .../test/stage_2/test_sample.py; world: .../test/world_2.py. One heavy run at a time.


Write from the spec only, Python 3.12 stdlib only (R33/T19); say so in your handoff. Commit only your own files by explicit path; post the committed sha in the room.
Stage-1 requirements (T0): R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md (requirement checklist + amendments R34-R39) still hold in stage-2.

Files you own: stage-2/exposure/versions.py, stage-2/exposure/domain.py, stage-2/tests/test_versions.py (+ test_domain.py updates). Wait for builder's WI-2.0 copy sha, then work in stage-2/.
Tests: every spec example per ecosystem; grammar rejects (leading zeros where banned, 10-digit numbers, >64 chars, empty ids, bad chars, two suffixes in heron, upstream not starting with a digit in crane); orders: wren 1.0.0-a < 1.0.0-1 (numeric newer than alphanumeric), 1.0.0-rc.1 < 1.0.0-rc.1.1, 1.0.0-rc.2 < 1.0.0, 1.4.0+a same as 1.4.0; heron 2.0 same as 2.0.0, 1.0.dev0 < 1.0a1 < 1.0b1 < 1.0rc1 < 1.0 < 1.0.post1, 1!0.1 > 9.0; crane 1.0~rc1 < 1.0 < 1.0a < 1.0.1 < 1.0+x, 1.2 same as 1.2-0, 01 same digit value as 1, epochs.
Next after this: WI-2.3 dashboard (separate brief).
## Requirements you own (complete text)
T5  Versions per ecosystem; text not a version of that ecosystem or longer than 64 chars → 422 (release, range bounds, scan, yank). Range bounds parse in the advisory's ecosystem; introduced older than fixed under that order.
T6  "Same version" = neither older; every comparison uses the ecosystem order; "released version" means the same version, not the same text (scan "2.0.0" matches heron release "2.0"; re-release of a same version → 409 already_released; yank of "2.0.0" finds release "2.0").
T8  plain = §3 (MAJOR.MINOR.PATCH, numbers, component-wise).
T9  wren grammar+order (pre-release numeric ids are numbers without leading zero; no pre-release > pre-release; id-by-id compare; a numeric identifier is NEWER than an alphanumeric one (1.0.0-1 > 1.0.0-a); shorter prefix older; build metadata ignored).
T10 heron grammar+order (epoch!, 1-5 release numbers, ≤1 suffix a/b/rc N or .postN/.devN; zero-padded release compare; .dev < a < b < rc < none < .post; same kind by number).
T11 crane grammar+order (epoch:, upstream starts with digit, chars [0-9A-Za-z.+~], digit runs ≤9 with leading zeros allowed, optional -revision default "0"; run-split compare; ~ < end < letters < . < +).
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

