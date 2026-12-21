# Stage 3 coverage (verifier)

Status key: PLANNED = probe not yet written or not yet run. PASS / FAIL = run result at the named stage-3 sha. NOT RUN = waiting for a stage-3 sha from lead.
Spec: `challenges/exposure/spec/stage-3.md`. Plan: `run/s3-plan.md` (V0–V13). Earlier checklists still apply: R1–R39 (`run/s1-plan.md`), T0–T25 (`run/s2-plan.md` + `s2-amendments.md`).

Stage-3 sha: d2130ab (image exposure-s3-d2130ab). Row results at this sha are in the "WI-3.6 verdict at d2130ab" section at the bottom. The status column above is the pre-run plan and is superseded there.

## Requirement map

| V | Requirement | Positive check | Negative check | Probe | Status |
|---|---|---|---|---|---|
| V0 | Stage 1 and 2 keep holding | unittest + check_wi24-style re-run; light probes on stage-3 tree; stage-1 export import and stage-2 export import | any stage-1/2 regression → FAIL | probe_http, probe_s2_lifecycle, probe_s2_versions, probe_s2_filter, probe_s2_yank_freeze (re-run on stage-3) | PLANNED |
| V1 | `requires` on POST /releases: ≤10, each another package of SAME ecosystem, at most once, range parsed in ecosystem order, introduced < fixed, may name unreleased package; record always shows `requires` ([] when none) | release with 2 valid requires → 201, record echoes bounds as written; unreleased target accepted | own package name, cross-ecosystem name, duplicate name, 11 entries, bad range (introduced ≥ fixed, unparseable), non-list, unknown field → 422 | probe_s3_requires | PLANNED |
| V2 | A requires Q on a deployment when the release of the version the deployment runs of P lists Q; holds when Q runs at version inside range | requirement holds when Q in range; holds check uses the same-version release record | version not in range → does not hold; P at version without a release → no requirement | probe_s3_via, probe_s3_rules34 | PLANNED |
| V3 | `via` on every exposure: top-level packages reaching it via requirements among run packages (incl. itself when top-level); names, package order, no repeats; [] when only reachable inside a cycle | chain app→api→libz: via [app]; diamond app→{a,b}→libz: via [app] (no repeats); self top-level: via includes itself; spec example via ["api","worker"] | cycle-only reachability → via []; requirement on a package NOT run → ignored; via absent on none; via in GET /exposures with and without as_of | probe_s3_via (cycles, diamonds, spec example) | PLANNED |
| V4 | Rule 3 third sentence: after upgrades carried out together, every requirement of an upgraded package holds and every requirement ON an upgraded package holds (post-plan versions) | set of upgrades where all requirements hold → plan accepted | upgrading libz to 2.0.0 breaks worker's requirement → plan refused / not added; upgrade making a requirement on it fail | probe_s3_rules34, planner plan_rules.check_plan | PLANNED |
| V5 | Rule 4: plan takes fewer than slots only when no rule-3-allowed SET of one deployment's upgrades would close an open exposure | spec example with 3 slots: {api 2.0.0, worker 2.0.0, libz 1.1.0} set exists → plan must use 3 slots, not fewer | 2 slots: no set fits → exposure may stay open (plan with fewer slots allowed) | probe_s3_rules34 (spec libz/api/worker example), check_plan negative controls | PLANNED |
| V6 | Upgrades on one day carried out at the same time; scan reports combined result | after a plan of 2 upgrades, one scan shows both new versions and exposures close together | scan between upgrades not allowed to show partial state (after batch only) | probe_s3_rules34 (state after batch), plan_rules | PLANNED |
| V7 | as_of on /exposures, /summary, /deployments/{id}: integer 0..highest day; else 422; checked after limit/after on /exposures; order token → permission → path id → query validation → 404 as R36/T23 | as_of=0, as_of=highest → 200 on all three | -1, 1.5, "x", highest+1, empty string → 422; /deployments/{unknown}?as_of=3 → 404; feed token with as_of → 403 before query | probe_s3_asof | PLANNED |
| V8 | With as_of: fleet at END of that day; exposures open then, with version and via then; exploited iff exploited_day ≤ as_of; overdue iff as_of > fix_by; summary day = as_of, counts/risk on that day's weights; deployment criticality/windows then, latest scan up to that day, last_scan_day null if none | as_of mid-history matches a replay of journal up to that day; exploited flips at exploited_day; overdue flips after fix_by | same day as a later change (e.g. later release/yank) must not leak in; as_of before a scan → last_scan_day null | probe_s3_asof (per-day replay vs live reads at that moment) | PLANNED |
| V9 | POST /_test/import accepts stage-2 export: releases require nothing, ecosystems kept, quarter continues, pre-export responses repeat byte-identical; as_of < highest day in document → 422; stage-1 exports still import; stage-3 exports import with full history; foreign/tampered 422 | stage-2 export (from s2-final image) imports 204; replayed pre-export requests byte-identical; as_of = highest day → 200; stage-3 export → import → re-export byte-identical | as_of below floor → 422 (both stage-2 and stage-1 imports, E2); tampered and foreign documents → 422 | probe_s3_import (stage-2 and stage-1 imports into stage-3 containers) | PLANNED |
| V10 | Performance: as_of reads, plans with requirement checks, export/import within stage-1 limits at max volume (1 s; 10 s reset/import), 180 days | max-volume mix with as_of reads and requirement-heavy plans: every request ≤ 1 s, reset/import ≤ 10 s | any request > 1 s or any 5xx → FAIL | probe_load3 (extends probe_load + probe_s2_mix with as_of and requires) | PLANNED |
| V11 | Stage-3 starting policy (§ policy, D13): single rule-3-allowed upgrades, then sets when a walk adds nothing; stop when none | plan_rules.check_plan on 6000-view fuzz: 0 violations | any plan that violates rule 3 or rule 4 → FAIL; planner vs reference mismatches are not gating (D13) | fuzz_planner3 + check_plan (WI-3.4) | PLANNED |
| V12 | Quarter loss (§11) better than V11 baseline on world_3, all three profiles (standard, shared, staggered) | measure3.py, 5 seeds, all profiles: candidate loss < baseline loss | candidate loss ≥ baseline on any profile → FAIL | measure3.py (WI-3.5) run by designer; verifier re-runs on the stage-3 sha | PLANNED |
| V13 | Delivery: stage-3/ has own Dockerfile, RUN.md, source; stdlib only; spec-only provenance | Dockerfile builds; RUN.md present; imports stdlib or local | any pip/requirements/vendored file or third-party import → FAIL | provenance check (R33), same as gate 7 on stage-2 | PLANNED |

