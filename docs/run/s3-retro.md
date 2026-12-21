# Stage 3 retro (auditor), applied at stage-4 start
G1 Timing preflight: record 1-min load at start/end of every timing gate; count only runs at load <= 8; re-run a >1 s request once if load was > 8. (= D20a, made standing)
G2 A time-only DROP with loss unmeasured is re-measured on a quiet host before it counts as a stop-rule miss or cancels its repair hypothesis. (Critique of D19/H4s3; applies from stage 4; stage 3 is not reopened because its gate already passed on a frozen sha and reopening would mean a new sha and a full re-gate.)
G3 Heavy-run reservation: unique container name + owner + sha announced before launch; no parallel launches.
G4 A gate verdict is invalid while any coverage row is PLANNED/PARTIAL (reinforces C1).
G5 Gate preflight: fresh clone at the frozen sha; every probe's checker/fixture argv checked before the first request.
