# Stage 4 plan (exposure track) — revisions, late scans, known reads, accepted risk

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-4.md (read it whole; quotes below are short).
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-4/, built from s3-final (d2130ab). Stages 1-3 frozen.
World: challenges/exposure/test/world_4.py, PROFILES = standard, shared, staggered, interrupted (LATE=14, late scans 8 %, failed upgrades 10 %,
acceptances 15 %/day of low-severity week-old exposures, known audits at as_of = known - {0,4,9}, late exploit flags 35 % with `since`).

## Requirements (X0-X18)
X0  Stages 1-3 keep holding (R1-R39, T0-T25, V0-V13 + W1-W9), with the changes below.
X1  POST /advisories/{id}/amendments (feed): `day` + at least one of `ranges` (1-10, §3/§7 + per-ecosystem order) and `severity` (0-100); else 422.
    Idempotency-Key as §12. 200 {"advisory": {...}}. Unknown advisory 404 not_found. Withdrawn advisory 409 withdrawn. stale_time per §3.
X2  POST /advisories/{id}/withdrawal (feed): `day` only (other fields 422). Idempotent. 409 withdrawn if already withdrawn.
X3  Advisory record shows current `ranges`, `severity`, and always `amended_day` (last amendment day or null) and `withdrawn_day` (or null).
    Flagging a withdrawn advisory: 409 withdrawn (D21: withdrawn is checked before already_exploited).
X4  Exploit flag `since`: integer 0..flag `day`, else 422; `since` < published_day 409 before_publication; exploited_day = since, else flag day.
X5  Moments: requests ordered by `day`, same day by acceptance order. A deployment runs at a moment what its last scan up to that moment reported.
    An advisory has at a moment the ranges/severity of its last amendment up to it (or as published); covers nothing before publication or
    after withdrawal. An exposure runs from the moment rule 2 starts to hold until it stops; `opened_day` = day of its first moment.
X6  Rule 5 restated: fix_by = opened_day + §9 band for the advisory's severity ON THE DAY READ (highest accepted day, or as_of). overdue/weights follow.
X7  Open exposure = holds now. as_of shows each day as known NOW, including what late scans received afterwards say about it.
X8  Late scans: scan `day` may be up to 14 below the highest accepted day; lower is 409 stale_time; all other requests keep §3. A lower-day scan
    changes what runs only until the deployment's next later scan. last_scan_day = highest scan day. A late scan does not lower/raise the
    highest accepted day beyond §3 (it rises only with a higher day).
X9  `known` on GET /exposures and GET /summary, only with as_of: as_of <= known <= highest accepted day; otherwise, or known without as_of,
    422 validation_failed, checked after as_of. Shows day as_of as known at end of day known: only requests accepted before the service first
    accepted a request with day > known. D24: the cutoff is by GLOBAL ACCEPTANCE SEQUENCE: let c = the acceptance seq of the first accepted
    request with day > known (or end of log); the view uses only requests with seq < c, replayed in (day, seq) order. A late scan accepted
    after a higher-day request is excluded even if its day <= known (probe: day-10 request, then late day-4 scan; known=5 excludes the scan,
    known=10 includes it).
X10 POST /acceptances (team own deployments, ops): {deployment_id, advisory_id, until, day}; until >= day (else 422); unknown deployment or
    another team's to a team 404 not_found; no OPEN exposure of that deployment to that advisory (incl. unknown advisory) 409 not_exposed;
    Idempotency-Key as §12; 201 {"acceptance": {deployment_id, advisory_id, from: day, until}}.
X11 Accepted on day d: some acceptance with from <= d <= until. Every exposure record carries `accepted_until` (highest until covering the day
    read, or null). Accepted -> not overdue, weight 0 (summary risk, loss). Rule 4 does not count exposures accepted on the plan's day.
X12 Failed upgrades: the deployment keeps what it ran; only scans change what runs (rule 1). No assumption that plan upgrades happened.
X13 POST /_test/import accepts a stage-3 export (no amendments/withdrawals/acceptances; quarter continues; pre-export responses repeat
    byte-exact). After it: a scan dated before the document's highest day is 409 stale_time; `known` must be >= that day, earlier 422.
    Stage-1 and stage-2 imports keep working with their floors.
X14 Stage-4 export/import round-trip keeps every new state (amendments, withdrawals, since, late scans, acceptances) and every as_of/known read
    byte-identical; idempotent replay survives restart and import.
X15 Performance at max volume (world_4 largest, 180 days): every request < 1 s incl. as_of+known reads and plans; export < 1 s; import/reset < 10 s.
X16 Starting policy (baseline, D13): stage-3 starting policy with every open exposure accepted on the plan's day left off the list.
X17 Quarter loss better than X16 on world_4, every profile (standard, shared, staggered, interrupted): hypothesis loop.
X19 (auditor) §12 retry contract for every new POST (amendments, withdrawal, acceptances; the flag already is): Idempotency-Key required
    (missing/invalid 422, nothing changes); same key+body replays the first response byte-identical, including after restart and including
    a stored refusal (e.g. 404 for an unknown advisory stays 404 after it is published); same key with another body or path 409
    idempotency_key_reuse; repeat recognised before stale_time and before withdrawn. Owner: builder (route wiring, WI-4.1); probe: verifier.