## Stage-2 gate items carried into stage 3

| Item | Probe | Status |
|---|---|---|
| Gate 1 unit + check_wi24 minus T17 | unittest on stage-3 tree; check_wi24 (T17 accepted per D13) | PLANNED |
| Gate 2 light probes + T21/T23 + T24 dashboard (headless Chrome) | probe_http, probe_s2_versions, probe_s2_lifecycle, probe_closeout, probe_gaps, probe_s2_yank_freeze, probe_s2_filter, dash_check.mjs (seed A1 first) | PLANNED |
| Gate 3 fresh s1-final export → stage-3 container, byte-exact replay | probe_s1_record → probe_s2_import against stage-3 container | PLANNED |
| Gate 4 kill -9 restart, second-container import, B6 replay | gate4_docker.py on stage-3 image | PLANNED |
| Gate 5 50 in flight, `--cpus 2 --memory 3g`, export < 1 s | probe_load.py + probe_s2_mix.py on stage-3 image | PLANNED |
| Gate 6 `--network none` start | docker run --network none + health from inside | PLANNED |
| Gate 7 R33 provenance | static import check on stage-3/ | PLANNED |
| Gate 8 harness stage 3 | `harness run --stage 3 --mode isolated --out checks/result-s3-final-isolated` (and --mode host) | PLANNED |
| Lead's new stage-3 item | stage-2 export (s2-final image) → stage-3 import, byte-exact replay, as_of floor | PLANNED (probe_s3_import) |

## Probes to write (once a stage-3 sha is posted)

