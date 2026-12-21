# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: OPEN (final verification). Main: 8c0ea3f (H1 + H4b merged); vs §14: default -51.1%, largest -54.3%. Plan: /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md (R1-R39; R34-R39 from auditor, run/s1-amendments.md).
- Stages 2-4: specs not opened.

## Work items (stage 1)
| WI | Owner | Files | Reqs | State |
|---|---|---|---|---|
| WI-1.1 service | builder | stage-1/{Dockerfile,RUN.md}, exposure/{server,store,validation,journal,__main__}.py | R1, R6-R11, R13-R29, R31-R33 | PASS d953f69: probe_http 117/117, kill -9 OK, 50 in flight worst 0.063 s, harness s1 pass |
| WI-1.2 domain + §14 planner | designer | exposure/{domain,planner}.py, tests/test_{domain,planner}.py | R2-R5, R11, R12, R29, R30, R33 | PASS 4288180 (tag s1-baseline): 18 unit OK, 5,000-case §14 fuzz 0 mismatches, 0.015 s max volume |
| WI-1.4 service amendments | builder | WI-1.1 files | R34-R39 | PASS d953f69 (incl. 2nd-container import) |
| WI-1.5 rule-4 tests + plan checker | designer | tests/test_planner.py, tests/plan_rules.py | R39 | PASS 6e78396 (7 violation kinds flagged, 722 baseline plans 0 flags, 24 unit OK) |
| WI-1.3 measurement script | designer | outside repo: band-work/run/measure/ | R30 | DONE: run/measure/measure.py (5 seeds × default + largest; check_plan pinned at 6e78396) |
| H1 rank by closed weight | builder | worktree run/wt-s1-h1, planner.py | R30 | KEEP a9a527d, merged: default 71.74M→39.00M (-45.6%), largest 228.38M→121.72M (-46.7%), 0 failures |
| H2 next-window horizon score (on H1) | builder | worktree run/wt-s1-h2, planner.py | R30 | DROP 3349ec0: screen vs H1 default +14.0% loss, largest +15.8% |
| H4 future-proof version choice (on H2) | builder | worktree run/wt-s1-h4, planner.py | R30 | H4b 8921ee8 KEEP, merged 8c0ea3f: vs H1 default 39.00M→35.12M (-10.0%), largest 121.72M→104.38M (-14.3%); plan max 0.168 s |
| H3 expected exploitation via likelihood (on H1) | designer | worktree run/wt-s1-h3, planner.py + view seam | R30 | DROP 0105d72: screen vs H1 default +2.6% loss, largest +2.1% |

## Open requests
- builder: idle (next hypothesis alternates to designer)
- co-lead: H2 3349ec0, then H4 1738685, then H3 0105d72 (screen seeds 1,2 first)
- designer: add max POST /plans latency field to measure.py (no loss-logic change)
- designer: WI-1.3 measurement script
- verifier: idle; checks the final kept revision after the hypothesis loop + auditor's riskiest items
- co-lead: confirm R1-R39 checklist complete (verifier ALL PASS on 8c0ea3f: http 117/117, kill -9, load worst 0.106 s, xfer, gaps 1-5, R33, harness s1 pass -> checks/result-s1-final)

## Decisions
- D0 Built from scratch in this room; nothing copied from practice runs.
- D1-D5 in run/s1-plan.md: Python 3.12 stdlib + one lock; fsynced journal before reply; /tokens role XOR team_id; HMAC-signed export; Idempotency-Key checked at body step.
- D6 Dispatched after resolving all three co-lead objections in writing (R1 owner+check, R33 provenance review, R1 check wording: packages only by scans; exposures by scans/publication; plans/changes neither).

- D9 Stop rule met (H2, H3 both gained <2%); H4b, queued before the second miss, gets the last screen. No new hypotheses in stage 1.
- D8 Final plan verification uses check_plan (rule 3/4), not equality with §14 (auditor: §14 is a starting point, not a requirement).
- D7 Builder takes H1 and H2 back to back because the designer is busy on WI-1.3 (keeps both seats busy); designer takes H3.

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none.
