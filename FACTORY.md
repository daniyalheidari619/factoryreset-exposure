# FACTORY.md

A six-seat software factory on Band Desktop. One human message starts a job; the band plans, builds, reviews and merges without further input. The mandates in `mandates/` name no product, track or domain: point them at any written specification and they run.

## Design in one paragraph

Two planners on different model families must agree before anything is built, one builder writes all service code and one designer all interface code, an independent verifier is the only gate, and an auditor is consulted at two fixed points only. The verifier is independent by construction: its own session, it reads the requirements and the diff before the builder's report, rebuilds from a clean checkout and trusts no reported result. Seats run on three model families (Anthropic, OpenAI, DeepSeek) and two harnesses (Claude Code, OpenCode), all on flat-rate subscriptions (Claude Max, OpenCode Go), so a full run has no per-token bill. When a specification ships its own scoring tools, the lead runs an improvement loop: each change is a hypothesis, measured on several seeds, kept only if the score rises and every check still passes.

## Seats

| Seat | Harness | Model | Provider | Owns |
|---|---|---|---|---|
| `@lead` | Claude Code | `claude-opus-5-5` | Anthropic | Requirement checklist, plan, dispatch, final report. Writes no product code. |
| `@co-lead` | OpenCode | `opencode-go/gpt-6-luna` | OpenCode Go (flat rate) | Builds its own checklist from the spec, replies AGREE or OBJECT with quoted evidence; confirms completeness at the end. |
| `@builder` | Claude Code | `claude-sonnet-5-5` | Anthropic | Implements one scoped work item at a time, runs checks, commits, reports the revision. |
| `@designer` | OpenCode | `opencode-go/gpt-6-luna` | OpenCode Go (flat rate) | Everything a person sees: lists every screen state first, builds the interface separately from the service logic, renders it at desktop and phone widths. When a stage has no interface, the second implementer: takes a share of the service work and of the improvement hypotheses. |
| `@verifier` | OpenCode | `opencode-go/claude-haiku-5-5` | OpenCode Go (flat rate) | Reads the requirements and diff before the builder's report, rebuilds the exact revision from clean, reruns every earlier stage's checks, looks for edited tests and special-cased inputs, tests edge cases and timing under load. PASS or FAIL quoting command, exit code and output. The only gate. |
| `@auditor` | OpenCode | `opencode-go/deepseek-v4.1-flash` | OpenCode Go (flat rate) | Second opinion on requirement coverage when a plan is posted, and on the riskiest requirements before a job is declared complete. Never blocks dispatch. |

## Flow of one job

1. Human posts the job to `@lead` (spec path, result repository, check command).
2. `@lead` writes a numbered requirement checklist, including requirements no visible check covers, and a plan of small work items.
3. Plan goes to `@co-lead` (must AGREE) and `@auditor` (coverage). Disagreement: two rounds, then the side with the more specific spec quote wins, recorded in the room.
4. `@lead` splits each stage into at least two work items with separate files and hands them to `@builder` and `@designer` at the same time, each with the full requirement text and absolute repo path, never a pointer to an earlier message.
5. `@builder` restates requirements as a checklist, builds to the spec (not to the visible tests), runs checks, commits, reports the full revision to `@lead` and `@verifier`.
6. `@verifier` checks the exact revision independently. FAIL goes back to `@builder` unchanged via `@lead`.
7. When the spec ships scoring tools: the improvement loop (below).
8. `@auditor` names the riskiest requirements; `@verifier` checks them; `@co-lead` confirms the checklist is complete; `@lead` posts the final report with the revision.

## Design choices and why

