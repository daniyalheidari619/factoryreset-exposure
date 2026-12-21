# Stage 2 coverage map (verifier)

Status key: PASS / FAIL = run result at the revision named. PARTIAL = some checks run, others pending. PLANNED = probe not yet written or not yet run. NOT RUN = gate item waiting for the final main sha.
Every id needs a positive check and a negative check. Mutating probes also assert B4: refusals change no state and no highest day; plans and changes never alter packages or open exposures.

Evidence revisions:
- `95b51f2`: WI-2.1 + WI-2.2 integrated, light stage PASS.
- `7376281`: WI-2.3 dashboard, headless Chrome 38/38 PASS.
- `0a541f7`: WI-2.4 planner (s2-baseline), light stage PASS; in-process `check_wi24.py` 22/22 PASS.
- Heavy stage-2 gate: NOT RUN. Waits for the final main sha named by lead (after WI-2.6 and the hypothesis loop).
- Stage-1 byte-exact replay (D12 / WI-2.6): not in `0a541f7`; `probe_s2_import.py` FAILS on the byte rule until WI-2.6 lands.

Probe files (run/verify/):
- `probe_s2_versions.py`: T1, T3, T5-T7, T9-T11, T13 (refusals), T20. 162 PASS, 0 FAIL at `0a541f7`.
- `probe_s2_lifecycle.py`: T2, T4, T12-T14, B4. 37 PASS, 0 FAIL at `0a541f7`.
- `check_wi24.py`: T12, T17, T22 (planner side), T25 (check_plan controls). 22/22 PASS at `0a541f7`.
- `probe_s2_import.py`: T15, T25 (import). 8 checks; byte rule FAIL until WI-2.6.
- `dash_check.mjs` + `seed_dashboard.py`: T16, T24 baseline. 38/38 PASS at `7376281`.
- `probe_http.py`, `probe_closeout.py`, `probe_gaps.py`: carried R1-R39, R5/R7/R15, G1-G5. PASS at `0a541f7`.
- `probe_restart.py`, `probe_xfer.py`, `probe_load.py`: gate items. NOT RUN at stage 2.
- Planned, not yet written: `probe_s2_yank_freeze.py` (T21, T22 HTTP side), `probe_s2_filter.py` (T23), dashboard extension in `dash_check.mjs` (T24).

## Carried stage-1 requirements (T0)

| R-id | Probe | Positive | Negative | Status |
|---|---|---|---|---|
| R1-R39 | probe_http.py | 117 PASS at `0a541f7` | 4xx/422/409 cases in probe_http | PASS (`0a541f7`) |
| R5, R7, R15 | probe_closeout.py | 18 PASS at `0a541f7` | --network none step (R7) is gate, NOT RUN | PARTIAL |
| G1-G5 | probe_gaps.py (stage-1 tree from `8c0ea3f`) | 23 PASS at `0a541f7` | included in probe_gaps | PASS (`0a541f7`) |
| T0 | all of the above, package = (ecosystem, name) | plain-only run reproduces stage-1 bodies (probe_http) | same name in two ecosystems kept apart (lifecycle T2/T4) | PASS (`0a541f7`) |

## Stage-2 requirements

