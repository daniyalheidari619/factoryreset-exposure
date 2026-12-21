#!/usr/bin/env python3
"""Measure committed Stage 2 service revisions against the tagged T17 policy.

The candidate and baseline use the same service snapshot: the baseline is made by
overlaying only ``planner.py`` from ``--baseline-ref``. Every plan is independently
checked with the checker and version ordering from ``--checker-ref``.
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
DEFAULT_BASELINE_REF = "s2-baseline"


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
    archive = _git(repo, "archive", "--format=tar", revision, "stage-2", text=False)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as bundle:
        bundle.extractall(destination, filter="data")
    stage_root = destination / "stage-2"
    if not (stage_root / "exposure" / "__main__.py").is_file():
        raise RuntimeError(f"{revision} has no runnable stage-2 service")
    return stage_root


def _make_baseline(
    repo: Path,
    candidate_root: Path,
    baseline_commit: str,
    destination: Path,
) -> Path:
    """Keep the candidate service fixed and overlay only the tagged T17 planner."""
    shutil.copytree(candidate_root, destination)
    relative = "stage-2/exposure/planner.py"
    content = _git(repo, "show", f"{baseline_commit}:{relative}", text=False)
    target = destination / "exposure" / "planner.py"
    target.write_bytes(content)
    return destination


def _load_checker(checker_root: Path):
    """Load a pinned plan checker and its pinned version/range helpers."""
    for name in ("plan_rules", "exposure", "exposure.domain", "exposure.versions"):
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


def _view_for(world, domain, versions) -> dict:
    """Build the independent checker's view from facts known to the simulated world."""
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
        available = world.targets(package_key)  # excludes yanks by ecosystem version equality
        releases[(ecosystem, package)] = sorted(
            ((versions.key(ecosystem, text), text) for text in available),
            key=lambda row: row[0],
        )

    advisories = {
        advisory_id: {
            "ecosystem": advisory["ecosystem"],
            "package": advisory["package"],
            "ranges": domain.parse_ranges(advisory["ecosystem"], advisory["ranges"]),
            "severity": advisory["severity"],
            "exploited_day": advisory["exploited_day"],
        }
        for advisory_id, advisory in world.advisories.items()
    }

    exposures = []
    for deployment_id, opened in world.open.items():
        for advisory_id, exposure in opened.items():
            exposures.append(
                {
                    "deployment_id": deployment_id,
                    "advisory_id": advisory_id,
                    "fix_by": world.due(advisory_id, exposure["opened_day"], world.day),
                }
            )

    return {
        "deployments": deployments,
        "releases": releases,
        "advisories": advisories,
        "exposures": exposures,
    }