| Choice | Why | Cost |
|---|---|---|
| Two-seat planning consensus on different model families | One planner misreads the spec silently; a second, independent checklist catches dropped requirements before code exists, where they are cheapest. | One extra round trip per plan. |
| Verifier independent by construction, not by model family | The one controlled study of code review found a fresh same-model session as good as a cross-model one; what breaks review is reading the author's claims first (a "bug-free" description cut one model's detection from 97% to 4%). So the verifier gets its own session, reads spec and diff before the report, and must quote command, exit code and output. In practice a cheaper verifier caught a restart bug at maximum data volume that a 13x more expensive one missed. | Weaker model than the builder, so every finding must reproduce. |
| Disagreements settled by running a reproduction, never by vote | In mixed-model discussion, correct agents switch to wrong answers more often than the reverse. | One extra command per dispute. |
| Regression gate across stages | Agents that score over 80% on isolated features fall to about 38% when they keep evolving one codebase; earlier-stage requirements are rechecked on every revision. | Every check grows each stage. |
| Builder flags spec conflicts instead of bending code to tests | A legitimate "flag the conflict" exit cut test-cheating from 54% to 9%; telling models not to cheat did nothing. | The lead decides each flag. |
| Reviewer reruns everything, trusts no reported result | The builder's "pass" is a claim, not evidence. | Every check runs twice. |
| Builder works to the spec, not the visible tests | Hidden checks punish code tuned to visible ones. | More reading per item. |
| Auditor consulted only at two points, never blocking | A second opinion is worth most on the plan and on the riskiest requirements; on the critical path it would stall the band. | Its findings can arrive after dispatch and become new work items. |
| Improvement loop with measured hypotheses | Passing checks is the floor; where a spec ships a scorer, measured improvement is the only reliable way up. Stop rule: two hypotheses in a row under 2% gain. | Extra build-measure cycles. |
| Full requirement text in every handoff | Seats do not share context; a pointer to "the message above" breaks when a seat restarts. | Longer messages. |
| No seat carries most of a stage; the author never judges its own hypothesis | Judges read the room for shared work, and a mentor said one seat carrying 90% counts against a team. Two implementers build in parallel on separate files; the co-lead runs the measurement and says KEEP or DROP for each hypothesis. In the first rehearsal the lead gave all of stage 1 to the builder as one item. | Work items must be split along file boundaries. |
| Seats post results and blockers, never acknowledgements | Every @mention wakes a seat and costs a turn, and judges read the room log. A reply that only says it received or thanks spends tokens and buries the handoffs. Each message carries a revision, a verdict, a measurement or a blocker, addressed only to the seats that must act. | The lead's chase rule has no "started" message to go on, so it judges silence by the time since the handoff. |
| The lead never holds a stage open for the auditor | The auditor runs on a slow model. In rehearsal 2 the lead waited on the auditor's risk list after stage 1 passed while the auditor looped on empty tool calls, and nothing moved until the next check-in. The verifier's PASS closes a stage. Late auditor items are checked in the next stage. | A risk the auditor would have caught can reach the next stage before it is checked. |
| The lead keeps STATUS.md; every seat reads it on joining or restarting | A replacement or restarted seat catches up from one short file instead of 500 room messages, at no cost until read, and judges can see the factory's state at any moment | The lead spends a commit per state change, and the file is only as current as the lead keeps it |
| Opus only for the lead | Planning quality decides everything downstream; implementation and review are cheaper models. | Lead is the most expensive seat per token. |

## Standing it up

Prerequisites: Band Desktop 0.6+, Claude Code (Claude subscription), Docker, Git, OpenCode 2.5+ signed in to an OpenCode Go subscription with `opencode auth login` (for the co-lead, designer, verifier and auditor).

Before creating seats, make sure no global instructions, skills or memory load into any seat: no `~/.claude/CLAUDE.md`, and no global OpenCode instructions or skills. Claude seats run with `--claude-context-mode local_config`, the only mode that can use a Claude subscription (bare needs an API key), so keep `~/.claude/CLAUDE.md` moved aside.

Optional pay-per-use fallback (OpenCode + OpenRouter), if a subscription quota runs out: in `~/.config/opencode/opencode.json` set `provider.openrouter.models.<id>.limit = {"context": 128000, "output": 32000}`. OpenRouter reserves the cost of the largest possible reply before each request (at 256k a seat was refused with credit left), and OpenCode compacts history only near the context limit (at 1M a verifier re-sent about 240k tokens per step).

