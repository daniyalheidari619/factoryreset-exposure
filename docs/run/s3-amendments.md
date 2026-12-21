# Stage 3 amendments from auditor coverage check (W1-W9; added to s3-plan.md)

W1 (V5, designer: deps/plan_rules/planner) Rule 4 sets are checked "to the plan": a candidate set S of one deployment is allowed when rule 3 holds for
   (that deployment's upgrades already in the plan ∪ S) and plan ∪ S fits the slot budget with stage-2 slot sharing. closing_sets takes the current
   plan's upgrades for that deployment and the remaining slot budget and stays COMPLETE. Spec example: 3 slots → a set exists; 2 slots → none fits.
W2 (V11, designer) Walk semantics: a walk goes through the whole list (to the end or until slots are full); if that walk added any upgrade, walk the
   list again; when a walk adds nothing, take the first listed exposure a rule-3-allowed set of its deployment would close, add such a set with the
   fewest upgrades (tie: fewest slots used, then the oldest versions compared package by package in package order), then walk again; stop when none.
W3 (V4, designer + builder) Rule 3 holds-cases: a requirement of an upgraded package on a package the deployment does not run (or that was never
   released) does NOT hold → that upgrade (set) is not allowed. Only requirements of/on upgraded packages are checked; a pre-existing violated
   requirement between untouched packages never blocks a plan. Both are check_plan controls, plus the spec's api/worker/libz example (3 slots / 2 slots).
W4 (V2/V3, designer deps.via + builder) via follows LISTED requirements between packages the deployment runs, satisfied or not (app requires libz with
   a range excluding the running version → libz via ["app"]). A cycle reachable from a top-level package includes that top-level package; via is []
   only when no top-level package reaches it (e.g. a cycle with no top-level entry). Replaces V3's "(e.g. only reachable inside a cycle)".
W5 (V9, builder) After a stage-1 or stage-2 import: NEW exposure reads carry via (imported releases require nothing, so via = [the exposure's package]
   when it is top-level), new release records carry requires: [], and stored pre-export responses replay their old bytes without those fields.
W6 (V9, builder) A valid as_of (≥ floor) after a stage-2 import returns the imported end state plus requests accepted after the import, no earlier
   history. E2 (floor after stage-1 import) stays our behaviour; probes assert the 422 floor as a requirement only for stage-2 imports.
W7 (V10, builder + verifier) Performance corpus: world_3 largest() for each profile, 180 days; worst-case probes: as_of at mid-history and at day 0 for
   /exposures (limit 500), /summary and /deployments/{id}; plans with the deepest dependency chains; export/import. All < 1 s (import < 10 s), Docker
   --cpus 2 --memory 3g.
W8 (V1, builder) Requirement uniqueness is by package name regardless of range; "requires": null or a non-list, a non-object entry, 11 entries, own
   package, missing/extra keys in an entry, bad range → 422; absent → requires: [].
W9 (V12) Pre-registered (F2): strictly lower 5-seed (1-5) mean loss than s3-baseline on each of standard, shared, staggered; KEEP gate per hypothesis
   ≥2% per profile as before.
W1a Slot cost is plan-wide: closing_sets / its wrapper receives the plan's full upgrade set (all deployments) or its used-slot map
    {(eco, pkg, version_key)} for shared ecosystems, so a wren/heron/crane upgrade joining an existing same-version slot costs 0 and a new version 1;
    plain costs 1 each.
W2a Set tie-break, total order: among minimal sets, (1) fewest upgrades, (2) fewest new slots, (3) the list of (ecosystem, package, version_key)
    pairs sorted by (ecosystem, package) compared lexicographically, smaller first (so an earlier package name, then an older version, wins).
