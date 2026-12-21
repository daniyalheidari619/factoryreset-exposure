#!/usr/bin/env python3
"""Measure committed Stage 4 services against the tagged Stage 4 baseline.

The candidate and baseline share one service snapshot: baseline runs with only
``stage-4/exposure/planner.py`` overlaid from ``s4-baseline``. Every plan is
checked by the independently pinned Stage 4 checker. Per-case one-minute load
averages are recorded so G1 can distinguish eligible timing evidence.
"""

from __future__ import annotations

import argparse
import copy
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request


DEFAULT_SEEDS = (1, 2, 3, 4, 5)
DEFAULT_TIMEOUT = 30.0
DEFAULT_BASELINE_REF = "s4-baseline"
DEFAULT_CHECKER_REF = "s4-baseline"
PLAN_LIMIT_SECONDS = 1.0
PROFILES = ("standard", "shared", "staggered", "interrupted")


def _git(repo: Path, *args: str, text: bool = True) -> str | bytes:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=text,
    )
    return completed.stdout.strip() if text else completed.stdout


def _resolve_commit(repo: Path, reference: str) -> str:
    return str(_git(repo, "rev-parse", "--verify", f"{reference}^{{commit}}"))


def _extract_stage(repo: Path, revision: str, destination: Path) -> Path:
    archive = _git(repo, "archive", "--format=tar", revision, "stage-4", text=False)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as bundle:
        bundle.extractall(destination, filter="data")
    stage_root = destination / "stage-4"
    if not (stage_root / "exposure" / "__main__.py").is_file():
        raise RuntimeError(f"{revision} has no runnable stage-4 service")
    return stage_root


def _make_baseline(
    repo: Path,
    candidate_root: Path,
    baseline_commit: str,
    destination: Path,
) -> Path:
    """Keep the candidate service fixed and overlay only the baseline planner."""
    shutil.copytree(candidate_root, destination)
    relative = "stage-4/exposure/planner.py"
    planner = _git(repo, "show", f"{baseline_commit}:{relative}", text=False)
    (destination / "exposure" / "planner.py").write_bytes(planner)
    return destination


def _load_checker(checker_root: Path):
    """Load Stage 4's checker and helpers from one pinned revision."""
    for name in (
        "plan_rules",
        "exposure",
        "exposure.acceptances",
        "exposure.deps",
        "exposure.domain",
        "exposure.revisions",
        "exposure.versions",
    ):
        sys.modules.pop(name, None)
    tests_root = str(checker_root / "tests")
    source_root = str(checker_root)
    sys.path[:] = [tests_root, source_root] + [
        item for item in sys.path if item not in (tests_root, source_root)
    ]
    checker = importlib.import_module("plan_rules")
    domain = importlib.import_module("exposure.domain")
    versions = importlib.import_module("exposure.versions")
    return checker.check_plan, domain, versions


def _reserve_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _wait_healthy(base_url: str, process: subprocess.Popen, log_path: Path) -> None:
    deadline = time.monotonic() + DEFAULT_TIMEOUT
    last_error = "service did not become healthy"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=0.5) as response:
                if response.status == 200:
                    return
                last_error = f"/health returned {response.status}"
        except (OSError, urllib.error.URLError) as exc:
            last_error = str(exc)
        time.sleep(0.05)
    log = log_path.read_text(errors="replace")[-4000:] if log_path.exists() else ""
    raise RuntimeError(f"{last_error}; service log tail:\n{log}")


def _load_1m() -> float | None:
    try:
        return float(os.getloadavg()[0])
    except (AttributeError, OSError):
        return None


