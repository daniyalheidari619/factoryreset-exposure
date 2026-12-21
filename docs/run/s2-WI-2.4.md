# WI-2.4 T17 baseline planner + slot-counting check_plan (builder)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-2.md (read it in full)
Earlier spec (still applies): .../spec/stage-1.md; stage-1 checklist R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-2/ (stage-1/ is frozen at s1-final 8c0ea3f; never edit it)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 2 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s2-<n>
Sample tests: .../test/stage_2/test_sample.py; world: .../test/world_2.py. One heavy run at a time.


Files you own: stage-2/exposure/planner.py, stage-2/tests/test_planner.py, stage-2/tests/plan_rules.py.
planner.py = the stage-2 starting policy EXACTLY (spec text below; stage-1 §14 quoted in run/s1-WI-1.2.md). Commit it on its own; I tag it s2-baseline.
check_plan(day, slots, view, upgrades): rule 3 (window, not frozen, runs pkg, released not yanked, newer under ecosystem order, <=1 per (dep,pkg), SLOTS <= slots) and rule 4 (fewer than slots SLOTS only when no further allowed upgrade closes an open exposure; note an upgrade joining an existing shared slot costs 0 slots), with negative controls in tests (B2).
Stdlib only, from the spec (T19). Post the sha.

## Requirements (complete text)
T12 Plans count slots: upgrades of one wren/heron/crane package to the same version share one slot across deployments; each plain upgrade is its own slot. Rule 3: ≤ slots SLOTS, ≤1 upgrade per (deployment, pkg). Rule 4: fewer than slots SLOTS only when no further allowed upgrade would close an open exposure.
T17 Stage-2 starting policy (baseline, not a requirement): §14 per ecosystem, slots counted as T12, frozen deployments and yanked releases excluded; version = oldest closing release that keeps the plan within slots slots (joining an existing same-version slot costs nothing); exposures no such version closes are passed over and the walk continues to the end; upgrade names the release as released.

## Spec text: Plans
## Plans

In a plan, the upgrades of one `wren`, `heron` or `crane` package to the same version take
one slot together, on however many deployments. Each upgrade of a `plain` package takes a
slot of its own. Rules 3 and 4 of §1 count slots, not upgrades:

3. … A plan's upgrades take at most `slots` slots, with at most one upgrade per deployment
   and package.
4. A plan's upgrades take fewer than `slots` slots only when no further upgrade allowed by 3
   would close an open exposure.

Upgrades of `heron libz` to `2.0` on `d1`, `d2` and `d3` take one slot; an upgrade of
`heron libz` to `2.1` on `d4` takes a second, and one of `crane libz` to `2.0` a third.


## Spec text: A starting policy
## A starting policy

The policy of §14 applies, with every package in its ecosystem, every version compared in
that ecosystem's order, slots counted as in "Plans", no deployment frozen on the plan's day
and no yanked release. The version an upgrade moves to is the oldest that closes the
exposure and leaves the plan's upgrades taking at most `slots` slots; an exposure that no such version closes is passed over, and the walk goes on to the
end of the list. The upgrade it adds names the release as it was released.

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

