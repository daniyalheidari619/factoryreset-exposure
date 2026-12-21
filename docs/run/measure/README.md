# Stage 1 quarter measurement

`measure.py` runs committed Stage 1 source locally (no Docker required) against
the challenge's `world_1` simulator. It compares the requested service revision
with the §14 policy at the `s1-baseline` tag, using the same generated quarter
for each seed. The JSON reports each seed's loss and a separate mean for every
profile; a one-line profile-by-profile summary is also printed.
Each run also records the slowest `POST /plans` request as `plan_seconds_max`
in seconds.
Every plan is checked with the trusted WI-1.5 checker pinned at
`6e783967aa3a1e07585447a646dc38d18e32c679`, so a candidate cannot change the
checker used to evaluate itself. Override that revision with `--checker-ref`
only when intentionally adopting a reviewed checker update.

Run from the challenge checkout with its Python 3.12 environment:

```sh
.venv/bin/python /Users/daniyalheidari/dark-factory/band-work/run/measure/measure.py \
  --rev <committed-result-sha>
```

By default, the script tests seeds `1,2,3,4,5` and prints JSON to stdout and
the summary to stderr. To save JSON to a file, use `--json path/to/results.json`.
For a quick screen, use:

```sh
.venv/bin/python /Users/daniyalheidari/dark-factory/band-work/run/measure/measure.py \
  --rev <committed-result-sha> --seeds 1,2
```

The script extracts only committed files with `git archive`; uncommitted changes
are not measured. Each seed runs both `make_quarter`'s default profile and the
maximum-volume profile returned by `world_1.largest()`. Every `/plans` response is
checked with the committed `stage-1/tests/plan_rules.py` checker before
`World` carries out the upgrades. A `WorldError` or another run error is
recorded as a failure, makes the overall status `failure`, and gives the
process a non-zero exit status. Loss means lower is better.

The `s1-baseline` tag contains the domain and planner baseline but predates the
service implementation. Therefore the baseline comparison uses the service
source from `--rev` and overlays only `domain.py` and `planner.py` from
`s1-baseline`. This holds service behavior constant while measuring the
candidate planner against the exact tagged §14 policy. The JSON reports both
the service revision and policy commit/ref so this composition is explicit.

The measurement runner itself uses Python's standard library. The challenge
environment supplies the `httpx` dependency imported by `world_1.py`.

## Stage 2

`measure2.py` runs committed `stage-2/` source against `world_2`, comparing the
requested candidate with the T17 starting policy. It tests both the default
quarter and `world_2.largest()` with seeds `1,2,3,4,5`. The baseline uses the
candidate's complete service snapshot with **only** `exposure/planner.py`
overlaid from `--baseline-ref` (default: `s2-baseline`). Every `/plans`
response is checked by the `stage-2/tests/plan_rules.py` and ecosystem version
ordering extracted from `--checker-ref` (default: the baseline ref), independent
of the measured service. Checker failures and `WorldError`s fail that run and
make the command return non-zero.

Run with the challenge checkout's Python environment:

```sh
.venv/bin/python /Users/daniyalheidari/dark-factory/band-work/run/measure/measure2.py \
  --rev <committed-result-sha>
```

For a two-seed screen, use `--seeds 1,2`. Save the complete JSON artifact with
`--json path/to/results.json`; it includes per-seed losses and checker outcomes,
per-profile means, `plan_seconds_max`, the exact command and working directory,
and resolved candidate, baseline, and checker revisions. The default baseline
tag is required for a comparative run; until it exists, a development run can
pass an explicit committed ref with `--baseline-ref <sha> --checker-ref <sha>`.

## Stage 3

`measure3.py` runs committed `stage-3/` source against `world_3` in its
`standard`, `shared`, and `staggered` profiles. It compares the candidate with
the Stage 3 baseline planner (default `s3-baseline`), overlaid onto the same
candidate service snapshot. Each plan is checked by the independently pinned
checker at `329a81d`; candidate plan requests have a one-second limit, while
baseline requests use a separate 30-second diagnostic limit by default.

Run with the challenge checkout's Python environment:

```sh
.venv/bin/python /Users/daniyalheidari/dark-factory/band-work/run/measure/measure3.py \
  --rev <committed-result-sha>
```

By default, the runner uses seeds `1,2,3,4,5`. For a two-seed screen, use
`--seeds 1,2`. Save the complete JSON artifact with `--json path/to/results.json`;
it includes each run's loss, all plan timings and checker outcomes, profile
means, the exact command, and resolved candidate, baseline, and checker refs.
