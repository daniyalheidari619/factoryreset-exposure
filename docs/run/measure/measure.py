#!/usr/bin/env python3
"""Play deterministic Stage 1 quarters against a committed Exposure revision."""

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
DEFAULT_CHECKER_REF = "6e783967aa3a1e07585447a646dc38d18e32c679"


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


def _extract_stage(
    repo: Path,
    reference: str,
    destination: Path,
    *,
    require_service: bool = True,
) -> Path:
    archive = _git(repo, "archive", "--format=tar", reference, "stage-1", text=False)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as bundle:
        bundle.extractall(destination, filter="data")
    stage_root = destination / "stage-1"
    if require_service and not (stage_root / "exposure" / "__main__.py").is_file():
        raise RuntimeError(f"{reference} has no runnable stage-1 service")
    return stage_root


def _make_baseline(
    repo: Path,
    service_root: Path,
    baseline_ref: str,
    destination: Path,
) -> Path:
    """Use the candidate service with only the tagged baseline domain/planner."""
    shutil.copytree(service_root, destination)
    for relative in (
        "exposure/domain.py",
        "exposure/planner.py",
    ):
        content = _git(repo, "show", f"{baseline_ref}:stage-1/{relative}", text=False)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    if not (destination / "tests" / "plan_rules.py").is_file():
        raise RuntimeError("candidate revision is missing stage-1/tests/plan_rules.py")
    return destination


def _load_helpers(checker_root: Path):
    """Load the pinned plan checker and its domain functions."""
    for name in ("plan_rules", "exposure", "exposure.domain", "exposure.planner"):
        sys.modules.pop(name, None)
    tests_root = str(checker_root / "tests")
    source_root = str(checker_root)
    sys.path[:] = [tests_root, source_root] + [
        item for item in sys.path if item not in (tests_root, source_root)
    ]
    checker = importlib.import_module("plan_rules")
    domain = importlib.import_module("exposure.domain")
    return checker.check_plan, domain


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


def _view_for(world, domain) -> dict:
    deployments = {}
    for deployment_id, row in world.deployments.items():
        deployments[deployment_id] = {
            "criticality": row["criticality"],
            "windows": set(row["windows"]),
            "packages": {
                package: domain.parse_version(version)
                for package, version in (world.reported[deployment_id] or {}).items()
            },
        }

    releases = {
        package: sorted(domain.parse_version(version) for version in versions)
        for package, versions in world.releases.items()
    }

    advisories = {
        advisory_id: {
            "package": world.key_of(advisory),
            "ranges": domain.parse_ranges(advisory["ranges"]),
            "severity": advisory["severity"],
            "exploited_day": advisory["exploited_day"],
        }
        for advisory_id, advisory in world.advisories.items()
    }

    exposures = []
    for deployment_id, opened in world.open.items():
        for advisory_id, exposure in opened.items():
            advisory = world.advisories[advisory_id]
            exposures.append(
                {
                    "deployment_id": deployment_id,
                    "advisory_id": advisory_id,
                    "fix_by": domain.fix_by(
                        exposure["opened_day"], advisory["severity"]
                    ),
                }
            )

    return {
        "deployments": deployments,
        "releases": releases,
        "advisories": advisories,
        "exposures": exposures,
    }


def _checked_world_class(sim, check_plan, domain):
    class CheckedWorld(sim.World):
        """Check every returned plan independently before the world carries it out."""

        def send(self, path, token, body, *expected):
            answer = super().send(path, token, body, *expected)
            if path == "/plans" and isinstance(answer, dict):
                plan = answer.get("plan")
                if isinstance(plan, dict) and isinstance(plan.get("upgrades"), list):
                    violations = check_plan(
                        body["day"],
                        body["slots"],
                        _view_for(self, domain),
                        plan["upgrades"],
                    )
                    if violations:
                        raise sim.WorldError(
                            f"day {body['day']}: independent plan check failed: "
                            + "; ".join(violations)
                        )
            return answer

    return CheckedWorld


def _track_plan_timing(client) -> list[float]:
    """Record elapsed time for each POST /plans handled by a world HTTP client."""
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


