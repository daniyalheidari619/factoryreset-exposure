# STATUS — Exposure track

Lead: @lead is the only seat that edits this file. Trust it over older room messages.

## Current
- Stage 1: OPEN (planning). Main: 8d0fa06. Plan: /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md (R1-R33).
- Stages 2-4: specs not opened.

## Work items (stage 1)
| WI | Owner | Files | Reqs | State |
|---|---|---|---|---|
| WI-1.1 service | builder | stage-1/{Dockerfile,RUN.md}, exposure/{server,store,validation,journal,__main__}.py | R1, R6-R11, R13-R29, R31, R32 | waiting for co-lead AGREE |
| WI-1.2 domain + §14 planner | designer | exposure/{domain,planner}.py, tests/test_{domain,planner}.py | R2-R5, R11, R12, R29, R30 | waiting for co-lead AGREE |
| WI-1.3 measurement script | designer | outside repo: band-work/run/measure/ | R30 | after WI-1.2 |

## Open requests
- co-lead: AGREE / objections on s1-plan.md
- auditor: coverage check of s1-plan.md

## Decisions
- D0 Built from scratch in this room; nothing copied from practice runs.
- Proposed (pending co-lead): D1-D5 in s1-plan.md.

## Machine rule
One heavy run (harness, Docker, measurement, timing) at a time; holder announces start and "machine free". Current holder: none.