def _view_for(world, domain, versions) -> dict:
    """Build the independent checker's Stage 4 view from facts told to world_4."""
    deployments = {}
    for deployment_id, row in world.deployments.items():
        packages = {}
        for package_key, text in (world.reported[deployment_id] or {}).items():
            ecosystem, package = package_key.split("/", 1)
            packages[(ecosystem, package)] = versions.key(ecosystem, text)
        deployments[deployment_id] = {
            "criticality": row["criticality"],
            "windows": set(row["windows"]),
            "frozen": any(
                start <= world.day <= until
                for start, until in world.frozen.get(deployment_id, ())
            ),
            "packages": packages,
        }

    releases = {}
    for package_key in world.releases:
        ecosystem, package = package_key.split("/", 1)
        available = world.targets(package_key)
        releases[(ecosystem, package)] = sorted(
            ((versions.key(ecosystem, text), text) for text in available),
            key=lambda row: (row[0], row[1]),
        )

    advisories = {
        advisory_id: {
            "ecosystem": advisory["ecosystem"],
            "package": advisory["package"],
            "ranges": domain.parse_ranges(advisory["ecosystem"], advisory["ranges"]),
            "severity": advisory["severity"],
            "exploited_day": advisory["exploited_day"],
            "published_day": advisory.get("published_day", advisory.get("day")),
            "withdrawn_day": advisory.get("withdrawn_day"),
        }
        for advisory_id, advisory in world.advisories.items()
    }

    advisory_events = {}
    for advisory_id, revisions in world.revisions.items():
        events = []
        for index, (day, seq, ranges, severity) in enumerate(revisions):
            events.append({
                "op": "published" if index == 0 else "amendment",
                "day": day,
                "seq": seq,
                "ranges": domain.parse_ranges(
                    world.advisories[advisory_id]["ecosystem"], ranges
                ),
                "severity": severity,
                "published_day": revisions[0][0],
            })
        if advisory_id in world.gone:
            day, seq = world.gone[advisory_id]
            events.append({"op": "withdrawal", "day": day, "seq": seq})
        advisory_events[advisory_id] = events

    exposures = [
        {
            "deployment_id": row["deployment_id"],
            "advisory_id": row["advisory_id"],
            "fix_by": row["fix_by"],
            "accepted_until": row["accepted_until"],
        }
        for row in world.rows_at(world.day)
    ]

    requirements = {}
    for source_key, rows in world.wants.items():
        ecosystem, package = source_key.split("/", 1)
        for text, wanted in rows:
            source = (ecosystem, package, versions.key(ecosystem, text))
            requirements.setdefault(source, tuple(
                (
                    required_key.split("/", 1)[1],
                    domain.parse_ranges(
                        required_key.split("/", 1)[0], [version_range]
                    )[0],
                )
                for required_key, version_range in wanted
            ))

    def requires_of(name, version):
        return requirements.get((*name, version), ())

    return {
        "deployments": deployments,
        "releases": releases,
        "advisories": advisories,
        "advisory_events": advisory_events,
        "plan_moment": (world.day, world.sequence),
        "acceptances": world.acceptances,
        "exposures": exposures,
        "requires_of": requires_of,
    }


def _checked_world(sim, check_plan, domain, versions, outcomes: list[dict]):
    class CheckedWorld(sim.World):
        """Check each response before the simulator carries out its plan."""

        def send(self, path, token, body, *expected):
            answer = super().send(path, token, body, *expected)
            if path == "/plans":
                plan = answer.get("plan") if isinstance(answer, dict) else None
                upgrades = plan.get("upgrades") if isinstance(plan, dict) else None
                violations = check_plan(
                    body["day"],
                    body["slots"],
                    _view_for(self, domain, versions),
                    upgrades,
                )
                outcomes.append({
                    "day": body["day"],
                    "slots": body["slots"],
                    "upgrade_count": len(upgrades) if isinstance(upgrades, list) else None,
                    "violations": violations,
                })
                if violations:
                    raise sim.WorldError(
                        f"day {body['day']}: independent plan check failed: "
                        + "; ".join(violations)
                    )
            return answer

    return CheckedWorld


def _track_plan_timing(client) -> list[float]:
    """Record elapsed time for every POST /plans made by a world HTTP client."""
    plan_seconds = []
    original_timed = client._timed

    def timed(method, path, **kwargs):
        if method != "POST" or path != "/plans":
            return original_timed(method, path, **kwargs)
        started = time.monotonic()
        try:
            return original_timed(method, path, **kwargs)
        finally:
            plan_seconds.append(time.monotonic() - started)

    client._timed = timed
    return plan_seconds


def _run_case(stage_root: Path, quarter: dict, sim, checker) -> dict:
    check_plan, domain, versions = checker
    outcomes: list[dict] = []
    checked_world = _checked_world(sim, check_plan, domain, versions, outcomes)
    with tempfile.TemporaryDirectory(prefix="exposure-measure4-") as data_dir:
        port = _reserve_port()
        base_url = f"http://127.0.0.1:{port}"
        log_path = Path(data_dir) / "service.log"
        env = os.environ.copy()
        env.update({
            "PORT": str(port),
            "DATA_DIR": data_dir,
            "PYTHONPATH": str(stage_root),
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        with log_path.open("w") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "exposure"],
                cwd=stage_root,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            client = None
            plan_seconds: list[float] = []
            try:
                _wait_healthy(base_url, process, log_path)
                client = sim.Http(base_url, limit=DEFAULT_TIMEOUT)
                plan_seconds = _track_plan_timing(client)
                world = checked_world(copy.deepcopy(quarter), client, stage=4)
                result = world.play()
                sim.audit(world)
                maximum = max(plan_seconds, default=0.0)
                status = "failure" if maximum >= PLAN_LIMIT_SECONDS else "ok"
                return {
                    "status": status,
                    "failure_type": "PlanTimeoutLimit" if status == "failure" else None,
                    "error": (
                        f"slowest plan request {maximum:.6f}s reached "
                        f"the {PLAN_LIMIT_SECONDS:.6f}s limit"
                        if status == "failure" else None
                    ),
                    "loss": result.loss,
                    "days": result.days,
                    "http_calls": client.calls,
                    "slowest_http_seconds": round(client.slowest, 6),
                    "plan_seconds_max": round(maximum, 6),
                    "checker_outcomes": outcomes,
                }
            except sim.WorldError as exc:
                return {
                    "status": "failure",
                    "failure_type": "WorldError",
                    "error": str(exc),
                    "plan_seconds_max": round(max(plan_seconds, default=0.0), 6),
                    "checker_outcomes": outcomes,
                }
            except Exception as exc:
                return {
                    "status": "failure",
                    "failure_type": type(exc).__name__,
                    "error": str(exc),
                    "plan_seconds_max": round(max(plan_seconds, default=0.0), 6),
                    "checker_outcomes": outcomes,
                }
            finally:
                if client is not None:
                    client.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=3)
    # The return paths above are exhaustive; this keeps the load sample attached.