def _run_case(stage_root: Path, checker_root: Path, quarter: dict, sim) -> dict:
    check_plan, domain = _load_helpers(checker_root)
    checked_world = _checked_world_class(sim, check_plan, domain)

    with tempfile.TemporaryDirectory(prefix="exposure-measure-") as data_dir:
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
            plan_seconds = []
            try:
                _wait_healthy(base_url, process, log_path)
                client = sim.Http(base_url)
                plan_seconds = _track_plan_timing(client)
                world = checked_world(copy.deepcopy(quarter), client, stage=1)
                result = world.play()
                sim.audit(world)
                return {
                    "status": "ok",
                    "loss": result.loss,
                    "days": result.days,
                    "http_calls": client.calls,
                    "slowest_http_seconds": round(client.slowest, 6),
                    "plan_seconds_max": round(max(plan_seconds, default=0.0), 6),
                }
            except sim.WorldError as exc:
                return {
                    "status": "failure",
                    "failure_type": "WorldError",
                    "error": str(exc),
                    "plan_seconds_max": round(max(plan_seconds, default=0.0), 6),
                }
            except Exception as exc:  # failures still need to be recorded per world/seed
                return {
                    "status": "failure",
                    "failure_type": type(exc).__name__,
                    "error": str(exc),
                    "plan_seconds_max": round(max(plan_seconds, default=0.0), 6),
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
        seeds = tuple(int(part) for part in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("seeds must be comma-separated integers") from exc
    if not seeds or any(not part.strip() for part in text.split(",")):
        raise argparse.ArgumentTypeError("at least one seed is required")
    if len(set(seeds)) != len(seeds):
        raise argparse.ArgumentTypeError("seeds must not contain duplicates")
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
            for label in ("revision", "baseline")
        }
        for label, mean in means.items():
            parts.append(
                f"{profile}_{label}_mean_loss={mean if mean is not None else 'FAIL'}"
            )
        if all(mean is not None for mean in means.values()):
            parts.append(
                f"{profile}_delta={means['revision'] - means['baseline']:+g}"
            )
    parts.append(f"failures={len(result['failures'])}")
    return " ".join(parts)


def measure(args) -> dict:
    repo = args.repo.resolve()
    challenge = args.challenge.resolve()
    test_root = challenge / "challenges" / "exposure" / "test"
    if not (test_root / "world_1.py").is_file():
        raise RuntimeError(f"world_1.py not found under {test_root}")

    revision = _resolve_commit(repo, args.rev)
    baseline_commit = _resolve_commit(repo, args.baseline_ref)
    checker_commit = _resolve_commit(repo, args.checker_ref)

    sys.path.insert(0, str(test_root))
    sim = importlib.import_module("world_1")
    profiles = [("default", {})]
    largest = getattr(sim, "largest", None)
    if callable(largest):
        profiles.append(("largest", largest()))
    failures = []
    rows_by_label = {"revision": [], "baseline": []}

    with tempfile.TemporaryDirectory(prefix="exposure-revisions-") as work:
        work_root = Path(work)
        revision_root = _extract_stage(repo, revision, work_root / "revision")
        checker_root = _extract_stage(
            repo,
            checker_commit,
            work_root / "checker",
            require_service=False,
        )
        baseline_root = _make_baseline(
            repo,
            revision_root,
            args.baseline_ref,
            work_root / "baseline",
        )

        variants = (("revision", revision_root), ("baseline", baseline_root))
        for profile_name, profile_kwargs in profiles:
            for seed in args.seeds:
                quarter = sim.make_quarter(seed, **profile_kwargs)
                for label, stage_root in variants:
                    row = {
                        "profile": profile_name,
                        "seed": seed,
                        "service_revision": revision,
                        "policy_ref": "candidate" if label == "revision" else args.baseline_ref,
                        "policy_commit": revision if label == "revision" else baseline_commit,
                        "checker_commit": checker_commit,
                        **_run_case(stage_root, checker_root, quarter, sim),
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
        "revision": revision,
        "baseline_ref": args.baseline_ref,
        "baseline_commit": baseline_commit,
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rev", required=True, help="committed candidate revision to measure")
    parser.add_argument(
        "--seeds",
        type=_parse_seeds,
        default=DEFAULT_SEEDS,
        help="comma-separated quarter seeds (default: 1,2,3,4,5)",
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
        help="challenge checkout containing the test world (default: %(default)s)",
    )
    parser.add_argument("--baseline-ref", default="s1-baseline")
    parser.add_argument(
        "--checker-ref",
        default=DEFAULT_CHECKER_REF,
        help=f"trusted WI-1.5 plan checker revision (default: {DEFAULT_CHECKER_REF})",
    )
    parser.add_argument(
        "--json",
        type=Path,
        help="write JSON here; without this option, JSON is printed to stdout",
    )
    args = parser.parse_args(argv)

    try:
        result = measure(args)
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