def _checked_world(sim, check_plan, domain, versions, outcomes: list[dict]):
    class CheckedWorld(sim.World):
        """Check each response to POST /plans before the world applies that plan."""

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
                outcomes.append(
                    {
                        "day": body["day"],
                        "slots": body["slots"],
                        "upgrade_count": len(upgrades) if isinstance(upgrades, list) else None,
                        "violations": violations,
                    }
                )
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

    with tempfile.TemporaryDirectory(prefix="exposure-measure2-") as data_dir:
        port = _reserve_port()
        base_url = f"http://127.0.0.1:{port}"
        log_path = Path(data_dir) / "service.log"
        env = os.environ.copy()
        env.update(
            {
                "PORT": str(port),
                "DATA_DIR": data_dir,
                "PYTHONPATH": str(stage_root),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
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
                client = sim.Http(base_url)
                plan_seconds = _track_plan_timing(client)
                world = checked_world(copy.deepcopy(quarter), client, stage=2)
                result = world.play()
                sim.audit(world)
                return {
                    "status": "ok",
                    "loss": result.loss,
                    "days": result.days,
                    "http_calls": client.calls,
                    "slowest_http_seconds": round(client.slowest, 6),
                    "plan_seconds_max": round(max(plan_seconds, default=0.0), 6),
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
            except Exception as exc:  # failures still need to be recorded per world/seed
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


def _profiles(sim) -> list[tuple[str, dict]]:
    profiles = [("default", {})]
    largest = getattr(sim, "largest", None)
    if callable(largest):
        profiles.append(("largest", largest()))
    return profiles


def _summary(result: dict) -> str:
    parts = [f"revision={result['revision']}"]
    for profile in result["profiles"]:
        means = {
            label: result["scores"][label]["by_profile"][profile]["mean_loss"]
            for label in ("candidate", "baseline")
        }
        for label, mean in means.items():
            parts.append(f"{profile}_{label}_mean_loss={mean if mean is not None else 'FAIL'}")
        if all(mean is not None for mean in means.values()):
            parts.append(
                f"{profile}_delta={means['candidate'] - means['baseline']:+g}"
            )
    parts.append(f"failures={len(result['failures'])}")
    return " ".join(parts)


def measure(args, command: list[str] | None = None) -> dict:
    repo = args.repo.resolve()
    challenge = args.challenge.resolve()
    test_root = challenge / "challenges" / "exposure" / "test"
    if not (test_root / "world_2.py").is_file():
        raise RuntimeError(f"world_2.py not found under {test_root}")

    revision = _resolve_commit(repo, args.rev)
    baseline_commit = _resolve_commit(repo, args.baseline_ref)
    checker_commit = _resolve_commit(repo, args.checker_ref)

    sys.path.insert(0, str(test_root))
    sim = importlib.import_module("world_2")
    profiles = _profiles(sim)
    failures = []
    rows_by_label = {"candidate": [], "baseline": []}

    with tempfile.TemporaryDirectory(prefix="exposure-revisions2-") as work:
        work_root = Path(work)
        candidate_root = _extract_stage(repo, revision, work_root / "candidate")
        checker_root = _extract_stage(repo, checker_commit, work_root / "checker")
        if not (checker_root / "tests" / "plan_rules.py").is_file():
            raise RuntimeError(
                f"{args.checker_ref} has no stage-2/tests/plan_rules.py checker"
            )
        checker = _load_checker(checker_root)
        baseline_root = _make_baseline(
            repo, candidate_root, baseline_commit, work_root / "baseline"
        )

        variants = (("candidate", candidate_root), ("baseline", baseline_root))
        for profile_name, profile_kwargs in profiles:
            for seed in args.seeds:
                quarter = sim.make_quarter(seed, **profile_kwargs)
                for label, stage_root in variants:
                    row = {
                        "profile": profile_name,
                        "seed": seed,
                        "service_revision": revision,
                        "policy_ref": args.rev if label == "candidate" else args.baseline_ref,
                        "policy_commit": revision if label == "candidate" else baseline_commit,
                        "checker_ref": args.checker_ref,
                        "checker_commit": checker_commit,
                        **_run_case(stage_root, quarter, sim, checker),
                    }
                    rows_by_label[label].append(row)
                    if row["status"] != "ok":
                        failures.append({**row, "comparison": label})

    scores = {
        label: {
            "by_profile": {
                profile: {
                    "mean_loss": _mean_for(
                        [row for row in rows if row["profile"] == profile]
                    ),
                    "runs": [row for row in rows if row["profile"] == profile],
                }
                for profile, _ in profiles
            },
            "runs": rows,
        }
        for label, rows in rows_by_label.items()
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
        "profiles": [name for name, _ in profiles],
        "seeds": list(args.seeds),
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
        "--seeds",
        type=_parse_seeds,
        default=DEFAULT_SEEDS,
        help="comma-separated seeds (default: 1,2,3,4,5; screen: 1,2)",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=band_work / "result",
        help="result git repository (default: %(default)s)",
    )
    parser.add_argument(
        "--challenge",
        type=Path,
        default=challenge_default,
        help="challenge checkout containing world_2.py (default: %(default)s)",
    )
    parser.add_argument(
        "--baseline-ref",
        default=DEFAULT_BASELINE_REF,
        help="tag/ref holding the T17 baseline planner (default: s2-baseline)",
    )
    parser.add_argument(
        "--checker-ref",
        help="reviewed stage-2 revision supplying plan_rules.py (default: baseline ref)",
    )
    parser.add_argument(
        "--json",
        type=Path,
        help="write the complete measurement artifact here; otherwise print JSON",
    )
    args = parser.parse_args(argv)
    if args.checker_ref is None:
        args.checker_ref = args.baseline_ref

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
