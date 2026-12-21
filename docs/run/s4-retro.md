# Stage 4 retro (auditor), for the record

Five process proposals. Each has the rule, then the stage-4 evidence.

H1 Contract-conflict pass before a requirement or probe adaptation is approved.
A new requirement, or a change to an inherited probe's expectation, that touches a cross-cutting
rule (stage-1 §4 check order, §12 keys) must quote the governing clause and name the prior-stage
test that enforces it; an inherited probe may change only with that quote. (My own miss: I proposed
X19 (d), "a stored 404 for unknown A9 survives A9's publication", and did not check it against §4,
where a path-404 is decided before the key step and is never stored. Plan review missed it too. The
builder built it as briefed and the light retry probe was adapted to it, so the conflict surfaced
only when the final gate ran probe_http on frozen 737a9e2. D30 and 5797487 fixed it, but the freeze
was void and the whole gate re-ran.)

H2 Risk-probe register keyed by the request, not by a convenient probe.
coverage-s4.md gets one row per risk probe the auditor actually sends (requirement, inputs,
expected, result); each row is PASS, FAIL, ADAPTED (with clause), or SUBSUMED BY <row>. (My five
items at 17:44 were X9+D24 known, X19 + token rotation + withdrawn with a different key, X5/X7/X8
late scan, X14 round-trip, X10/X11/X16 acceptance bounds. The final "Auditor's five probes" table
lists s1 import, stage-2 B6, yank/freeze, revised X14 and 50-in-flight. X19's token-rotation repeat
and the different-key withdrawal → 409 withdrawn have no probe row anywhere, yet the verdict cites
"auditor's five probes pass" from rows that mostly are not those five.)

H3 Persist a measurement verdict before posting it.
Write each measure verdict atomically to run/measure/<label>.verdict.txt (sha(s), seeds, profile
numbers, failures, command) before the room post; after a post failure or a session restore the
lead reads that file before re-dispatching, and the seat reposts from it. (Co-lead's H4s4 result
could not be posted after Band API HTTP 500/timeouts at 16:16; at 16:50 the lead's status said the
5-seed run had not started, and the owner's resume notice was what restarted the work. A file on
disk would have made the verdict visible without the room.)

H4 Wall-clock assertions out of the correctness suite; a timing outlier must repeat before it
drives a repair.
The unit suite tests behaviour only; timing lives in the dedicated harness, which records 1-min load
per sample (G1) and reports best-of-N; one sample ≥ 1 s at load ≤ 8 is flagged and re-run at the
same sha/seed/profile before it opens a WI or blocks a freeze. (The D25 budget test flaked at
0.411 s against 0.3 s under a load spike to 15 and was raised mid-loop to 0.5 s (D25a). The 1.096 s
baseline plan at load 3.99–6.25 opened WI-4.8 and D26 cap/prune; the same baseline arm peaked at
0.151 s in the full run — the lead called it a one-off.)

H5 Encode a non-gating ruling in the check itself.
When a gate row is ruled non-gating, put the ruling id in a waiver inside the check (or fix its
oracle) with the invariant that replaces it, so the exit code means what it says and no seat must
re-request the ruling at each stage. (check_wi24 returned 21/22 on T17 at the stage-4 gate — the
stage-2 planner compared against its starting policy. The verifier paused for a ruling; the lead
repeated the stage-3 ruling under D13/D8, and it stands as the sole exception in the final table.
The same interruption happened at the stage-3 gate.)
