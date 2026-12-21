# Stage 3 plan — Exposure: dependencies and reading the past (lead draft v1)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-3.md (read it in full)
Earlier specs (still apply): stage-1.md, stage-2.md; checklists R1-R39 (run/s1-plan.md) and T0-T25 (run/s2-plan.md + run/s2-amendments.md)
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-3/ (stage-1/ and stage-2/ are frozen at s1-final / s2-final; never edit them)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 3 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s3-<n>
Sample tests: .../test/stage_3/test_sample.py; world: .../test/world_3.py (PROFILES standard, shared, staggered). One heavy run at a time.

## Requirement checklist (stage 3)
V0  All stage-1 (R1-R39) and stage-2 (T0-T25) requirements keep holding, with the changes below.
V1  POST /releases accepts optional "requires": list of ≤10 {package, range}; each names another package of the SAME ecosystem (not the release's own),
    at most once per release; range as §3 in the ecosystem's order (bounds parse in that ecosystem, introduced older than fixed); the named package
    need not be released yet; anything else → 422. The release record ALWAYS shows "requires" ([] when none), bounds as written.
V2  Definitions: a package P requires Q on a deployment when the release of the version the deployment runs of P (same-version lookup) lists Q;
    the requirement holds when the deployment runs Q at a version inside the requirement's range.
V3  Every exposure gains "via": the top-level packages (run by the deployment and required by no other package it runs) from which the exposure's
    package is reachable by following requirements between packages the deployment runs, including itself when top-level; package NAMES, in
    package order, no repeats; [] when none (e.g. only reachable inside a cycle). Field shape as the spec example. Appears wherever exposures appear
    (GET /exposures, with and without as_of; dashboard unaffected).
V4  Rule 3 third sentence: after a deployment's upgrades in a plan are carried out TOGETHER, every requirement of an upgraded package holds (against
    the deployment's packages after all its upgrades), and every requirement ON an upgraded package (from other packages it runs, at their post-plan
    versions) holds. Slot counting (stage-2 Plans), windows, freezes, yanks, ≤1 upgrade per (deployment, package) all still apply.
V5  Rule 4 replaced: a plan's upgrades take fewer than slots slots only when no SET of upgrades of one deployment, which rule 3 allows to be added
    together, would close an open exposure.
V6  A deployment's upgrades on one day are carried out at the same time (scan reports the combined result).
V7  as_of on GET /exposures, GET /summary, GET /deployments/{id}: integer 0..highest accepted day; anything else 422 (for /exposures checked after
    limit and after; order token → permission → path id → query validation → 404 lookups as R36/T23).
V8  With as_of: the fleet at the END of that day (after every request with day ≤ as_of, nothing later): open exposures then, with their version and
    via then; exploited iff exploited_day ≤ as_of; overdue iff as_of > fix_by; all other /exposures parameters apply (deployment_id, ecosystem,
    limit, after, has_more). Summary: day = as_of, counts and risk from those exposures with weights on that day (criticality then).
    Deployment: criticality and windows then, packages of the latest scan up to that day, its day as last_scan_day (null if none).
V9  POST /_test/import also accepts a stage-2 export: releases require nothing, ecosystems kept, quarter continues, pre-export responses repeat
    exactly (byte-identical, as D12). After such an import, as_of < highest day the document records → 422. Stage-1 exports still import (V0).
    Stage-3 exports import with full history (as_of works for every day). Foreign/tampered docs 422.
V10 Performance: as_of reads, plans with requirement checks, export/import within the stage-1 limits at max volume (1 s; 10 s reset/import), 180 days.
V11 Stage-3 starting policy (baseline, not a requirement; D13): §14 + stage-2 policy with rule-3-allowed single upgrades (oldest closing allowed
    version); walk again after each added upgrade; when a walk adds nothing, take the first listed exposure that a rule-3-allowed SET of its
    deployment's upgrades would close, add such a set with the fewest upgrades, walk again; stop when none.
V12 Quarter loss (§11) better than V11 on world_3, every profile (standard, shared, staggered).
V13 Delivery: stage-3/ with its own Dockerfile, RUN.md, source; stdlib only, spec-only provenance.

