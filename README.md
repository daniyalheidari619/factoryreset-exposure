# FactoryReset: a six-seat dark factory on Band

**Track:** Exposure (Dark Factory Hackathon, Starfield Labs × Band, 14–22 Dec 2026)
**Team:** FactoryReset (Daniyal Heidari, Warda Gull)
**Stage reached:** 4 of 4 (all stages closed and frozen) · **Delivery time:** 18 h 16 min, 02:03 → 20:19 local on 21 Dec, about 8 h of it idle (first to last seat message in `room.json`)
**Presentation:** [slides (PDF, 13 pages)](docs/FactoryReset-presentation.pdf)

No human wrote any code in `stage-*/`. Every line came out of the seats' work in the Band room recorded in `room.json`. The human input in the submitted run was one dispatch message, plus five content-free resume notices when every seat had gone idle (Band only wakes a seat on a new message). Each notice is quoted, with the reason, in `FACTORY.md` under "What we tried that failed".

## How to read this repository

| Path | What it is |
|---|---|
| `FACTORY.md` | The factory: seats, design choices and why, how it catches bad work, what failed, measured cost and time. Enough to stand it up yourself. |
| `mandates/` | One standing instruction file per seat (`lead`, `co-lead`, `builder`, `designer`, `verifier`, `auditor`). Generic: no product, endpoint or field names. Each starts with its harness, model and effort. |
| `room.json` | The full Band room of the submitted run, downloaded unchanged. |
| `usage.json` | Claude Code token use per model, from `python -m harness usage`. OpenCode seats are reported in `FACTORY.md`. |
| `STATUS.md` | The lead's state file, as the band left it: every decision, work item and verdict with its commit. |
| `docs/run/` | The lead's plans, work-item briefs and hypothesis briefs for each stage, and the verifier's gate logs, exactly as the band wrote them outside the repository during the run. |
| `stage-1/` … `stage-N/` | One complete service per stage, each with `Dockerfile`, `RUN.md` and source. Each stage was copied from the one before and extended. |

## The factory in short

| Seat | Harness | Model | Role |
|---|---|---|---|
| Lead | Claude Code | claude-opus-5-5 | Plans, dispatches and keeps STATUS.md; writes no code |
| Co-lead | OpenCode | gpt-6-luna (OpenCode Go) | Independent requirement checklist; must AGREE before work starts; measures each improvement hypothesis and says KEEP or DROP |
| Builder | Claude Code | claude-sonnet-5-5 | Implements one work item at a time |
| Designer | OpenCode | gpt-6-luna (OpenCode Go) | Everything a person sees (the dashboard), the measurement script, and alternate improvement hypotheses |
| Verifier | OpenCode | claude-haiku-5-5 (OpenCode Go) | Reads spec and diff first, rebuilds from clean, reruns every stage's checks; the only gate |
| Auditor | OpenCode | deepseek-v4.1-flash (OpenCode Go) | Second opinion on requirement coverage and the riskiest requirements; never blocks |

Three model families (Anthropic, OpenAI, DeepSeek) and two harnesses. The verifier is independent by construction: its own session, spec and diff read before the builder's report, every check rerun from a clean build. Four of the six seats run on the OpenCode Go flat-rate plan.

## Results

| Stage | Band's gate | Planner (5 seeds, vs the spec's starting policy) |
|---|---|---|
| 1 | verifier ALL PASS on `8c0ea3f` (tag `s1-final`); 117/117 HTTP checks; survives kill -9 | loss −51.1% default, −54.3% largest |
| 2 | all 8 gate items PASS on `c7863e9` (tag `s2-final`), incl. the dashboard: 46/46 headless-browser probes | loss −60.9% default, −67.8% largest |
| 3 | verifier gate PASS on `d2130ab` (tag `s3-final`): 62/62 risk probes, gates 1–8, timing re-run on a quiet host; the slow starting policy was rewritten first and proven identical on 5,000 views | loss −55.4% standard, −64.6% shared, −68.6% staggered; 0 rule violations; worst plan 0.43 s |
| 4 | full gate PASS on `5797487` (tag `s4-final`) after a blocked gate (R37) was fixed and re-run | loss −55.8% standard, −63.0% shared, −64.5% staggered, −60.5% interrupted; 0 rule violations; max plan 0.155 s |

Shipped-check results on a fresh clone (`python -m harness run --track exposure --repo . --all --mode isolated`): every folder claims its own stage with every shipped check passing (stage-1 → 1, stage-2 → 2, stage-3 → 3, stage-4 → 4; highest contiguous stage 4), each stage also passing all earlier stages' checks and upgrading from the folder before it (run `3f74b58e`, 21 Dec, isolated mode).

## Run a stage yourself

Follow the `RUN.md` in that stage's folder. Each builds from its `Dockerfile` with no outbound network at run time.

## What we reused

Band Desktop, Claude Code, OpenCode, and the challenge repository's harness and scaffold. One global skill was installed on the machine and so was available to the seats: `find-skills` (it helps an agent search for other skills; no seat needed it for the work). No global CLAUDE.md, AGENTS.md or memory was loaded. Nothing else.