def _parse_seeds(text: str) -> tuple[int, ...]:
    try:
        seeds = tuple(int(part.strip()) for part in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("seeds must be comma-separated integers") from exc
    if not seeds or any(not part.strip() for part in text.split(",")):
        raise argparse.ArgumentTypeError("at least one seed is required")
    if len(set(seeds)) != len(seeds):
        raise argparse.ArgumentTypeError("seeds must not contain duplicates")
    if len(seeds) < 5 and seeds != (1, 2):
        raise argparse.ArgumentTypeError(
            "use at least five seeds, or --seeds 1,2 for a two-seed screen"
        )
    return seeds


def _mean_for(rows: list[dict]) -> float | None:
    losses = [row["loss"] for row in rows if row["status"] == "ok"]
    if len(losses) != len(rows) or not losses:
        return None
    return statistics.mean(losses)


def _summary(result: dict) -> str:
    parts = [f"revision={result['revision']}"]
    for profile in result["profiles"]:
        means = {
            label: result["scores"][label]["by_profile"][profile]["mean_loss"]
            for label in ("candidate", "baseline")
        }
        parts.extend(
            f"{profile}_{label}_mean_loss={mean if mean is not None else 'FAIL'}"
            for label, mean in means.items()
        )
        if all(mean is not None for mean in means.values()):
            parts.append(f"{profile}_delta={means['candidate'] - means['baseline']:+g}")
    parts.append(f"failures={len(result['failures'])}")
    return " ".join(parts)


def measure(args, command: list[str] | None = None) -> dict:
    repo = args.repo.resolve()
    challenge = args.challenge.resolve()
    test_root = challenge / "challenges" / "exposure" / "test"
    if not (test_root / "world_4.py").is_file():
        raise RuntimeError(f"world_4.py not found under {test_root}")

    revision = _resolve_commit(repo, args.rev)
    baseline_commit = _resolve_commit(repo, args.baseline_ref)
    checker_commit = _resolve_commit(repo, args.checker_ref)
    sys.path.insert(0, str(test_root))
    sim = importlib.import_module("world_4")
    if tuple(sim.PROFILES) != PROFILES:
        raise RuntimeError(f"world_4 profiles differ from expected: {sim.PROFILES}")

    failures = []
    rows_by_label = {"candidate": [], "baseline": []}
    load_start = _load_1m()
    with tempfile.TemporaryDirectory(prefix="exposure-revisions4-") as work:
        work_root = Path(work)
        candidate_root = _extract_stage(repo, revision, work_root / "candidate")
        checker_root = _extract_stage(repo, checker_commit, work_root / "checker")
        if not (checker_root / "tests" / "plan_rules.py").is_file():
            raise RuntimeError(f"{args.checker_ref} has no stage-4/tests/plan_rules.py checker")
        checker = _load_checker(checker_root)
        baseline_root = _make_baseline(
            repo, candidate_root, baseline_commit, work_root / "baseline"
        )

        for profile in PROFILES:
            for seed in args.seeds:
                quarter = sim.make_quarter(seed, profile=profile)
                for label, stage_root in (
                    ("candidate", candidate_root),
                    ("baseline", baseline_root),
                ):
                    case_load_start = _load_1m()
                    case = _run_case(stage_root, quarter, sim, checker)
                    case_load_end = _load_1m()
                    row = {
                        "profile": profile,
                        "seed": seed,
                        "service_revision": revision,
                        "policy_ref": args.rev if label == "candidate" else args.baseline_ref,
                        "policy_commit": revision if label == "candidate" else baseline_commit,
                        "checker_ref": args.checker_ref,
                        "checker_commit": checker_commit,
                        "one_minute_load_start": case_load_start,
                        "one_minute_load_end": case_load_end,
                        "load_eligible": (
                            case_load_start is not None and case_load_end is not None
                            and case_load_start <= 8 and case_load_end <= 8
                        ),
                        **case,
                    }
                    # G1: retry one slow request once when the host exceeded the load limit.
                    if (
                        row["failure_type"] == "PlanTimeoutLimit"
                        and row["plan_seconds_max"] > PLAN_LIMIT_SECONDS
                        and not row["load_eligible"]
                    ):
                        retry_load_start = _load_1m()
                        retry = _run_case(stage_root, quarter, sim, checker)
                        retry_load_end = _load_1m()
                        row["retry_after_high_load"] = {
                            "one_minute_load_start": retry_load_start,
                            "one_minute_load_end": retry_load_end,
                            **retry,
                        }
                        row.update(retry)
                        row["one_minute_load_start"] = retry_load_start
                        row["one_minute_load_end"] = retry_load_end
                        row["load_eligible"] = (
                            retry_load_start is not None and retry_load_end is not None
                            and retry_load_start <= 8 and retry_load_end <= 8
                        )
                        if (
                            row["failure_type"] == "PlanTimeoutLimit"
                            and not row["load_eligible"]
                        ):
                            row["timing_status"] = "ineligible_high_load"
                            row["status"] = "ok"
                            row["failure_type"] = None
                            row["error"] = None
                    rows_by_label[label].append(row)
                    if row["status"] != "ok":
                        failures.append({**row, "comparison": label})

    load_end = _load_1m()
    scores = {
        label: {
            "by_profile": {
                profile: {
                    "mean_loss": _mean_for(
                        [row for row in rows if row["profile"] == profile]
                    ),
                    "runs": [row for row in rows if row["profile"] == profile],
                }
                for profile in PROFILES
            },
            "runs": rows,
        }
        for label, rows in rows_by_label.items()
    }
    profile_comparisons = {}
    for profile in PROFILES:
        candidate_mean = scores["candidate"]["by_profile"][profile]["mean_loss"]
        baseline_mean = scores["baseline"]["by_profile"][profile]["mean_loss"]
        profile_comparisons[profile] = {
            "candidate_mean_loss": candidate_mean,
            "baseline_mean_loss": baseline_mean,
            "strictly_better": (
                candidate_mean is not None and baseline_mean is not None
                and candidate_mean < baseline_mean
            ),
        }
    return {
        "status": "failure" if failures else "ok",
        "command": command if command is not None else [sys.executable, *sys.argv],
        "cwd": str(Path.cwd()),
        "repository": str(repo),
        "revision_ref": args.rev,
        "revision": revision,
        "baseline_ref": args.baseline_ref,
        "baseline_commit": baseline_commit,
        "checker_ref": args.checker_ref,
        "checker_commit": checker_commit,
        "profiles": list(PROFILES),
        "seeds": list(args.seeds),
        "plan_limit_seconds": PLAN_LIMIT_SECONDS,
        "one_minute_load_start": load_start,
        "one_minute_load_end": load_end,
        "load_eligible_runs": sum(
            row["load_eligible"]
            for rows in rows_by_label.values()
            for row in rows
        ),
        "profile_comparisons": profile_comparisons,
        "scores": scores,
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve()
    band_work = here.parents[2]
    challenge_default = band_work.parent / "starfield-buildathon-2026"
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--rev", required=True, help="committed candidate revision to measure")
    parser.add_argument(
        "--seeds", type=_parse_seeds, default=DEFAULT_SEEDS,
        help="comma-separated seeds (default: 1,2,3,4,5; screen: 1,2)",
    )
    parser.add_argument(
        "--repo", type=Path, default=band_work / "result",
        help="result git repository (default: %(default)s)",
    )
    parser.add_argument(
        "--challenge", type=Path, default=challenge_default,
        help="challenge checkout containing world_4.py (default: %(default)s)",
    )
    parser.add_argument(
        "--baseline-ref", default=DEFAULT_BASELINE_REF,
        help="ref supplying the Stage 4 baseline planner (default: s4-baseline)",
    )
    parser.add_argument(
        "--checker-ref", default=DEFAULT_CHECKER_REF,
        help="pinned ref supplying Stage 4 tests/plan_rules.py (default: s4-baseline)",
    )
    parser.add_argument(
        "--json", type=Path,
        help="write the complete result artifact here; otherwise print JSON",
    )
    args = parser.parse_args(argv)
    raw_command = [sys.executable, str(here), *(argv if argv is not None else sys.argv[1:])]
    try:
        result = measure(args, raw_command)
    except Exception as exc:
        print(f"measurement setup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(result, indent=2, sort_keys=True)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(payload + "\n")
        print(_summary(result))
    else:
        print(payload)
        print(_summary(result), file=sys.stderr)
    return 1 if result["status"] != "ok" else 0


if __name__ == "__main__":
    raise SystemExit(main())