## Work items (parallel, separate files)
WI-3.0 builder — copy stage-2 at s2-final into stage-3/ unchanged, one commit, first.
WI-3.1 builder — service: V1, V2 (data), V3 wiring (via in exposure records, computed with designer's deps.via), V6, V9, journal/export of requires.
   Tests (HTTP-level): requires validation (own package, other ecosystem, duplicate, 11 entries, bad range, unknown field → 422) and output (record always
   shows requires, [] when absent, bounds as written); via on exposures (chain, diamond, cycle → [], top-level self); combined upgrades carried out by one
   scan; stage-2 export import (fixture from a real s2-final run) with byte-exact replay of every recorded response, requires [] on imported releases,
   ecosystems kept; export→import→export byte-identical; restart replay.
WI-3.2 designer — exposure/deps.py (contract below): requirement graph, via, rule-3 check for a set of upgrades, minimal closing sets of one deployment; tests.
WI-3.3 builder (after WI-3.1) — as_of history (V7, V8, V10): per-day reconstruction of deployments, exposures (version, via), summary; journal/export.
   Tests: for a scripted multi-day history, as_of=d equals the live read captured at the end of day d (exposures incl. version/via/exploited/overdue,
   summary, deployment criticality/windows/packages/last_scan_day) for every d; as_of validation (negative, > highest day, non-integer, checked after
   limit/after → 422); import floor (stage-2 and stage-1 imports: as_of < recorded highest day → 422); as_of survives restart and stage-3 export/import.
   Performance (V10): max volume, 180 days, as_of reads p99 < 1 s in Docker --cpus 2 --memory 3g; export < 1 s; import < 10 s.
WI-3.4 designer (after WI-3.2) — planner.py = V11 baseline exactly (tag s3-baseline) + tests/plan_rules.check_plan updated for V4/V5 with negative controls.
WI-3.5 designer — measure3.py for world_3, all three profiles, 5 seeds, pinned checker, JSON with command/revisions.
WI-3.6 verifier (independent of all authors) — final gate on the single frozen final sha (F4), in Docker --cpus 2 --memory 3g:
   inherited: R1-R39 and T0-T25 probes, auditor gaps, closeout, kill -9 restart, second-container export/import, stored-refusal replay, 50 in flight,
   --network none, R33, dashboard in headless Chrome, stage-1 (s1-final) AND stage-2 (s2-final) exports imported with byte-exact replay (C2);
   new: V1-V10 probes (requires, via incl. cycles/diamonds, rule 3/4 with sets incl. the spec example, combined upgrades, as_of on all three endpoints
   vs live end-of-day captures, import floor, max-volume latency), widened check_plan fuzz (F7), harness stage 3 --mode isolated. Every coverage-s3.md
   row PASS with sha/command/exit code (C1) before close.
Hypotheses after s3-baseline: H1s3 = port the stage-2 kept planner (H2s2 slot greedy + H4s2 deadline boost) made requirement-aware; then alternate.

## Contract (designer owns deps.py; builder consumes)
deps.py
  RequiresOf = callable((eco, pkg), version_key) -> [(req_pkg_name, (intro_key|None, fixed_key|None))]   # [] when the release lists none
  via(packages: {(eco,pkg): key}, requires_of) -> {(eco,pkg): [top-level package names, sorted]}
  allowed(packages: {(eco,pkg): key}, upgrades: {(eco,pkg): new_key}, requires_of) -> bool        # V4 for one deployment's upgrades together
  closing_sets(...) -> rule-3-allowed upgrade sets of one deployment that close a given exposure, fewest upgrades first.
    COMPLETE (co-lead objection 1): it never misses an existing set. Sound pruning only: (a) only packages in the exposure package's requirement-connected
    component on that deployment (upgrades outside it cannot change whether requirements inside it hold, so they are never needed); (b) per package only
    released, non-yanked versions newer than the running one, plus "not upgraded"; (c) branch-and-bound on rule-3 violations already fixed by the partial set.
    Tests: the spec's libz/api/worker example (3-package set found; libz 2.0.0 rejected for breaking worker), a 4-package chain needing all four, a true
    no-solution case (returns none), and an exhaustive brute-force cross-check on random small graphs (≤5 packages × ≤4 versions).
planner.plan_upgrades(day, slots, view) as stage 2, plus view.releases {(eco,pkg): sorted [(key, text, requires)]} and a requires_of helper.

## Decisions proposed
E1 Keep the stage-2 architecture (stdlib, one lock, fsynced journal, HMAC export); history = state reconstructable at any day from the journal of
   accepted requests, with per-day checkpoints so as_of reads stay < 1 s.
E2 as_of floor also applies after a stage-1 import (same reason as for a stage-2 import: the document has no earlier history).
E3 via names are package names only (spec: "Each is named by its package name"); requirements never cross ecosystems, so all via entries share the
   exposure's ecosystem.

## Retro applied (co-lead's stage-2 retro)
C1 Coverage table run/verify/coverage-s3.md maps every V-id to a named probe; final verdict records sha, command, exit code; stage does not close with any row PARTIAL or PLANNED.
C2 Fresh previous-stage export/import (stage-2 export from the s2-final image, and stage-1 from s1-final) with byte-exact replay is a Docker final-gate item from the start.
C3 Before calling a probe failure a product defect, check the assertion against its stated contract and reproduce with a minimal case; lead updates STATUS when a diagnosis changes.

## Retro applied (auditor's stage-2 retro)
F1 Coverage check by auditor runs in parallel with dispatch (NOT a blocker: lead mandate forbids holding dispatch for the auditor); gaps become new WIs as in stage 2.
F2 Pre-registered acceptance bounds: planner disagreement with V11 is unbounded and irrelevant (D13); the final planner must have 0 check_plan violations and a 5-seed mean loss below s3-baseline on every profile; plan time < 1 s.
F3 Auditor sends the riskiest stage-3 requirements with concrete inputs now, at plan publication.
F4 All files (incl. any UI) are frozen before the final sha is named; any later change re-runs the whole gate on the new sha (no carry-over carve-outs).
F5 Each WI handoff lists the V/T/R ids it closes; verifier updates coverage-s3.md in the same handoff.
F6 Verifier runs all inherited probes against the stage-3 copy (WI-3.0) before new WIs land, fixing schema breaks up front.
F7 The widened check_plan fuzz (≥6000 views) is the default gate-1 check.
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
W1a Slot cost is plan-wide (all deployments' upgrades / used-slot map); joining an existing same-version shared slot costs 0.
W2a Set tie-break total order: fewest upgrades, fewest new slots, then sorted (ecosystem, package, version_key) list compared lexicographically.
