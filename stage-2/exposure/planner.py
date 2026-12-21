"""Stage-2 H1/H4b policy: maximize weighted exposure closure per deployment/package."""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from .domain import weight

PLAIN = "plain"


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _merge_ranges(ranges):
    """Merge overlapping or touching half-open version-key ranges."""
    ordered = sorted(ranges, key=lambda pair: (pair[0] is not None, pair[0] or ()))
    merged = []
    for lower, upper in ordered:
        if merged and (merged[-1][1] is None or lower is None or lower <= merged[-1][1]):
            if merged[-1][1] is None or upper is None:
                merged[-1][1] = None
            elif upper > merged[-1][1]:
                merged[-1][1] = upper
        else:
            merged.append([lower, upper])
    return tuple((lower, upper) for lower, upper in merged)


def _spans(releases, ranges):
    """Return release-index spans inside the given disjoint ranges."""
    spans = []
    for lower, upper in ranges:
        start = 0 if lower is None else bisect_left(releases, lower)
        stop = len(releases) if upper is None else bisect_left(releases, upper)
        if start < stop:
            spans.append((start, stop))
    return spans


def _merged_spans(spans):
    """Merge overlapping or touching release-index spans."""
    merged = []
    for start, stop in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], stop)
        else:
            merged.append([start, stop])
    return merged


def _score_at(index, segments):
    """Return a cached H4b score at a release index, or None if it closes nothing."""
    starts = [segment[0] for segment in segments]
    position = bisect_right(starts, index) - 1
    if position < 0:
        return None
    start, stop, score = segments[position]
    if index < start or index >= stop or score is None:
        return None
    return (*score, index)


def _best_version(releases, first, items, known):
    """Pick a version maximizing closed weight, with H4b tie breaks.

    ``items`` contains ``(weight, vulnerable_spans)`` for each open exposure of a pair.
    ``known`` is the union of every known advisory range for the package. The returned
    sweep segments let later shared-slot choices reuse these scores without rescanning
    every exposure.
    """
    if first >= len(releases) or not items:
        return None

    changes = {first: [0, 0, 0]}
    total_weight = sum(item_weight for item_weight, _ in items)
    for item_weight, spans in items:
        for start, stop in spans:
            if stop <= first:
                continue
            begin = max(start, first)
            changes.setdefault(begin, [0, 0, 0])
            changes[begin][0] += item_weight
            changes[begin][1] += 1
            changes.setdefault(stop, [0, 0, 0])
            changes[stop][0] -= item_weight
            changes[stop][1] -= 1

    for start, stop in known:
        if stop > first:
            changes.setdefault(max(start, first), [0, 0, 0])[2] += 1
            changes.setdefault(stop, [0, 0, 0])[2] -= 1

    positions = sorted(changes)
    open_weight = open_count = known_count = 0
    best_key = None
    best_index = None
    segments = []
    for position, start in enumerate(positions):
        if start >= len(releases):
            break
        delta = changes[start]
        open_weight += delta[0]
        open_count += delta[1]
        known_count += delta[2]
        if open_count == len(items):
            continue

        stop = min(positions[position + 1] if position + 1 < len(positions) else len(releases),
                   len(releases))
        segment_score = None if open_count == len(items) else (
            total_weight - open_weight,
            int(known_count == 0),
            -open_count,
        )
        segments.append((start, stop, segment_score))
        if segment_score is not None:
            candidate = stop - 1
            score = (*segment_score, candidate)
            if best_key is None or score > best_key:
                best_key, best_index = score, candidate

    if best_index is None:
        return None
    return best_key, best_index, tuple(segments)


class _Plan:
    """Chosen upgrades and their Stage-2 slot usage."""

    def __init__(self, slots):
        self.slots = slots
        self.used = 0
        self.upgrades = []
        self.pairs = set()
        self.shared = {}  # (ecosystem, package) -> {release index}

    @property
    def full(self):
        """Whether every slot is taken."""
        return self.used >= self.slots

    def add(self, deployment_id, ecosystem, package, index, releases):
        """Add one pair upgrade, consuming a slot unless a non-plain version is shared."""
        key, text = releases[index]
        name = (ecosystem, package)
        if ecosystem == PLAIN:
            self.used += 1
        else:
            selected = self.shared.setdefault(name, {})
            if key not in selected:
                selected[key] = index
                self.used += 1
        self.pairs.add((deployment_id, ecosystem, package))
        self.upgrades.append({
            "deployment_id": deployment_id,
            "ecosystem": ecosystem,
            "package": package,
            "version": text,
        })


