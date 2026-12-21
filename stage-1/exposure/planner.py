"""Stage 1 planner, hypothesis H1: per (deployment, package), the version closing the most weight."""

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


def _spans(releases, merged_ranges):
    """The index ranges (start, stop) of `releases` that lie inside the merged ranges."""
    spans = []
    for lower, upper in merged_ranges:
        start = 0 if lower is None else bisect_left(releases, lower)
        stop = len(releases) if upper is None else bisect_left(releases, upper)
        if start < stop:
            spans.append((start, stop))
    return spans


def _best_version(releases, first, items):
    """Pick the release index (>= first) closing the largest total weight of `items`.

    `items` holds (weight, spans) per open exposure of one deployment/package pair, where
    `spans` are the release index ranges still inside that exposure's advisory. A version
    is a candidate only when it closes at least one exposure. Ties: fewer exposures left
    open, then the oldest version. Returns (closed weight, index) or None.
    """
    total_weight = sum(weight for weight, _ in items)
    changes = {first: [0, 0]}
    for weight, spans in items:
        for start, stop in spans:
            if stop <= first:
                continue
            begin = start if start > first else first
            changes.setdefault(begin, [0, 0])
            changes[begin][0] += weight
            changes[begin][1] += 1
            changes.setdefault(stop, [0, 0])
            changes[stop][0] -= weight
            changes[stop][1] -= 1
    open_weight = open_count = 0
    best = None
    for index in sorted(changes):
        if index >= len(releases):
            break
        delta = changes[index]
        open_weight += delta[0]
        open_count += delta[1]
        if open_count == len(items):
            continue
        key = (total_weight - open_weight, -open_count)
        if best is None or key > best[0]:
            best = (key, index)
    return None if best is None else (best[0][0], best[1])


def plan_upgrades(day, slots, view):
    """Return upgrades ranked by the weight their version closes, at most one per pair.

    ``view`` may be a mapping or an object whose attributes match the contract.
    """
    if slots <= 0:
        return []

    deployments = _field(view, "deployments")
    releases_by_package = _field(view, "releases")
    advisories = _field(view, "advisories")
    exposures = _field(view, "exposures")
    weekday = day % 7

    pairs = {}
    spans_cache = {}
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
        releases = releases_by_package.get(package)
        if not releases or package not in deployment["packages"]:
            continue
        spans = spans_cache.get(advisory_id)
        if spans is None:
            spans = _spans(releases, _merge_ranges(advisory["ranges"]))
            spans_cache[advisory_id] = spans
        pairs.setdefault((deployment_id, package), []).append((
            weight(deployment["criticality"], advisory["severity"],
                   advisory["exploited_day"], exposure["fix_by"], day),
            spans))

    candidates = []
    for (deployment_id, package), items in pairs.items():
        releases = releases_by_package[package]
        current = deployments[deployment_id]["packages"][package]
        first = bisect_right(releases, current)
        best = _best_version(releases, first, items)
        if best is not None:
            candidates.append((-best[0], deployment_id, package, releases[best[1]]))
    candidates.sort(key=lambda item: item[:3])

    return [
        {"deployment_id": deployment_id, "package": package,
         "version": ".".join(str(part) for part in target)}
        for _, deployment_id, package, target in candidates[:slots]
    ]