| T-id | Probe | Positive | Negative | Status |
|---|---|---|---|---|
| T1 | probe_s2_versions.py | explicit wren/heron/crane/plain accepted on release | ecosystem "", "PLAIN", "debian", null, heron "2.0+build", wren "2.0" -> 422 or 409 | PASS (`0a541f7`) |
| T2 | probe_s2_lifecycle.py | exposures carry ecosystem; absent -> plain | release absent field stays plain (versions probe, zz 1.0.0 -> 201) | PASS (`0a541f7`) |
| T3 | probe_s2_versions.py | deployment packages sorted by (ecosystem, package) | mixed-ecosystem scan accepted | PASS (`0a541f7`) |
| T4 | probe_s2_lifecycle.py | ?ecosystem=heron returns only heron; plain and empty results | ?ecosystem=debian -> 422 before lookup | PASS (`0a541f7`) |
| T5 | probe_s2_versions.py | valid text per ecosystem accepted; 64 chars accepted | 65 chars, invalid text, heron "2.0rc" bound, intro == fixed -> 422 | PASS (`0a541f7`) |
| T6 | probe_s2_versions.py | heron "2.0.0" scan matches release "2.0"; crane "1.02" = "1.2" | re-release same version -> 409 already_released | PASS (`0a541f7`) |
| T7 | probe_s2_versions.py | release, scan, exposure, plan keep written text ("3.0" named in plan) | rewritten text fails | PASS (`0a541f7`) |
| T8 | unit tests tests/test_versions.py | plain §3 cases | leading zero, v-prefix rejected | PARTIAL: unit 102 OK at `0a541f7`; no probe mapping yet |
| T9 | unit tests + probe_s2_versions.py | wren spec examples; build metadata ignored | pre-release numeric leading zero rejected | PASS (`0a541f7`) |
| T10 | unit tests + probe_s2_versions.py | heron spec examples and ordering | two suffixes rejected | PASS (`0a541f7`) |
| T11 | unit tests + probe_s2_versions.py | crane spec examples and ordering | epoch without colon, digit run >9 rejected | PASS (`0a541f7`) |
| T12 | check_wi24.py + probe_s2_lifecycle.py | wren 2.0.0 on d1+d2 = 1 slot; crane separate; plain x2 = 2 slots; planner plan passes check_plan | >slots, duplicate (deployment, package), rule-4 short plan | PASS (`0a541f7`) |
| T13 | probe_s2_versions.py + probe_s2_lifecycle.py | yank 200; scan still reports it; later plan skips it | unknown_release 409; already_yanked 409; no state change on refusal | PASS (`0a541f7`); R37 replay part is T21 |
| T14 | probe_s2_lifecycle.py | freeze 201; plan skips frozen day; ops freeze of any team | unknown or other team's deployment 404; until < from 422 | PASS (`0a541f7`); R37 replay is T21 |
| T15 | probe_s2_import.py | stage-1 export imports; quarter continues | foreign doc -> 422; stored-refusal replay not yet mapped | PARTIAL: byte rule FAIL until WI-2.6 |
| T16 | dash_check.mjs | all data-testids present; 5 options; rows = first 50; order exploited > overdue > open | no token -> dashboard-error, no fleet; no external host | PASS (`7376281`, 38/38) |
| T17 | check_wi24.py | planner equals reference on 400 random views; positive controls | check_plan negative controls (9); 0 violations on planner output | PASS (`0a541f7`) |
| T18 | measure2.py (co-lead/designer); verifier reruns final | final loss better than T17 on world_2 | n/a (scored) | NOT RUN (final sha) |
| T19 | Dockerfile/RUN.md review + provenance script | stdlib only, spec-only imports | any third-party import -> FAIL | PLANNED (gate) |
| T20 | probe_s2_versions.py | 1.0.0+001.1234567890 accepted; equals 1.0.0+01 (409 on re-release) | 1.0.0-01 and 1.0.0-1234567890 -> 422 | PASS (`0a541f7`) |
| T21 | probe_s2_yank_freeze.py (planned) | refusals after key step replayed per caller; feed key survives token rotation; 200/201 raise highest day | body 422s (freeze from<day, until<from) not stored; refusals never raise highest day; /freezes feed -> 403; other team's deployment -> 404 | PLANNED |
| T22 | check_wi24.py (done); HTTP side in probe_s2_yank_freeze.py (planned) | yanked release never a target from yank day; frozen-only closure gives [] with rule 4 holding; from-1 and until+1 may upgrade | plan on from or until may not upgrade; yank-only closure gives [] | PARTIAL: planner side PASS (`0a541f7`); HTTP side PLANNED |
| T23 | probe_s2_filter.py | filter before ordering, after and has_more count matching only; combines with deployment_id | ecosystem="" or unknown -> 422 before deployment lookup; feed -> 403 before query | PASS 18/18 at `c7863e9` (local server, fresh data dir) |
| T24 | dash_check.mjs (extended) | exactly 50 row children for >50 matches; refresh keeps select and token; error then restore; same-origin requests | bad token clears rows and shows dashboard-error; baseline 38/38 PASS at `7376281` | PASS 46/46 at `c7863e9`, headless Chrome CDP, max-volume data, A1 exploited seeded (rerun) |
| T25 | check_wi24.py + probe_s2_import.py | every negative control and positive control in check_plan (window, frozen, yanked, not run, not newer, duplicate, slot overflow, underfill, slot identity) | check_plan flags each violation; import replay byte-exact (D12) | PARTIAL: check_plan PASS (`0a541f7`); import byte rule FAIL until WI-2.6 |

## Gate items (every stage, B6) — NOT RUN until the final main sha
- kill -9 restart: probe_restart.py against stage-2 image.
- second-container transfer: probe_xfer.py A->B, with a fresh export from a live s1-final container (`8c0ea3f`).
- stored-refusal replay: repeat each refused Idempotency-Key, body byte-identical, no state change.
- 50 in flight, Docker `--cpus 2 --memory 3g`: probe_load.py.
- `--network none` start: probe_closeout.py R7 step.
- harness stage 2 (suites 1+2): `--out checks/result-s2-<n>`.
- dashboard in headless Chrome: dash_check.mjs at the gate sha.
- 13.5 MB export latency on a quiet machine (settle the unreproduced 2.0 s spike).

## Handoffs
- WI-2.0 (builder copy): nothing to verify.
- WI-2.1 (designer versions.py): T5-T11, T20 PASS at `95b51f2` and `0a541f7`.
- WI-2.2 (builder service): T1-T4, T12-T15 PASS at `95b51f2`/`0a541f7`; T15 byte rule waits WI-2.6.
- WI-2.3 (designer dashboard): T16 PASS at `7376281`; T24 extension planned.
- WI-2.4 (builder planner): T12, T17, T22 (planner), T25 (check_plan) PASS at `0a541f7`.
- WI-2.5 (designer measure): T18 NOT RUN.
- WI-2.6 (builder byte-exact re-serialization): needed for T15/T25 import rule.

## Final round on c7863e9 (verifier)
- T23 probe_s2_filter: PASS 18/18 (local server, fresh data dir), rerun PASS.
- Auditor item 5 exact mix: MIX PASS, probe_s2_mix.py, Docker exposure-s2-final, --cpus 2 --memory 3g, 52 requests, worst 0.030-0.041 s.
- Auditor item 4 / T24: DASHBOARD PASS 46/46 (dash_check.mjs, headless Chrome CDP), A1 exploited seed required.
- Gate 4 kill -9 in Docker: GATE4 PASS 24/24 (gate4_docker.py).
- Gate 6 --network none: PASS (health 200 from inside, no routes, no published ports).
- Gate 7 R33 provenance: PASS (stdlib and local imports only, no pip, no vendored files).
- Gate 8 harness stage 2: --mode host -> checks/result-s2-final (stage 1 pass, stage 2 pass, highest 2); --mode isolated -> checks/result-s2-final-isolated (stage 1 pass, stage 2 pass, highest 2).