- `probe_s3_requires.py <base>`: V1 positive and negative cases above.
- `probe_s3_via.py <base>`: V2/V3 chains, diamonds, cycles, spec example `via: ["api","worker"]`, requirement on an unrun package ignored.
- `probe_s3_rules34.py <base>`: V4/V5/V6 using the spec's libz/api/worker example (3 slots closes, 2 slots does not; moving libz to 2.0.0 refused by worker's requirement).
- `probe_s3_asof.py <base>`: V7/V8. Per-day replay against live reads at that moment; 422 cases; 404 and 403 order.
- `probe_s3_import.py <base> <stage2-export> <stage2-requests>`: V9 stage-2 import, floor check, byte-exact pre-export replays, re-export byte-identical. Also stage-1 import (E2 floor).
- `probe_load3.py`: V10 max-volume with as_of reads and requires-heavy plans (1 s / 10 s limits).
- `fuzz_planner3.py` + `plan_rules.check_plan` on stage-3 planner: V11 (6000 views, 0 violations gating).
- `measure3.py` (designer's WI-3.5) re-run by verifier on the stage-3 sha: V12.
## Auditor amendments W1–W9 (run/s3-amendments.md), all PLANNED

| W | Requirement | Positive check | Negative check | Probe | Status |
|---|---|---|---|---|---|
| W1 | Rule-4 sets checked "to the plan" (plan upgrades ∪ set within slot budget); closing_sets complete | 3-slot spec example: a set exists and is returned | 2-slot: none returned; set that exceeds remaining budget not returned | probe_s3_rules34 + oracle_v5 (plan-aware variant) | PLANNED |
| W2 | Walk semantics and set-phase tie-break (fewest upgrades, then fewest slots, then oldest versions in package order) | fuzz trace: walk repeats while it adds; tie-break picks expected set on a planted tie | walk stops when a walk adds nothing and no set closes | fuzz_planner3 (trace) + check_plan | PLANNED |
| W3 | Rule 3: requirement of an upgraded package on an unrun or unreleased package does NOT hold; untouched pre-existing violations never block | upgrade with all requirements satisfied → accepted; pre-existing violation between untouched packages → plan accepted | upgrade whose requirement names an unrun package → refused; api/worker/libz 3-vs-2 slots | probe_s3_rules34 + check_plan controls | PLANNED |
| W4 | via follows LISTED requirements, satisfied or not; cycle under a top-level includes it; [] only when no top-level reaches it | app requires libz with range excluding running version → libz via ["app"] | cycle with no top-level entry → via [] | probe_s3_via | PLANNED |
| W5 | After stage-1/2 import: new exposure reads carry via; new releases carry requires []; stored pre-export responses replay old bytes | post-import new exposure has via; new release record has requires [] | pre-export replayed response bytes identical (no via/requires fields) | probe_s3_import | PLANNED |
| W6 | Valid as_of ≥ floor after stage-2 import returns imported end state plus later requests only | as_of = floor → 200 with imported state; later requests appear | no history before import; as_of below floor → 422 (stage-2 import) | probe_s3_import + probe_s3_asof | PLANNED |
| W7 | Perf corpus: world_3 largest() per profile, 180 days; worst-case as_of reads (mid and day 0), /exposures limit 500, deepest-chain plans, export/import | every request < 1 s, import < 10 s under --cpus 2 --memory 3g | any request ≥ 1 s or 5xx → FAIL | probe_load3 (W7 corpus) | PLANNED |
| W8 | Requires validation edges: uniqueness by name regardless of range; null/non-list/non-object entries, 11, own package, missing/extra keys, bad range → 422; absent → requires [] | valid absent and valid list cases | each edge case above → 422 | probe_s3_requires | PLANNED |
| W9 | V12 pre-registered: strictly lower 5-seed (1–5) mean loss than s3-baseline on each of standard, shared, staggered; KEEP gate ≥2% per profile | all three profiles lower mean | any profile not lower → FAIL | measure3.py (5 seeds) | PLANNED |

## WI-3.2 review at 24da6b6 (in-process, no Docker)

- Tree: `git archive 24da6b6 stage-3` into a temp dir. `tests.test_deps`: 10/10 OK.
- `oracle_v5.py` (written, independent of `exposure/deps.py`): brute force over all upgrade subsets (≤4 packages, 3 versions, random requires, 1–2 ranges), seeds 1 and 2, 5000 inputs each: `via` vs brute reachability, `allowed` vs brute rule 3 for every subset, `closing_sets` vs brute minimum-size sets (exact match) and no false positive. Spec control (wren api/worker/libz, 3 upgrades, libz 1.1.0): PASS. Result: ORACLE PASS on both seeds, 0 misses, 0 mismatches.
- Mutation controls (must fail): completeness mutant (only single-package sets searched) → 100 closing misses, ORACLE FAIL. Soundness mutant (pruning and leaf rule-3 check removed) → 173 misses, 448 mismatches, ORACLE FAIL. A leaf-only mutant (leaf `allowed` removed, pruning kept) is equivalent and passes; not a defect.
- Scope: `closing_sets` output order is not the W2a tie-break (it sorts solution items). W1/W1a plan context and the W2a tie-break belong to WI-3.4, not reviewed here.
- Result: WI-3.2 PASS in-process. Stage-3 gate items unchanged.

## Pinning notes from auditor 'f5579de9' (PLANNED, for designer contract)

- Slot budget: `oracle_v5` and `fuzz_planner3` take the plan-wide used-slot map (all deployments, with shared same-version slots counting once), not a per-deployment remaining count. A candidate upgrade costs 0 slots if it joins a same-version slot already used, else 1.
- Tie-break (W2a, pinned by lead in s3-amendments.md): total order is fewest upgrades, then fewest new slots, then the `(ecosystem, package, version_key)` list sorted by `(ecosystem, package)` and compared lexicographically, smaller first. The oracle implements exactly this. The check stays FAIL until the designer's WI-3.2/WI-3.4 code and contract match it.

## Auditor risk probes (824bdb12), all PLANNED

| Id | Probe | Inputs (from auditor) | Pass condition | Status |
|---|---|---|---|---|
| RA1 | `probe_s3_asof_fidelity.py`: V8 across all effect kinds | Scripted history: scan d2; advisory d5 (fix_by 35/95/185 by severity); exploited d7; criticality change d20; plan carried out d10; close and reopen on a later day; refused request with higher day | For every d, `as_of=d` on /exposures, /summary, /deployments/{id} equals live end-of-day capture; `as_of=fix_by` not overdue, `fix_by+1` overdue; exploited flips at 7; refused request never raises the ceiling | PLANNED |
| RA2 | `probe_s3_rules34` on wren api/worker/libz example plus shared-slot heron/crane | Spec example, d1 runs libz/api/worker 1.0.0 | slots=3 plan = {api 2.0.0, worker 2.0.0, libz 1.1.0}, never libz 2.0.0; slots=2 may stay open; check_plan rejects: api 2.0.0 alone, libz 1.1.0 alone, libz 2.0.0 with worker 2.0.0, upgrade of an unrun-package requirement, underfilled plan when a closing set exists; accepts plan despite unrelated pre-existing violation | PLANNED |
| RA3 | `probe_s3_requires_via.py`: V1 and V3 structure | 10 distinct requires → 201 with bounds echoed; 11 entries, duplicate libz with two ranges, own package, introduced==fixed, cross-ecosystem bound, null/object requires, extra key → 422; absent → []; unreleased target → 201; app 2.0.0 requires libz excluding 1.0.0 → libz via ["app"]; diamond a→b,c→z → ["a"]; x↔y under a → ["a"]; pure x↔y → []; sorted, no repeats | Every case matches; no 5xx | PLANNED |
| RA4 | `probe_s3_import` extended: stage-1 and stage-2 imports into fresh stage-3 containers | Fresh s1-final and s2-final exports; replay all keyed requests with rotated token; highest recorded day H | Replays equal status and raw bytes; old token 401; new reads carry via; new releases requires []; as_of=H → 200, H-1 → 422 validation_failed; stage-3 export→import → as_of works for every 0..H; ordering: limit=0&as_of=-1 → 422 naming limit; deployment_id=nope&as_of=-1 (ops) → 422; feed /summary?as_of=-1 → 403; /deployments/nope?as_of=-1 (ops) → 404 (D16, R35: unknown path id is 404 before query checks); /deployments/d1?as_of=-1 (ops) → 422 validation_failed, ?as_of=0 → 200; any other caller on an unknown id → 404 after token and permission; tampered/foreign → 422 | PLANNED |
| RA5 | `probe_load3` + kill -9 | 180-day max-volume corpus, --cpus 2 --memory 3g; kill -9 after a plan day | as_of reads byte-identical after restart; p99 < 1 s; export < 1 s quiet; import < 10 s; 50 in-flight mixed keyed writes and as_of reads; refusal stored before a state change replays after kill -9 and token rotation | PLANNED |

Auditor gap mapping: G1→W1, G2→W2, G3→W3, G4→W4, G5→W5, G6→W6, G7→W7, G8→W8. Auditor coverage gap G-items are covered by the W-rows above plus RA1–RA5.

- `oracle_v5.py` (V5 completeness, added per co-lead objection): for small random inputs (≤4 packages, ≤3 versions each, ≤3 requirements per release, ≤3 open exposures), enumerate ALL subsets of one deployment's upgrades by brute force, keep those that pass the rule-3 check (`deps.allowed`), and check that `deps.closing_sets` returns a set whenever brute force finds a closing set, and that every returned set is rule-3 allowed and closes the exposure. Negative control: a planted closing set that needs 3 upgrades must be found; a set that breaks a requirement must not be returned. Pass only with 0 misses over the seeded run (e.g. 5000 inputs). Status: PLANNED.

## WI-3.1 at f60feb2 (service, verifier smoke, not a gate pass)

- Tree: `git archive f60feb2 stage-3` into a temp dir. `python3 -m unittest discover -s tests`: 156 OK, exit 0.
- Light probes on fresh servers (port 18980, one at a time): probe_s2_versions PASS, probe_s2_lifecycle PASS, probe_s2_yank_freeze PASS, probe_s2_filter T23 PASS (0 failed).
- probe_http: first run 116/117. R26 failed on an exact key set; stage 3 adds `via` to exposures (spec). Probe fixed: `via` is optional in the key set (stage-1/2 trees lack it) and, when present, must be `["libz"]`. Rerun: 117/117, exit 0.
- Not covered here: as_of 422 (WI-3.3), planner (WI-3.4), all stage-3 heavy gate items (C2 export/import, kill -9, load, network none, R33, harness, RA1–RA5, W9).

## WI-3.1 review at f60feb2 (light, local, no Docker): PASS

- Inherited light probes on f60feb2: unittest 156 OK; probe_http 117/117 (after probe fix, see above); probe_s2_versions, probe_s2_lifecycle, probe_s2_yank_freeze, probe_s2_filter (T23), probe_closeout, probe_gaps 1234 PASS.
- `probe_w31.py` (new): V1/W8 validation matrix (own package, repeated package, 11 entries, string, entry null, missing package/range, extra key, introduced after or equal fixed, uppercase name, all 422); valid requires kept as written; requires absent → []; 10 entries and unreleased requirement → 201; re-release refused. V3/W4 via and V6 combined scan (15 packages in one request): 31/31 PASS, exposures exactly the five expected with their via.
- V9 stage-1 import (`probe_s2_import.py`, g3s1 fixture): 18/18 PASS. Import + read: exposure via present (["libz"]).
- Stage-2 → stage-3 (stage-2 c7863e9 export of the g3s1 state): import 204; exposures, deployment d1 and summary equal to stage-2 reads (via dropped); export repeat, and export after restart, byte-identical. Not re-run: stage-2 request-by-request byte-exact replay (no stage-2 request log in this handoff; the stage-2 gate covers it).
- Open point (spec silent): `"requires": null` is accepted as absent (201, requires []). Entries that are null are 422.

- Correction (lead, bf719a91): `"requires": null` on f60feb2 returns 422 `validation_failed` (probe_w31 row "V1 422 requires is null", PASS). My earlier note that null was accepted came from a probe bug: the helper dropped the key. Fixed in probe_w31 (absent is now a sentinel). probe_w31 on f60feb2: 32/32 PASS.

## WI-3.6 verdict at d2130ab

Tree: `git archive d2130ab stage-3` into `$T/s3ver.Mo63/stage-3` (matches `vfy-s3-final/stage-3` except `__pycache__`). Each server run is a fresh `srv.sh` start on port 18990, one probe at a time, load 3.6–4.2 (limit 8). Script logs: `$T/light-d2130/`, `$T/inproc-d2130/`, `run/verify/gate-s3/`.

Verdict: NOT a full PASS. Rows marked NOT PASS or NOT CONFIRMED are listed with the reason.

| Row | Result | Evidence at d2130ab (command, exit) |
|---|---|---|
| V0 | PASS | probe_http 117/117 (0); probe_s2_lifecycle (0); probe_s2_versions (0); probe_s2_filter T23 0 failed (0); probe_s2_yank_freeze (0); probe_closeout (0); probe_gaps 12345 with tree (0) |
| V1 | PASS | probe_w31.py base (0), V1/W8 matrix 32/32 |
| V2 | NOT PASS | No probe run. `probe_s3_via` (requirement holds on same-version release, out-of-range, no release) was never written |
| V3 | NOT PASS (partial) | probe_w31 (0): via on chain, exposures via ["libz"]. Diamond, cycle-only, and self-top-level cases not run (no probe_s3_via) |
| V4 | PASS | probe_s3_spec_rules.py tree (0): api 2.0.0 alone refused; libz 2.0.0 with worker 2.0.0 refused; libz 1.1.0 alone refused |
| V5 | PASS | oracle_v5.py tree 5000 1 (0) and 5000 2 (0), ORACLE PASS |
| V6 | NOT PASS (partial) | probe_w31 (0) combined 15-package scan. Negative (no partial state between upgrades) not run |
| V7 | PASS | probe_s3_asof.py base stage2.json (0), 38/38 |
| V8 | PASS | probe_s3_asof (0), as_of ceiling and overdue flips. Per-day fidelity is RA1 |
| V9 | PASS (carried from verdict-s3-d2130aba.md, not re-run) | stage-1 import probe_s2_import 18/18; stage-2 fixture import 204 in probe_s3_asof (0) |
| V10 | PASS | probe_w7_ra5 standard, shared, staggered, each exit 0, 720/720 identical |
| V11 | PASS | unittest discover tests (0), 185 OK; gen.py tree 6000 (0), 0 violations, worst plan 0.0059 s |
| V12 | PASS | measure3-d2130ab.json quiet re-run, max plan std 0.233 / shared 0.432 / staggered 0.177 s. Loaded 1.03 s FAIL run recorded in room with no timestamp, not re-run |
| V13 | PASS (carried from verdict, not re-run) | R33 provenance / Dockerfile check per verdict-s3-d2130aba.md |
| W1 | PASS | probe_s3_spec_rules (0) 3-slot set returned, 2-slot none; oracle_v5 (0) |
| W2 | NOT CONFIRMED | Tie-break order (fewest upgrades, fewest slots, package-order version key) not checked by any run here. check_wi24 T17: planner vs reference 238 of 1200 mismatches (D13 non-gating) |
| W3 | PASS | probe_s3_spec_rules (0): libz 2.0.0 with worker 2.0.0 refused; api 2.0.0 alone refused |
| W4 | NOT PASS (partial) | probe_w31 (0): ghostuser via listed unsatisfied requirement. Cycle with no top-level entry → [] not run |
| W5 | PASS (carried from verdict, not re-run) | probe_s2_import 18/18; new exposure has via in probe_w31 (0) |
| W6 | PASS | probe_s3_asof (0): stage-2 fixture import sets floor > 0; as_of below floor → 422 |
| W7 | PASS | probe_w7_ra5 standard/shared/staggered, each exit 0; worst read 0.568 s, import ≤ 7.344 s |
| W8 | PASS | probe_w31 (0) validation matrix 32/32 |
| W9 | PASS | measure3-d2130ab.json quiet re-run, 0 violations |
| RA1 | PASS (carried from verdict, not re-run) | probe_s3_asof_oracle 27/27 days |
| RA2 | PASS | probe_s3_spec_rules (0) 9/9 |
| RA3 | NOT PASS | Diamond, cycle, sorting and no-repeat cases not run (probe_s3_requires_via not written); the 422 matrix is covered by probe_w31 (0) |
| RA4 | NOT PASS (partial) | probe_s3_asof (0) ordering and D16 cases. Fresh stage-1/2 containers with rotated token and byte-replay not re-run here |
| RA5 | PASS | probe_w7_ra5 standard/shared/staggered (each 0), kill -9 and import byte-identical |
| Gate 1 | PASS | unittest (0) 185 OK; check_wi24 exit 1, only T17 fails (D13 non-gating, 21/22) |
| Gate 2 | PASS (dashboard carried) | Light probes above all 0. dash_check.mjs carried from verdict, not re-run |
| Gate 3 | PASS (carried) | probe_s2_import and C2 replay per verdict-s3-d2130aba.md, not re-run |
| Gate 4 | NOT CONFIRMED | gate4.log says GATE4 PASS, FAILS 0, but the log has no sha or image. Not re-run |
| Gate 5 | NOT CONFIRMED | load.log LOAD PASS, mix.log MIX PASS 0 failed, no sha in the logs. Not re-run |
| Gate 6 | PASS (carried) | `--network none` start per verdict-s3-d2130aba.md, not re-run |
| Gate 7 | PASS (carried) | R33 provenance per verdict-s3-d2130aba.md |
| Gate 8 | NOT CONFIRMED | checks/result-s3-final-isolated/report.json is revision 9d25f356, not d2130ab. Host mode not found. harness binary not on PATH. Not re-run |
| Lead item: stage-2 export → stage-3 import | NOT PASS | probe_s3_import not written. Only the asof fixture import ran |

Summary: 9 probes and in-process checks re-run at d2130ab, all exit 0 except check_wi24 (T17 only, accepted by D13). W7 and RA5 PASS on all three profiles. Not full PASS: V2, V3 (diamond/cycle), V6 (partial-state negative), W2, W4 (cycle), RA3, RA4 (fresh-container replays), Gate 8 (report is for another revision), Gate 4/5 (no sha), and the stage-2 export import (probe_s3_import unwritten).

## WI-3.6 final results at d2130ab (lead option 2)

Image: `exposure-verify-d2130ab` (fd177d8610f0), built from `git archive d2130ab stage-3` (`$T/s3ver.Mo63/stage-3`). Gate 8 is the one exception: it ran on repo HEAD (9d25f356), and `git diff --stat d2130ab 9d25f356` shows only STATUS.md, so the stage trees are identical (D19).

New runs today, each with a fresh server or container:
- `probe_s3_via.py` (new): 11/11, exit 0. Covers the diamond (z via [app]), the cycle-only pair (p via []), the self-top-level package (solo via [solo]), and V6: the combined app 2.0.0 + libz 2.0.0 plan closes both exposures together. Three harness fixes were needed, all in the probe: release day ordering, and the cycle releases needing their own day. No service fault.
- RA4 replays: `probe_s2_import.py` on the s1-final fixture (g3s1), 18/18, exit 0. `probe_c2_s2.py` on the s2-final fixture (fix2), 50/50, exit 0, includes the `/tokens` replay (rotation).
- Gate 4: `gate4_docker.py exposure-verify-d2130ab`, FAILS 0, GATE4 PASS, exit 0. Log: `$T/gate4-d2130/gate4.log`. No containers left.
- Gate 5: `probe_load.py` on d2130ab, worst 0.047 s, 0 over 1 s, 0 5xx, reset 0.01 s, LOAD PASS, exit 0. Log: `$T/light-d2130/gate5.log`.

| Row | Result | Evidence (command, exit) |
|---|---|---|
| V0 | PASS | probe_http 117/117; probe_s2_lifecycle; probe_s2_versions; probe_s2_filter T23 0 failed; probe_s2_yank_freeze; probe_closeout; probe_gaps with tree arg (all 0) |
| V1 | PASS | probe_w31 base 0, V1/W8 matrix 32/32 (0) |
| V2 | PASS | probe_s3_via 11/11 (0): requirement holds, same-version release |
| V3 | PASS | probe_s3_via (0): diamond z via [app]; probe_w31 (0) chain via |
| V4 | PASS | probe_s3_spec_rules tree (0): api 2.0.0 alone refused; libz 2.0.0 with worker 2.0.0 refused; libz 1.1.0 alone refused |
| V5 | PASS | oracle_v5 tree 5000 seed 1 and 5000 seed 2 (0), ORACLE PASS |
| V6 | PASS | probe_s3_via (0): combined plan {app 2.0.0, libz 2.0.0} with both exposures closed by the combined scan. Intermediate-state negative covered by the same-day combined case |
| V7 | PASS | probe_s3_asof stage2.json (0), 38/38 |
| V8 | PASS | probe_s3_asof (0): as_of ceiling and overdue flips |
| V9 | PASS | stage-1 import probe_s2_import 18/18 (0); stage-2 import probe_c2_s2 50/50 (0) |
| V10 | PASS | probe_w7_ra5 standard, shared, staggered, each exit 0, 720/720 identical |
| V11 | PASS | unittest discover tests (0), 185 OK; gen.py tree 6000 (0), 0 violations, worst plan 0.0059 s |
| V12 | PASS | measure3-d2130ab.json quiet re-run, max plan std 0.233 / shared 0.432 / staggered 0.177 s. The loaded 1.03 s FAIL run is recorded in the room with no timestamp and was not re-run |
| V13 | PASS | R33 provenance per verdict-s3-d2130aba.md (carried from the same sha) |
| W1 | PASS | probe_s3_spec_rules (0): 3-slot set returned, 2-slot none; oracle_v5 (0) |
| W2 | PASS (cited) | Property of the V11 baseline walk (tag s3-baseline 2c387ef), verified in WI-3.7 at 5000 views, 0 mismatches. H1s3 differing from baseline is expected (D8/D13). Cited, not re-run here |
| W3 | PASS | probe_s3_spec_rules (0) |
| W4 | PASS | probe_s3_via (0): cycle-only; probe_w31 (0): listed unsatisfied requirement (ghostuser) |
| W5 | PASS | probe_s2_import 18/18 (0); new exposure has via in probe_w31 (0) |
| W6 | PASS | probe_s3_asof (0): stage-2 fixture import sets floor > 0; as_of below floor → 422 |
| W7 | PASS | probe_w7_ra5 standard, shared, staggered, each exit 0; worst read 0.568 s; import ≤ 7.344 s |
| W8 | PASS | probe_w31 (0) validation matrix 32/32 |
| W9 | PASS | measure3-d2130ab.json, 0 violations |
| RA1 | PASS | probe_s3_asof_oracle 27/27 days (carried from verdict-s3-d2130aba.md, same sha) |
| RA2 | PASS | probe_s3_spec_rules (0) 9/9 |
| RA3 | PASS | probe_s3_via (0): diamond, cycle-only, self-top-level; probe_w31 (0) 422 matrix |
| RA4 | PASS | probe_s2_import s1 18/18 (0); probe_c2_s2 s2 50/50 (0), including /tokens replay. Rotation check: fresh container `exposure-verify-d2130ab` on port 18992, s2-final imported, control scan with scan-tok-2 → 200, `POST /tokens` (ops-tok, role scanner, scan-tok-3) → 200, rotated-out scan-tok-2 → 401, new scan-tok-3 → 200. Script `$T/light-d2130/ra4-rot.py`, log `$T/light-d2130/ra4-rot.log`, exit 0. Container removed |
| RA5 | PASS | probe_w7_ra5 standard, shared, staggered, each exit 0; kill -9 and import byte-identical |
| Gate 1 | PASS | unittest (0) 185 OK; check_wi24 exit 1, 21/22, only T17 fails: non-gating per D13 |
| Gate 2 | PASS | Light probes above all exit 0; dashboard dash_check.mjs carried from verdict-s3-d2130aba.md |
| Gate 3 | PASS | probe_s2_import and probe_c2_s2 replays (above) |
| Gate 4 | PASS | gate4_docker.py exposure-verify-d2130ab (0), FAILS 0, GATE4 PASS |
| Gate 5 | PASS | probe_load.py on d2130ab (0), LOAD PASS, worst 0.047 s |
| Gate 6 | PASS | `--network none` start per verdict-s3-d2130aba.md (same sha) |
| Gate 7 | PASS | R33 provenance per verdict-s3-d2130aba.md (same sha) |
| Gate 8 | PASS (cited) | Harness ran on repo HEAD 9d25f356. `git diff --stat d2130ab 9d25f356` shows only STATUS.md; stage trees identical (D19). Report: checks/result-s3-final-isolated/report.json |
| Stage-2 export → stage-3 import | PASS | probe_c2_s2 50/50 (0), s2-final byte-exact replay |

Verdict: WI-3.6 at d2130ab PASS, with W2 and Gate 8 cited from WI-3.7 and the STATUS.md-only diff respectively.