X18 Delivery: stage-4/ own Dockerfile, RUN.md, source, stdlib only, spec-only provenance; dashboard keeps working (T16/T24) with the new fields.

## Work items (parallel; separate files)
WI-4.0 builder: copy s3-final stage-3/ -> stage-4/ byte-identical; commit; harness stage 4 sample run as starting point.
WI-4.1 builder (X5-X9, X12-X15; files store.py, history.py, domain.py, journal.py, transfer.py, api.py wiring, validation.py for scans/known,
       tests/test_service_*): moment timeline core. Accepted-request log ordered by (day, accept seq); per-deployment scan timelines with late
       insertion (14-day window); exposure intervals derived from scan + advisory timelines; as_of re-derived from timelines (replacing
       end-of-day snapshots where they cannot see late scans); `known` as the acceptance-sequence prefix before the first accepted request with day > known (D24), replayed in (day, seq) order; fix_by by severity on the day read;
       stage-3 import + floors; stage-4 export. Must stay < 1 s at max volume: incremental per-deployment recomputation, no full replays per read.
WI-4.2 designer (X1-X4, X10, X11; new files exposure/revisions.py, exposure/acceptances.py + tests/test_revisions.py, tests/test_acceptances.py):
       pure, store-independent functions and validators: advisory state at a moment (ranges, severity, published/withdrawn bounds, exploited_day
       with since), acceptance coverage for (deployment, advisory, day) -> accepted_until, body validation and error precedence for the four new
       endpoints. Contract below; builder wires routes/storage.
WI-4.3 designer (X16, X11 rule 4; files planner.py, tests/plan_rules.py, tests/test_planner.py): starting policy = s3-baseline (2c387ef fast
       walk) + accepted-on-plan-day filter, FAST from the start (each plan < 0.3 s at max volume; lesson WI-3.7); check_plan updated: rule 4
       ignores accepted exposures, uses the advisory's ranges at the plan's moment, withdrawn advisories close nothing; negative controls. Tag s4-baseline.
WI-4.4 designer, outside repo: run/measure/measure4.py (world_4, 4 profiles, 5 seeds, pinned checker, JSON with command/revisions, load recorded per G1).
WI-4.5 verifier, continuous: probes per X1-X15 on each committed revision (coverage-s4.md, one row per X id + inherited gates).
WI-4.6 verifier, final gate on the frozen sha (F4): inherited gates 1-8, previous-stage imports (s1/s2/s3-final exports, byte-exact), X1-X18,
       harness stage 4 isolated; every coverage-s4.md row PASS with sha/command/exit code before close (C1, G4).
Hypotheses after s4-baseline: H1s4 = port the kept H1s3 planner + acceptance filter (builder); then alternate builder/designer.

## Contract (designer owns revisions.py/acceptances.py; builder consumes)
revisions.advisory_at(adv_events, moment) -> {ranges, severity, covers: bool, exploited_day}; moment = (day, seq).
revisions.validate_amendment(body) / validate_withdrawal(body) / validate_flag(body, advisory) -> (status, error) or None; precedence fixed in tests.
acceptances.accepted_until(acceptances_for_pair, day) -> int | None; acceptances.validate(body, caller, store_view) -> (status, error) or None.

## Decisions proposed
D21 409 withdrawn is checked before 409 already_exploited and before before_publication on a withdrawn advisory ("Amending, withdrawing or
    flagging a withdrawn advisory is 409 withdrawn").
D22 not_exposed is judged on exposures OPEN at the highest accepted day after the request's day is applied (an acceptance does not move time back).
D23 A late scan inside the window is accepted with 200 and does not change the highest accepted day; idempotent repeats are recognised before
    stale_time (§12).

D24 known cutoff by global acceptance sequence (co-lead objection 1, spec X9 quote), then replay in (day, seq) order.

## Process (retro G1-G5 from run/s3-retro.md, applied)
G1 every timing run records 1-min load at start/end, counts only at load <= 8, re-runs a >1 s request once if load was > 8.
G2 a time-only DROP with loss unmeasured is re-measured on a quiet host before it counts as a stop-rule miss or cancels its repair.
G3 heavy runs: unique container name + owner + sha announced before launch; never parallel.
G4 a gate verdict is invalid while any coverage row is PLANNED/PARTIAL.
G5 gate preflight: fresh clone at the frozen sha; every probe's checker/fixture argv checked before the first request.
Earlier binding: D0-D20a, C1-C3, F1-F7, retro A/B. Measurement tools built in this room only (D18).
