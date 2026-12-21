"""Reusable rule-3 and rule-4 checks for proposed plans."""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from exposure.domain import parse_version


def _field(value, name):
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _safe_releases(releases, ranges):
    """Return released versions outside the union of half-open ranges."""
    ordered = sorted(ranges, key=lambda pair: (pair[0] is not None, pair[0] or ()))
    safe = []
    cursor = 0
    for introduced, fixed in ordered:
        start = 0 if introduced is None else bisect_left(releases, introduced)
        stop = len(releases) if fixed is None else bisect_left(releases, fixed)
        if start > cursor:
            safe.extend(releases[cursor:start])
        if stop > cursor:
            cursor = stop
    safe.extend(releases[cursor:])
    return safe


def check_plan(day, slots, view, upgrades):
    """Return deterministic rule-3 and rule-4 violations for a plan.

    An underfilled plan is valid only when no unplanned deployment/package pair
    has a released newer version that closes one of its currently open advisories.
    """
    violations = []
    if not isinstance(upgrades, list):
        return ["R3: upgrades must be a list"]
    if len(upgrades) > slots:
        violations.append(
            f"R3: plan has {len(upgrades)} upgrades, exceeding slots {slots}"
        )

    deployments = _field(view, "deployments")
    releases_by_package = _field(view, "releases")
    advisories = _field(view, "advisories")
    exposures = _field(view, "exposures")
    weekday = day % 7
    planned_pairs = set()

    for index, upgrade in enumerate(upgrades):
        if not isinstance(upgrade, Mapping):
            violations.append(f"R3: upgrade {index} must be an object")
            continue

        deployment_id = upgrade.get("deployment_id")
        package = upgrade.get("package")
        version_text = upgrade.get("version")
        if not isinstance(deployment_id, str) or not isinstance(package, str):
            violations.append(
                f"R3: upgrade {index} needs string deployment_id and package"
            )
            continue

        pair = (deployment_id, package)
        if pair in planned_pairs:
            violations.append(
                f"R3: duplicate upgrade for deployment {deployment_id} package {package}"
            )
        planned_pairs.add(pair)

        deployment = deployments.get(deployment_id)
        if deployment is None:
            violations.append(
                f"R3: deployment {deployment_id} does not exist"
            )
            continue
        if weekday not in deployment["windows"]:
            violations.append(
                f"R3: deployment {deployment_id} has no window on day {day}"
            )
        current = deployment["packages"].get(package)
        if current is None:
            violations.append(
                f"R3: deployment {deployment_id} does not run package {package}"
            )
            continue

        try:
            target = parse_version(version_text)
        except ValueError:
            violations.append(
                f"R3: upgrade {index} has an invalid version"
            )
            continue

        releases = releases_by_package.get(package, ())
        release_index = bisect_left(releases, target)
        if release_index == len(releases) or releases[release_index] != target:
            violations.append(
                f"R3: version {version_text} is not released for package {package}"
            )
        if target <= current:
            violations.append(
                f"R3: version {version_text} is not newer than the running version"
            )

    if len(upgrades) >= slots:
        return violations

    safe_releases_by_advisory = {}
    for exposure in exposures:
        deployment_id = exposure["deployment_id"]
        advisory_id = exposure["advisory_id"]
        deployment = deployments.get(deployment_id)
        advisory = advisories.get(advisory_id)
        if deployment is None or advisory is None:
            continue
        if weekday not in deployment["windows"]:
            continue

        package = advisory["package"]
        pair = (deployment_id, package)
        if pair in planned_pairs:
            continue
        current = deployment["packages"].get(package)
        releases = releases_by_package.get(package, ())
        if current is None or not releases:
            continue

        safe_releases = safe_releases_by_advisory.get(advisory_id)
        if safe_releases is None:
            safe_releases = _safe_releases(releases, advisory["ranges"])
            safe_releases_by_advisory[advisory_id] = safe_releases
        if bisect_right(safe_releases, current) < len(safe_releases):
            violations.append(
                "R4: unused plan slots remain while a closing upgrade is "
                f"available for deployment {deployment_id} package {package}"
            )
            break

    return violations
