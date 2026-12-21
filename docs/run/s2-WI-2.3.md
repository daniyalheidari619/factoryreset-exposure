# WI-2.3 Dashboard (designer)

Spec: /Users/daniyalheidari/dark-factory/starfield-buildathon-2026/challenges/exposure/spec/stage-2.md (read it in full)
Earlier spec (still applies): .../spec/stage-1.md; stage-1 checklist R1-R39 in /Users/daniyalheidari/dark-factory/band-work/run/s1-plan.md
Result repo: /Users/daniyalheidari/dark-factory/band-work/result, folder stage-2/ (stage-1/ is frozen at s1-final 8c0ea3f; never edit it)
Check: from /Users/daniyalheidari/dark-factory/starfield-buildathon-2026:
  .venv/bin/python -m harness run --track exposure --repo /Users/daniyalheidari/dark-factory/band-work/result --stage 2 --out /Users/daniyalheidari/dark-factory/band-work/checks/result-s2-<n>
Sample tests: .../test/stage_2/test_sample.py; world: .../test/world_2.py. One heavy run at a time.


Files you own: stage-2/exposure/dashboard.py (+ tests/test_dashboard.py). The route GET /dashboard in server/api is one line in the builder's files: tell the builder the exact line, or add it yourself only in a commit that touches nothing else and name it in your handoff.
One self-contained page: inline CSS and JS only, no external host (no CDN, fonts, images from elsewhere). It calls the service's own GET /summary and GET /exposures (limit=50, ecosystem filter) with the ops token from the input.
Error behaviour: a token that is not the ops token (401 or 403 from /summary) shows dashboard-error with a message and hides every summary-*/exposure-* element. Before open succeeds, no summary-*/exposure-* element is visible. Refresh keeps the token and the chosen ecosystem.
Accessible, readable design is your call (it is the operations team's page). Stdlib only, from the spec (T19). Post the sha; the verifier checks it in a browser if available, else by DOM inspection + running the JS logic.

## Requirement (complete text)
T16 GET /dashboard: no token; served by the service; loads nothing from any other host; all listed data-testids: dashboard-token, dashboard-open, dashboard-refresh (keeps token + filter), dashboard-error (visible with message when token is not the ops token, no fleet shown; absent/hidden otherwise), summary-day/-open-exposures/-overdue/-exploited-open/-risk (plain decimal integers), exposures-ecosystem select (5 options: "" + 4 ecosystems; choosing shows matching), exposures container whose children are the rows = first 50 of GET /exposures for the chosen ecosystem in order, exposure-{dep}/{adv} row, -package "heron libz", -version, -due (fix_by), -state (exploited > overdue > open). Before open succeeds no summary-*/exposure-* visible.

## Spec text: Dashboard
## Dashboard

`GET /dashboard` serves a page for the operations team and needs no token. It is served by
the service itself and loads nothing from any other host. Server-side and client-side rendering are both
permitted.

The page must expose the `data-testid` attributes below. Additional elements are permitted
and the visual design is the team's choice.

| `data-testid` | Element |
|---|---|
| `dashboard-token` | Text input for the ops token |
| `dashboard-open` | Button. Reads the fleet with the token in `dashboard-token` and shows it |
| `dashboard-refresh` | Button. Reads the fleet again, keeping the token and the ecosystem filter |
| `dashboard-error` | Visible, with a message, when the token is not the ops token. No part of the fleet is shown with it. Absent or hidden otherwise |
| `summary-day`, `summary-open-exposures`, `summary-overdue`, `summary-exploited-open`, `summary-risk` | The five fields of `GET /summary`, each as a plain decimal integer |
| `exposures-ecosystem` | `select` with five options, whose values are the empty string (every ecosystem) and the four ecosystems. Choosing one shows the matching exposures |
| `exposures` | Container. Its children are the exposure rows: the first 50 exposures of `GET /exposures` in the chosen ecosystem, in that order |
| `exposure-{deployment_id}/{advisory_id}` | One exposure's row |
| `exposure-{deployment_id}/{advisory_id}-package` | The ecosystem and the package, as `heron libz` |
| `exposure-{deployment_id}/{advisory_id}-version` | The exposure's `version` |
| `exposure-{deployment_id}/{advisory_id}-due` | The exposure's `fix_by`, as a plain decimal integer |
| `exposure-{deployment_id}/{advisory_id}-state` | `exploited` when the exposure is exploited, else `overdue` when it is overdue, else `open` |

Before `dashboard-open` succeeds, no `summary-*` or `exposure-*` element is visible.

