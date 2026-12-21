"""Deterministic implementation of the Stage 1 §14 starting plan policy."""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from .domain import weight


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _merge_ranges(ranges):
    """Merge overlapping/touching half-open version intervals."""
    ordered = sorted(ranges, key=lambda pair: (pair[0] is not None, pair[0] or ()))
    merged = []
    for lower, upper in ordered:
        if not merged:
            merged.append([lower, upper])
            continue

        previous_lower, previous_upper = merged[-1]
        if (
            previous_upper is None
            or lower is None
            or lower <= previous_upper
        ):
            if previous_upper is None or upper is None:
                merged[-1][1] = None
            elif upper > previous_upper:
                merged[-1][1] = upper
        else:
            merged.append([lower, upper])
    return tuple((lower, upper) for lower, upper in merged)


def _oldest_closing_release(current, releases, merged_ranges):
    """Find the first released version newer than current and outside the ranges."""
    index = bisect_right(releases, current)
    while index < len(releases):
        candidate = releases[index]
        for lower, upper in merged_ranges:
            if (lower is None or candidate >= lower) and (
                upper is None or candidate < upper
            ):
                if upper is None:
                    return None
                index = bisect_left(releases, upper, index + 1)
                break
        else:
            return candidate
    return None


def plan_upgrades(day, slots, view):
    """Return the §14 upgrades in deterministic policy order.

    ``view`` may be a mapping or an object whose attributes match the contract.
    """
    if slots <= 0:
        return []

    deployments = _field(view, "deployments")
    releases_by_package = _field(view, "releases")
    advisories = _field(view, "advisories")
    exposures = _field(view, "exposures")
    weekday = day % 7

    # One package can have many advisories and each deployment can expose to
    # each of them. The policy can emit only one upgrade per deployment/package,
    # so retain just the first (highest-weight, then lowest advisory id) eligible
    # exposure for each pair before sorting the plan.
    best_by_pair = {}
    range_cache = {}
    release_cache = {}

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
        current = deployment["packages"].get(package)
        releases = releases_by_package.get(package)
        if current is None or not releases:
            continue

        cache_key = (advisory_id, current)
        target = release_cache.get(cache_key)
        if cache_key not in release_cache:
            merged = range_cache.get(advisory_id)
            if merged is None:
                merged = _merge_ranges(advisory["ranges"])
                range_cache[advisory_id] = merged
            target = _oldest_closing_release(current, releases, merged)
            release_cache[cache_key] = target
        if target is None:
            continue

        current_weight = weight(
            deployment["criticality"],
            advisory["severity"],
            advisory["exploited_day"],
            exposure["fix_by"],
            day,
        )
        pair = (deployment_id, package)
        prior = best_by_pair.get(pair)
        if prior is None or current_weight > prior[0] or (
            current_weight == prior[0] and advisory_id < prior[1]
        ):
            best_by_pair[pair] = (current_weight, advisory_id, target)

    ranked = sorted(
        (
            (current_weight, deployment_id, advisory_id, package, target)
            for (deployment_id, package), (
                current_weight,
                advisory_id,
                target,
            ) in best_by_pair.items()
        ),
        key=lambda item: (-item[0], item[1], item[2]),
    )

    return [
        {
            "deployment_id": deployment_id,
            "package": package,
            "version": ".".join(str(part) for part in target),
        }
        for _, deployment_id, _, package, target in ranked[:slots]
    ]