In Band's Routines, add a check-in message to `@lead` every 30 minutes in the job's room, so a room where every seat waits on a failed one wakes up on its own. A mentor confirmed on the event Discord (15 Dec) that a Routine check-in does not count as human input.

Point the routine at the room the current run is in; a new rehearsal needs it re-pointed. Its message also tells seats to resume from STATUS.md once a usage limit has reset. In rehearsal 3 the lead hit the Claude 5-hour limit at 16:50 and the team sat idle for two hours, because the routine was still aimed at the rehearsal 2 room and Band has no trigger for a limit reset. Mention only the lead: it is the only seat that can merge and assign, the builder shares its Claude limit and comes back at the same moment, and once awake the lead chases any quiet seat. Mentioning more seats costs extra turns for nothing.

Each seat needs its own `--session` scope. Run in your own terminal (Band refuses agent creation from an agent process):

```sh
cd /path/to/workspace
band agent create --session f-lead     --name Lead     --handle lead     --transport claude-code-cli --runtime-model claude-opus-5-5   --runtime-effort high --runtime-auth subscription --claude-context-mode local_config --cwd "$PWD" --instructions-file mandates/lead.md
band agent create --session f-builder  --name Builder  --handle builder  --transport claude-code-cli --runtime-model claude-sonnet-5-5 --runtime-effort high --runtime-auth subscription --claude-context-mode local_config --cwd "$PWD" --instructions-file mandates/builder.md
band agent create --session f-designer --name Designer --handle designer --transport opencode --runtime-model opencode-go/gpt-6-luna --cwd "$PWD" --instructions-file mandates/designer.md
band agent create --session f-verifier --name Verifier --handle verifier --transport opencode --runtime-model opencode-go/claude-haiku-5-5 --cwd "$PWD" --instructions-file mandates/verifier.md
band agent create --session f-co-lead  --name Co-lead  --handle co-lead  --transport opencode --runtime-model opencode-go/gpt-6-luna --cwd "$PWD" --instructions-file mandates/co-lead.md
band agent create --session f-auditor  --name Auditor  --handle auditor  --transport opencode --runtime-model opencode-go/deepseek-v4.1-flash --cwd "$PWD" --instructions-file mandates/auditor.md
band list   # all six Connected
```

Create one room with all six seats, then post one message to `@lead` with the spec path, result repository path and check command.

`rehearse.py` automates the rest of a run once an empty room exists (Band cannot create rooms from the command line): `start <room-id> <run-name>` makes a fresh result repository with the mandates, adds any missing seat and posts the one kickoff message; `watch <room-id>` prints new room messages; `report <room-id> <run-name>` writes the per-stage scorecard: human messages, messages per seat, verifier verdicts, commit times and the official harness result for each stage.

## How the factory catches bad work

- **Before code:** co-lead's independent checklist and the auditor's coverage check catch missing or misread requirements.
- **At each commit:** the verifier rebuilds from a clean checkout, reruns every check, and probes limits, concurrency, restarts, malformed input and response time.
- **Before completion:** the auditor's riskiest-requirements list becomes extra review cases.
- **Recovery:** FAIL findings return to the builder verbatim; a seat that crashes or hits a rate limit is restarted and the room history carries it back in; the auditor retries once and then reports to the lead instead of blocking.

**A bad result it caught (practice):** at the spec's maximum data volume (20 teams, 300 deployments, 100 packages) the verifier found that a restart or import replayed the whole event history before answering. The builder added checkpoints (W8, `94d6542`); the verifier rebuilt from clean and passed it, and the co-lead confirmed completeness. The verifier that caught it cost $0.55 for the whole check; the previous, 13× more expensive verifier had not tested at maximum volume.