def plan_upgrades(day, slots, view):
    """Return H1/H4b upgrades under Stage-2's ecosystem, freeze, yank, and slot rules.

    Eligible deployment/package pairs are ranked by the greatest total exposure
    weight their best released version closes today (descending, then stable IDs).
    A target version breaks equal closure weight by preferring a version already
    selected for the same non-plain package, then a version outside all known ranges,
    fewer remaining exposures, and finally the newest version.

    ``view`` may be a mapping or an object whose attributes match the contract.
    """
    if slots <= 0:
        return []

    deployments = _field(view, "deployments")
    releases_by_package = _field(view, "releases")
    advisories = _field(view, "advisories")
    exposures = _field(view, "exposures")
    weekday = day % 7

    by_package = {}
    for advisory_id, advisory in advisories.items():
        name = (advisory["ecosystem"], advisory["package"])
        by_package.setdefault(name, []).append(advisory_id)

    spans_cache = {}
    known_cache = {}
    release_keys = {
        name: [key for key, _ in releases]
        for name, releases in releases_by_package.items()
    }
    pairs = {}
    for exposure in exposures:
        deployment_id = exposure["deployment_id"]
        advisory_id = exposure["advisory_id"]
        deployment = deployments.get(deployment_id)
        advisory = advisories.get(advisory_id)
        if deployment is None or advisory is None:
            continue
        if deployment["frozen"] or weekday not in deployment["windows"]:
            continue

        ecosystem, package = advisory["ecosystem"], advisory["package"]
        name = (ecosystem, package)
        releases = releases_by_package.get(name)
        running = deployment["packages"].get(name)
        if not releases or running is None or releases[-1][0] <= running:
            continue

        cache_key = (advisory_id, name)
        spans = spans_cache.get(cache_key)
        if spans is None:
            spans = spans_cache[cache_key] = _spans(
                release_keys[name], _merge_ranges(advisory["ranges"])
            )
        exposure_weight = weight(
            deployment["criticality"],
            advisory["severity"],
            advisory["exploited_day"],
            exposure["fix_by"],
            day,
        )
        pairs.setdefault((deployment_id, ecosystem, package), []).append(
            (exposure_weight, spans)
        )

    candidates = []
    for (deployment_id, ecosystem, package), items in pairs.items():
        name = (ecosystem, package)
        releases = releases_by_package[name]
        keys = release_keys[name]
        running = deployments[deployment_id]["packages"][name]
        first = bisect_right(keys, running)
        known = known_cache.get(name)
        if known is None:
            known = known_cache[name] = _merged_spans(
                span
                for advisory_id in by_package.get(name, ())
                for span in _spans(keys, _merge_ranges(advisories[advisory_id]["ranges"]))
            )
        best = _best_version(releases, first, items, known)
        if best is not None:
            candidates.append((-best[0][0], deployment_id, ecosystem, package, items, known,
                               best[0], best[1], best[2]))

    candidates.sort(key=lambda candidate: candidate[:4])
    plan = _Plan(slots)
    for _, deployment_id, ecosystem, package, items, known, best_score, best_index, segments in candidates:
        pair = (deployment_id, ecosystem, package)
        if pair in plan.pairs:
            continue

        name = (ecosystem, package)
        releases = releases_by_package[name]
        keys = release_keys[name]
        running = deployments[deployment_id]["packages"][name]
        first = bisect_right(keys, running)
        shared = ()
        if ecosystem != PLAIN:
            selected = plan.shared.get(name, {})
            shared = [index for index in selected.values() if keys[index] > running]

        if plan.full and (ecosystem == PLAIN or not shared):
            continue

        chosen_index = best_index
        if shared:
            shared_scores = [
                (score, index)
                for index in shared
                if (score := _score_at(index, segments)) is not None
            ]
            if plan.full:
                if not shared_scores:
                    continue
                chosen_index = max(shared_scores)[1]
            else:
                equal_weight = [row for row in shared_scores if row[0][0] == best_score[0]]
                if equal_weight:
                    chosen_index = max(equal_weight)[1]
        plan.add(deployment_id, ecosystem, package, chosen_index, releases)

    return plan.upgrades