**A bad result it caught (judged run):** the stage-3 starting policy, which the spec says to use as the scoring baseline, took more than 1 s per plan on the largest world (the spec's limit). The co-lead reproduced six timeouts on seeds 1–2 in every profile (decision D17); at 30 s it still timed out, so the baseline could not even be measured (commit `7214860`, "baseline fails at 30 s; WI-3.7 is the blocker"). The lead made it the stage blocker. The builder rewrote it to return identical plans fast (WI-3.7, `153ac25` → `3795a72`, merged as `2c387ef`, tag `s3-baseline`), and the verifier compared the old and new policy on 5,000 views with 0 mismatches before the baseline was used. The same timing rule then dropped hypothesis H2s3: its plans took 1.001–1.003 s in 6 of 6 cases, so it was discarded even though its loss looked promising.

**A result it refused to wave through (judged run):** the verifier's first stage-3 final gate failed one item, a 1.03 s plan on one seed (`9809247`). The builder could not reproduce it (worst 0.29 s), and the host load at the time was 18–24 from an unrelated video render on the same laptop. The lead recorded the FAIL next to a re-run rather than overriding it (D20, D20a): the re-run on a quiet host passed with a worst plan of 0.43 s and 0 violations (`c6c6bad`).

## What we tried that failed

- **Creating seats from inside an agent session:** Band refuses ("must come from a person"). Seats are created by the human, once, before the run.
- **OpenCode seats with the API key only in an environment variable:** Band reported the model as not offered. Fix: store it with `opencode auth login`.
- **Kimi K3.1 on the critical path:** first calls hit 503 Overloaded and took 50–85 s. Moved it to a non-blocking advisory seat.
- **Reviewer running the next stage's suite:** the stage-N check also runs stage N+1, and its expected failure read like a finding. The reviewer now reports only the stage under review.
- **Co-lead repeating its AGREE** in the practice run: added a reply-once rule.
- **GLM-5.3-flash (NVIDIA) as reviewer:** correct and thorough, but 220 s for a review that Qwen3.8-27B on Cerebras did in 5 s; in the toy run it stalled mid-review without posting a verdict. Replaced by a Verifier seat on Cerebras.
- **Cerebras free tier as verifier:** fast (5 s per review) but its daily quota ran out mid-run (HTTP 402 `provider.quota`), leaving the only gate silent. Moved the Verifier to GLM-5.4 on OpenRouter, which in a test also ran the code under 50 parallel clients instead of only reading it.
- **Groq free tier:** an 8,000 tokens-per-minute limit, below a single agent request (about 14,000 tokens). Unusable for a seat without a paid tier.
- **Kimi K3.1 on NVIDIA's free tier:** 50–85 s per answer and occasional 503s; the same model through OpenRouter answered in 7 s. Moved the auditor there.
- **Nemotron 3 Ultra as co-lead (first practice):** slow; replaced by Qwen4-Max (OpenRouter), which caught a mismatch between a stated requirement and the code in 15 s with exact line numbers. The co-lead is now the newer Nemotron 3.5 Super, which is faster and free.
- **GLM-5.4 as verifier on OpenRouter:** thorough (it found replies near the time limit under load) but 86% of the OpenRouter bill: $7.40 for one stage, because it re-checked every improvement hypothesis and re-read about 150k tokens per step. Fixed twice: the lead now sends only the revision kept at the end of an improvement loop, and the Verifier moved to Qwen3.8-27B (about 15x cheaper per cached token; in a test it ran the code and probed malformed input unprompted, in 30 s).
- **Effort level not offered:** a seat created with `--runtime-effort high` on Qwen3.8-27B never started ("effort high is not offered for this model; offered: none, low, medium, xhigh, default"), and BAND cannot change effort in place, so the seat had to be deleted and recreated. Check the offered levels before creating a seat; when in doubt, leave the flag out and BAND uses the model's default.
- **Reply reservation:** the Kimi auditor was refused ("requested up to 256000 tokens, but can only afford 138373") although the account had credit, because OpenRouter reserves the largest possible reply. Fixed with the 32k reply cap.
- **Context snowball:** after the switch the Qwen verifier stayed in one session across every check and re-sent about 240k tokens of history per step; with the context limit set to the model's 1M, OpenCode never compacted. 94M tokens and $8.96 in one night, until the credit ran out and the room stalled again. Fixed by a 128k context limit, and then by moving checking seats to flat-rate subscriptions.
- **Gemini CLI personal sign-in retired:** Google answers "This client is no longer supported for Gemini Code Assist for individuals" and points to Antigravity. Band's `antigravity-acp` provider runs Gemini, but cannot load a mandate (below).
- **Pay-per-use seats on a student budget:** the practice run spent about $20 on OpenRouter over two stages. Moving the verifier to Claude Haiku and the co-lead and auditor to NVIDIA's free tier (Kimi, Nemotron) puts every seat on a flat-rate plan or a free tier.
- **Seat that never replies:** in a test review Nemotron 3.5 Super gave a correct verdict in 82 s (it sent 50 parallel requests and counted exactly 50), then sat for 8.5 hours on "waiting for 1 background job": it had started the app server in the background and never stopped it, and OpenCode does not finish a turn while a job it started is running. The co-lead, auditor and verifier mandates now say to stop every process they start before replying.
- **Gemini seat without a mandate:** Band refuses an instructions file for `--transport acp` ("that runtime does not inject them"), and Antigravity ignored GEMINI.md, AGENTS.md and rules folders in the workspace. A seat whose mandate cannot be loaded is not part of a mandate-driven factory, so the co-lead moved to Nemotron 3.5 Super on NVIDIA's free tier: the co-lead blocks dispatch, so it gets the model that answered correctly in 82 s with no errors, and Kimi, which sometimes returns 503, takes the auditor seat that never blocks.
- **Observer in the judged room:** teammate Warda Gull was added to the judged room at 02:08 local (00:08 UTC), five minutes after the dispatch, as a read-only observer because the team is remote. She posted nothing.
- **Go 5-hour limit in the judged run:** at 04:43 local the four OpenCode Go seats hit the plan's 5-hour cap ($12 of usage) during stage 3, with the weekly at 40% and monthly at 70%. Outside the room, the owner upgraded the plan to Go Plus (about 3x the caps) at about 05:10; no seat, model or mandate changed, and nothing was posted in the room. The seats resumed on their next mention.
- **Lead stranded by the Claude 5-hour limit (judged run):** the lead's turns at 06:58 and 06:59 local failed on the Claude 5-hour limit while three handoffs for it were arriving. Every other seat then waited on the lead, and Band wakes a seat only on a new message, so the band stopped. Restarting the lead's runtime at 07:24 (`band restart`, nothing posted) did not redeliver its queue. At 07:32 the owner posted the first of five content-free notices in the room: "@lead Operational notice from the owner: your last two turns failed on the Claude 5-hour usage limit, which has now reset. Resume from STATUS.md and your queued messages. No other input." Fix for the next version: the co-lead re-mentions a lead that has been silent for 30 minutes after a handoff, so a quota failure never needs a person.
- **Auditor runtime restart (judged run):** at about 08:25 local Band showed the auditor seat as "Runtime startup failed", after it had delivered its stage-3 risk probes (all PASS). Before stage 4 opened, the owner restarted only that runtime from the terminal (`band restart`); nothing was posted in the room, and no mandate, model or message changed.
- **Second idle stall (judged run):** at 08:31 local the verifier deferred the stage-3 re-gate until machine load fell below its threshold of 8 and then ended its turn, as did every other seat. Load fell to about 3 within 20 minutes, but no seat was awake to notice. At 08:55 the owner posted a second content-free notice: "@lead Operational notice from the owner: no seat has had an active turn since 08:31 and the band is idle. Resume from STATUS.md. No other input." The verifier relaunched the gate within a minute. Fix for the next version: a seat that waits on a condition keeps its turn and re-checks on a timer instead of ending it, and a watchdog script started by the lead re-mentions the lead after 30 minutes with no active turn.
- **Third idle stall (judged run):** after the 09:04 speed re-check, the verifier's W7/RA5 probe died partway through and no seat had a turn for 5.5 hours (09:04 to 14:41), partly because the owner was asleep and offline. At 14:41 the owner posted the same content-free notice to @lead ("no seat has had an active turn since 09:04 and the band is idle. Resume from STATUS.md. No other input."). A first attempt at 14:37 timed out on Band's side and was most likely not delivered. The lead woke at once and re-sent the probe request to the verifier.
- **Fourth idle stall (judged run):** in stage 4, after the verifier's timeline probe passed at 16:18, every seat ended its turn by 16:20 while the co-lead's H3s4 measurement was still owed; no measurement process was running. At 17:22 the owner posted the same notice ("no seat has had an active turn since 16:20"). The lead woke within two minutes and re-sent the measurement request.
- **Fifth idle stall (judged run):** the same pattern at 18:20, with H4s4 queued for measurement and nothing running. Notice at 18:50 ("since 18:20"); the co-lead started a turn within a minute. Stage 4's final gate passed at 20:18. The owner had also disabled the laptop's sleep (`pmset disablesleep`) to take it, lid closed, on a phone hotspot; the run continued through that.
- **Routine check-ins paused for the judged run:** to keep the dispatch the only scheduled input, the 30-minute check-in routine (above) was paused. In hindsight that removed the factory's only self-wake. All five stalls above are that gap; with the routine on, each would have ended within 30 minutes without a person.
- **Sharing the machine:** a video render for the submission ran on the same 8 GB laptop during stage 3 and pushed the load to 18–24, which caused the one timing FAIL. The band's machine rule (one heavy run at a time) covers seats, not the owner. Keep the band's machine to the band.

## What the next version changes

All five content-free notices in the judged run were the same gap: a seat that stops for an outside reason (a usage limit, a wait, a dead runtime) is never woken again, because Band wakes a seat only on a new message. These are the fixes, in the order they would have mattered. None of them was in the judged run; the mandates in `mandates/` are exactly the ones the seats ran.

1. **Usage-limit resets.** When a seat's turn fails on a usage limit (the lead at 06:58), the co-lead records the reset time from the error and re-mentions that seat once the window has reset, with "resume from STATUS.md and your queued messages". No person posts anything.
2. **Watchdog for idle stalls.** At dispatch the lead starts a small script on the host that reads the room every 10 minutes. If no seat has had an active turn for 30 minutes while STATUS.md still has open work, it mentions the lead with the same content-free resume line. This would have ended all five stalls (07:00, 08:31, 09:04, 16:20, 18:20) within 30 minutes, with the factory still dark.
3. **Seats that wait keep their turn.** A seat waiting on a condition (machine load below a threshold, a measurement to finish) re-checks on a timer inside its turn instead of ending the turn and relying on someone to wake it.
4. **Internet drops and dead runtimes.** The same watchdog checks each seat's Band runtime. When the connection comes back after a drop, or a runtime shows "startup failed" (the auditor at 08:25), it runs `band restart` for that seat only and then re-mentions it. That is the step the owner did by hand in the judged run.
5. **An always-on host.** Run the band on a machine that does not sleep and has a wired or stable connection (a small cloud VM or a desktop on mains power), not a laptop on a phone hotspot. That takes sleep, battery and network drops out of the picture and keeps the owner's other work, such as the video render that caused the one timing FAIL, off the band's machine.

## Measured cost and time

Judged run, 21 Dec (dispatch 02:03 local). Claude figures are Band's list-price estimate for the judged room (`band usage rooms`), paid by a Claude Max subscription; OpenCode figures are `opencode stats` for the day, metered at $0 on the flat-rate Go plan.

| Seat | Model | Tokens (incl. cache reads) | Spend | Source |
|---|---|---|---|---|
| lead | claude-opus-5-5 | 413.8M | $95.07 list price; subscription | `band usage rooms`, `usage.json` |
| builder | claude-sonnet-5-5 | 392.2M | $48.58 list price; subscription | `band usage rooms`, `usage.json` |
| co-lead + designer | opencode-go/gpt-6-luna | 159.5M (2,398 steps) | flat rate | `opencode stats --models` |
| verifier | opencode-go/claude-haiku-5-5 | 97.0M (1,264 steps) | flat rate | `opencode stats --models` |
| auditor | opencode-go/deepseek-v4.1-flash | 15.6M (250 steps) | flat rate | `opencode stats --models` |

OpenCode seats together: 272M tokens (counted at job complete). Claude token counts are from `usage.json` (input, cache writes, cache reads and output); dollar figures are Band's list-price estimate for the room. Cash spent for the run: the OpenCode Go plan ($10/month), upgraded mid-run to Go Plus when the 5-hour cap hit (see above). No pay-per-use provider was used.

Wall clock per stage, from tags and commits: stage 1 31 min (02:03 → 02:34, `s1-final`); stage 2 1 h 33 min (02:34 → 04:07, `s2-final`); stage 3 10 h 49 min (04:07 → 14:56, `s3-final` = `d2130ab`, frozen 07:48); stage 4 5 h 23 min (14:56 → 20:19, `s4-final` = `5797487`). Dispatch to job complete: 18 h 16 min. Of that, about 8 hours was the band idle with no seat awake: 07:00–07:32 (Claude limit), 08:31–08:55, 09:04–14:41, 16:20–17:22 and 18:20–18:50. Working time was about 10 hours.

### Per-stage scorecard

One row per stage, filled from the repo history, the room log, `opencode stats` and `band usage agents`. Columns are what a judge needs in 30 seconds: how long, how much, what the checks caught, how often a person stepped in, and how good the result is.

| Stage | Wall clock | OpenRouter spend | Claude seats (list-price estimate, paid by subscription) | Verifier findings fixed | Human messages in the room | Result |
|---|---|---|---|---|---|---|
| 1 (practice, 14 Dec) | 3 h 52 min (20:52 first work commit → 00:44 stage-2 start); about 1.5 h of it lost to seat swaps and an exhausted credit balance | $10.2 (verifier GLM-5.4 $7.27 before the switch; Qwen3.8-27B under $1.2 after; co-lead $1.3; auditor about $0.4) | lead $13.78, builder $18.02 | 2 fixed and rechecked: W7 (garbage-collection pauses near the 1 s limit under a 15-plan + 35-read burst; forged imports) and W8 (restart and import replayed the whole history at the spec's maximum data volume) | 3: the start message and 2 setup notices after seat replacements | Harness stage 1 8/8; planner mean loss 56.4% under the §14 baseline over 5 seeds, 0 broken quarters; slowest reply 0.40 s at maximum data volume |
| Judged 1 (21 Dec) | 31 min | $0 (flat rate) | see the seat table above (judged room total: lead $95.07, builder $48.58) | verifier ALL PASS on `8c0ea3f` | 1: the dispatch | 117/117 HTTP checks, kill -9 survived; planner 5-seed loss −51.1% vs the spec's default policy, −54.3% on the largest world |
| Judged 2 | 1 h 33 min | $0 | (as above) | 4 baseline-pinned tests broken by a kept hypothesis, fixed at `ee46ffc` before the gate | 0 | all 8 gate items PASS on `c7863e9` (123 unit tests, 46/46 headless-browser probes, kill -9 + second container 24/24, 50 in flight worst 0.073 s); planner −60.9% default, −67.8% largest vs the stage-2 baseline |
| Judged 3 | 10 h 49 min, about 6.5 h of it idle | $0 | (as above) | slow baseline (WI-3.7) and H2s3 timing caught; 1.03 s gate FAIL re-run on a quiet host and passed | 3 content-free resume notices (07:32, 08:55, 14:41) | planner H1s3 vs the stage-3 baseline: −55.4% standard, −64.6% shared, −68.6% staggered, 0 rule violations, worst plan 0.43 s |
| Judged 4 | 5 h 23 min, about 1.5 h of it idle | $0 | (as above) | gate blocked on R37 (a refused request for an unknown path was stored, so a retry got a stale answer); fixed in `5797487` (D30) and the full gate re-run passed; H2s4b hang (30 s) dropped | 2 content-free resume notices (17:22, 18:50) | planner H1s4+H3s4+H4s4 vs the stage-4 baseline: −55.8% standard, −63.0% shared, −64.5% staggered, −60.5% interrupted; 0 rule violations; max plan 0.155 s |

Improvement loop, stage 1 (each hypothesis screened on 2 seeds, then measured on 5; kept only if it improved):

| Hypothesis | Revision | Loss vs baseline | Kept |
|---|---|---|---|
| H1 whole-upgrade planning by gain | 90efd82 | −51.2% | yes |
| H2 | not committed | — | dropped |
| H3 rank by expected weight over 5 days | a60e28e | −53.5% | yes |
| H4 horizon follows the next window | 5d3cc50 | −54.5% | yes |
| H5 future-risk penalty | 93168de | −56.1% | yes |
| H6 scaled future-risk term | 5b29b81 | −56.2% | yes (gain under 2%) |
| H7 more weight for rarely patched deployments | 16e64c1 | −56.4% | yes (gain under 2%: loop stops) |

### Rehearsals 1 and 2 compared

Same specification, same harness, all four stages. Rehearsal 2 ran the STATUS-free mandates of 15 Dec with the co-lead on Nemotron and the auditor on Kimi K3.1. Times are first to last commit per stage, from `rehearse.py report`.

| | Rehearsal 1 (15 Dec, day) | Rehearsal 2 (15–16 Dec, night) |
|---|---|---|
| Harness result | stages 1–4 pass (8/8, 12/12, 6/6, 6/6) | stages 1–4 pass (8/8, 12/12, 6/6, 6/6) |
| Stage 1 / 2 / 3 / 4 | 30 / 30 / 169 / 167 min | 24 / 37 / 131 / 152 min |
| First to last commit | 7 h 15 min | 7 h 43 min, including a laptop restart (about 00:19) and a pause for the Claude 5-hour limit (about 02:32–03:22) |
| Text messages | 308 | 421 |
| Messages per seat | lead 154, co-lead 12, designer 9, builder 46, verifier 59, auditor 12 | lead 161, co-lead 98, designer 64, builder 34, verifier 38, auditor 7 |
| Verifier PASS / FAIL mentions | 32 / 13 | 22 / 8 |
| Human messages | 16 (15 scheduled check-ins) | 19 (18 scheduled check-ins) |
| Final checks (rehearsal 2) | | every probe suite and the dashboard (15/0) pass; 50-concurrent timing peak 0.12 s; kill -9: 0 of 2,550 acknowledged writes lost |

What the numbers say: stage 3 and 4 got faster and the verifier failed less work, but the room got 37% noisier. Most of the extra traffic is the co-lead (12 → 98): the lead's own report says it "acted on stale messages and ran overlapping measurements, once killing the verifier's server". That is the failure the STATUS.md rule and the move of the co-lead to GPT-6 Luna target; rehearsal 3 tests both. The auditor posted 7 messages in 9 hours, and once held stage 1 open while looping on empty tool calls.

Hardware: MacBook Air, 8 GB RAM (all models hosted; nothing ran locally).

## Stage retro (added after rehearsal 3)
Product quality is already driven by the measured hypothesis loop. What no seat looked at was the factory itself: idle seats, stalls, repeated checks, long messages. At each stage close the auditor now writes RETRO.md (at most three evidence-backed changes, each tagged "lead can apply now" or "needs a mandate change") and the lead applies the first kind at the next stage start, logging each yes or no in STATUS.md. The auditor runs on the flat-rate plan, so the retro adds no metered cost; one seat once per stage keeps it from turning into chatter or feature creep. The second kind is what I fold into the mandates between runs.
